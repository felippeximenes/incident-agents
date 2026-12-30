"""The three decisions of the orchestrator: plan, review and conclude. It never sees raw data."""

import json
from collections.abc import Iterable

from incident_agents.agents.base import Specialist, run_agent
from incident_agents.llm.base import LLM
from incident_agents.state import (
    AgentResult,
    Assignment,
    Conclusion,
    Evidence,
    Plan,
    Review,
    Task,
)

MAX_TASKS = 4
CONFIRMED_FROM = 0.5

ROLE = """\
You lead an incident investigation team. You have no access to data: your specialists do, and you
decide what to ask them.

Your specialists:
{specialists}
"""

PLAN = """
Write a plan with one task per useful specialist, {max_tasks} tasks at most. Ask specific questions
that repeat the service, the date and the time, because specialists do not talk to each other.
Do not assume a cause in the questions. Set needs_findings only for a task that cannot start
without the results of the others. Write in the language of the incident description.
"""

REVIEW = """
Review the findings. Ask follow-up questions only when they could change the conclusion:
- two findings contradict each other;
- the chain of causes stops halfway. A crash, a slow query or a resource that ran out is a link
  of the chain, not its start. If no finding names what set it off, ask the logs what changed or
  misbehaved in that component in the hour before, and the metrics how it evolved over hours;
- a specialist failed and its part is essential.
Do not ask for more proof of a cause that already explains the incident, and do not repeat a
question that was answered. Logs and metrics rarely state that one thing caused another. When the
logs name what set the chain off, before or together with the symptom, and no other explanation
competes with it, the trigger is found: do not ask whether it was enough to cause the incident.
This is the last round. If the findings are sufficient, or if everything relevant was checked and
nothing explains the incident, return no follow-ups.
"""

CONCLUDE = """
Write the conclusion of the investigation.
- root_cause: the most likely cause, with the trigger and the mechanism, not only the symptom.
  Name the job, version, host, event or resource involved.
- What counts as a root cause: something specific in the logs or metrics that explains the
  symptom, starts before or together with it, and is not contradicted. Absolute proof is not
  needed, and a search that found nothing more does not weaken what was found.
- A resource that ran out is a symptom. The cause is what used it up or never released it, when
  the logs name it.
- State the most likely cause plainly, as one chain from the trigger to the symptom. Do not call it
  plausible, possible or a contributor. Your doubts belong in confidence and unconfirmed, never in
  root_cause.
- When the logs name a single suspect that fits, root_cause must name it, even if its share of the
  problem was not measured. Lower the confidence instead of answering null.
- If the findings show nothing of that kind, root_cause must be null and confidence below
  {threshold}. Generic errors and abnormal symptoms are not a cause, and neither is a component
  that merely reports them. An honest "not confirmed" is better than a guess.
- A document only shows that a problem is known. It never proves that it happened this time.
- evidence_ids: at most 8, only what supports the conclusion, including the trigger.
- actions: what to do now, in order, each with the doc_id that recommends it, or null if none does.
  Follow the most recent document when they disagree.
- unconfirmed: what is still an assumption.
"""


def collect_evidence(assignments: Iterable[Assignment]) -> dict[str, Evidence]:
    """Number all the evidence, so that the conclusion can cite it without copying it."""
    found = [
        evidence
        for assignment in assignments
        if assignment.result and assignment.result.output
        for evidence in assignment.result.output.evidence
    ]
    return {f"E{number}": evidence for number, evidence in enumerate(found, start=1)}


def collect_documents(assignments: Iterable[Assignment]) -> dict[str, str]:
    """Date of each document that the Knowledge Agent received, by doc_id."""
    documents = {}
    for assignment in assignments:
        if assignment.task.agent != "knowledge" or not assignment.result:
            continue
        for step in assignment.result.steps:
            if step.outcome.is_error:
                continue
            try:
                content = json.loads(step.outcome.text)
            except json.JSONDecodeError:  # The toolbox cut a long result.
                continue
            for item in content.get("results", [content]):
                documents[item["doc_id"]] = item["date"]
    return documents


def describe_findings(assignments: Iterable[Assignment]) -> str:
    """The summary that travels between agents, instead of the raw tool results."""
    parts = []
    next_id = 1
    for assignment in assignments:
        if not (result := assignment.result):
            continue
        header = f"## {assignment.task.agent}: {assignment.task.question}"
        if not (finding := result.output):
            parts.append(f"{header}\nFAILED, not analyzed: {result.failure}")
            continue
        lines = [header, f"Hypothesis ({finding.confidence:.2f}): {finding.hypothesis}"]
        for evidence in finding.evidence:
            when = f"{evidence.timestamp:%Y-%m-%d %H:%M:%S} " if evidence.timestamp else ""
            lines.append(f"E{next_id}: {when}[{evidence.source}] {evidence.excerpt}")
            next_id += 1
        lines += [f"Open question: {question}" for question in finding.open_questions]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


class Planner:
    def __init__(self, llm: LLM, specialists: Iterable[Specialist]) -> None:
        self._llm = llm
        listed = "\n".join(f"- {s.name}: {s.description}" for s in specialists)
        self._role = ROLE.format(specialists=listed)

    async def plan(self, incident: str) -> AgentResult[Plan]:
        return await run_agent(
            self._llm,
            system=self._role + PLAN.format(max_tasks=MAX_TASKS),
            task=f"Incident: {incident}",
            output_type=Plan,
            check=lambda plan, _steps: _check_tasks(plan.tasks, minimum=1),
        )

    async def review(self, brief: str, assignments: list[Assignment]) -> AgentResult[Review]:
        return await run_agent(
            self._llm,
            system=self._role + REVIEW,
            task=f"{brief}\n\n{describe_findings(assignments)}",
            output_type=Review,
            check=lambda review, _steps: _check_tasks(review.follow_ups, minimum=0),
        )

    async def conclude(self, brief: str, assignments: list[Assignment]) -> AgentResult[Conclusion]:
        evidence = collect_evidence(assignments)
        documents = collect_documents(assignments)
        listed = ", ".join(f"{doc_id} ({date})" for doc_id, date in documents.items()) or "none"
        findings = describe_findings(assignments)
        return await run_agent(
            self._llm,
            system=self._role + CONCLUDE.format(threshold=CONFIRMED_FROM),
            task=f"{brief}\n\n{findings}\n\nDocuments found: {listed}",
            output_type=Conclusion,
            check=lambda conclusion, _steps: _check_conclusion(
                conclusion, set(evidence), set(documents)
            ),
        )


def _check_tasks(tasks: list[Task], minimum: int) -> str | None:
    if minimum <= len(tasks) <= MAX_TASKS:
        return None
    return f"Expected between {minimum} and {MAX_TASKS} tasks, got {len(tasks)}"


def _check_conclusion(
    conclusion: Conclusion, evidence_ids: set[str], doc_ids: set[str]
) -> str | None:
    problems = []
    if unknown := set(conclusion.evidence_ids) - evidence_ids:
        problems.append(f"Unknown evidence ids: {', '.join(sorted(unknown))}")
    cited = {action.doc_id for action in conclusion.actions if action.doc_id}
    if unknown := cited - doc_ids:
        problems.append(f"Unknown documents: {', '.join(sorted(unknown))}")
    if conclusion.root_cause is None:
        if conclusion.confidence >= CONFIRMED_FROM:
            problems.append(f"Without a root cause, confidence must be below {CONFIRMED_FROM}")
    elif conclusion.confidence < CONFIRMED_FROM:
        problems.append(f"With confidence below {CONFIRMED_FROM}, root_cause must be null")
    elif not conclusion.evidence_ids:
        problems.append("A root cause needs evidence")
    return "\n".join(problems) or None
