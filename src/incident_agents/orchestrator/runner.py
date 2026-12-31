"""The orchestrator loop, written by hand: plan, delegate, review, delegate again, conclude."""

import asyncio
import os
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

from incident_agents.agents.base import Specialist, investigate
from incident_agents.agents.knowledge import KNOWLEDGE
from incident_agents.agents.logs import LOGS
from incident_agents.agents.metrics import METRICS
from incident_agents.llm.base import LLM, AssistantMessage, LLMError, Message, ToolSpec
from incident_agents.mcp_client.toolbox import Server, connect
from incident_agents.observability.trace import Span, recording, span
from incident_agents.orchestrator.planner import Planner, describe_findings
from incident_agents.orchestrator.report import build_report, to_markdown
from incident_agents.state import (
    AgentName,
    AgentResult,
    Assignment,
    Finding,
    IncidentReport,
    InvestigationState,
    Task,
    ToolStep,
)

SPECIALISTS: dict[AgentName, Specialist] = {s.name: s for s in (LOGS, METRICS, KNOWLEDGE)}
AGENT_TIMEOUT_S = 240
TOKEN_BUDGET = 300_000
TRACE_FILE = "trace.jsonl"

OnEvent = Callable[[str, str], None]  # Who (an agent or "orchestrator") and what happened.


class InvestigationError(Exception):
    """The investigation stopped without a report. Its state is saved and can be resumed."""

    def __init__(self, message: str, run_id: str = "") -> None:
        super().__init__(message)
        self.run_id = run_id


def create_investigation(runs_dir: Path, incident: str) -> InvestigationState:
    """Save an investigation that has not started. Orchestrator.resume runs it."""
    run_id = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid4().hex[:4]}"
    state = InvestigationState(id=run_id, incident=incident)
    save_state(runs_dir, state)
    return state


def load_state(runs_dir: Path, run_id: str) -> InvestigationState:
    path = runs_dir / Path(run_id).name / "state.json"
    if not path.exists():
        raise InvestigationError(f"There is no investigation {run_id}")
    return InvestigationState.model_validate_json(path.read_text(encoding="utf-8"))


def save_state(runs_dir: Path, state: InvestigationState) -> None:
    directory = runs_dir / state.id
    directory.mkdir(parents=True, exist_ok=True)
    # Write aside and swap, so that a crash never leaves half a file.
    temporary = directory / "state.json.tmp"
    temporary.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    os.replace(temporary, directory / "state.json")


class BudgetedLLM:
    """Refuses new requests once the specialists have spent the token budget."""

    def __init__(self, llm: LLM, budget: int, spent: int) -> None:
        self._llm = llm
        self._budget = budget
        self._spent = spent

    async def complete(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        output_type: type[BaseModel],
    ) -> AssistantMessage:
        if self._spent >= self._budget:
            raise LLMError(f"The token budget of {self._budget} is spent")
        reply = await self._llm.complete(
            system=system, messages=messages, tools=tools, output_type=output_type
        )
        self._spent += reply.usage.input_tokens + reply.usage.output_tokens
        return reply


class Orchestrator:
    def __init__(
        self,
        llm: LLM,
        servers: Mapping[AgentName, Server],
        runs_dir: Path,
        on_event: OnEvent = lambda _who, _what: None,
        token_budget: int = TOKEN_BUDGET,
    ) -> None:
        self._llm = llm
        self._servers = servers
        self._runs_dir = runs_dir
        self._on_event = on_event
        self._token_budget = token_budget
        # The planner is not limited, so a report is still written when the budget runs out.
        self._planner = Planner(llm, SPECIALISTS.values())

    async def start(self, incident: str) -> InvestigationState:
        return await self._run(create_investigation(self._runs_dir, incident))

    async def resume(self, run_id: str) -> InvestigationState:
        """Continue a saved investigation. Finished work is kept, and failed work is retried."""
        state = load_state(self._runs_dir, run_id)
        if state.report:
            return state
        state.failure = None
        for assignment in state.assignments:
            if assignment.result and assignment.result.failure:
                assignment.result = None
        return await self._run(state)

    async def _run(self, state: InvestigationState) -> InvestigationState:
        self._save(state)
        # A resumed investigation adds a second tree to the same file.
        trace = self._runs_dir / state.id / TRACE_FILE
        with recording(trace), span("investigation", state.id, state.incident) as whole:
            report = await self._investigate(state)
            whole.output = report.model_dump_json()
        return state

    async def _investigate(self, state: InvestigationState) -> IncidentReport:
        spent = state.usage.input_tokens + state.usage.output_tokens
        llm = BudgetedLLM(self._llm, self._token_budget, spent)  # Shared by all specialists.
        if state.plan is None:
            state.plan = await self._decide(state, "plan", self._planner.plan(state.incident))
            self._assign(state, 1, state.plan.tasks)
            self._on_event("orchestrator", f"plan: {state.plan.reasoning}")
        await self._delegate(state, 1, llm)
        if state.review is None:
            review = self._planner.review(state.brief, state.assignments)
            state.review = await self._decide(state, "review", review)
            self._assign(state, 2, state.review.follow_ups)
            self._on_event("orchestrator", f"review: {state.review.reasoning}")
        await self._delegate(state, 2, llm)
        conclusion = await self._decide(
            state, "conclude", self._planner.conclude(state.brief, state.assignments)
        )
        state.report = build_report(state.incident, conclusion, state.assignments)
        self._save(state)
        markdown = self._runs_dir / state.id / "report.md"
        markdown.write_text(to_markdown(state.report), encoding="utf-8")
        return state.report

    def _assign(self, state: InvestigationState, round_: int, tasks: list[Task]) -> None:
        state.assignments += [Assignment(round=round_, task=task) for task in tasks]
        self._save(state)

    async def _delegate(self, state: InvestigationState, round_: int, llm: LLM) -> None:
        """Independent tasks run in parallel. Those that need findings run after them."""
        pending = [a for a in state.assignments if a.round == round_ and a.result is None]
        for wave in (
            [a for a in pending if not a.task.needs_findings],
            [a for a in pending if a.task.needs_findings],
        ):
            known = describe_findings(state.assignments)
            async with asyncio.TaskGroup() as group:
                for assignment in wave:
                    group.create_task(self._work(state, assignment, known, llm))

    async def _work(
        self, state: InvestigationState, assignment: Assignment, known: str, llm: LLM
    ) -> None:
        name = assignment.task.agent
        self._on_event(name, f"question: {assignment.task.question}")
        task = f"{state.brief}\n\nYour question: {assignment.task.question}"
        if known:
            task += f"\n\nWhat the team knows so far:\n\n{known}"

        def on_step(step: ToolStep) -> None:
            mark = " (error)" if step.outcome.is_error else ""
            self._on_event(name, f"{step.call.name} {step.call.arguments}{mark}")

        result: AgentResult[Finding]
        title = f"{name} (round {assignment.round})"
        with span("agent", title, assignment.task.question) as work:
            try:
                async with (
                    asyncio.timeout(AGENT_TIMEOUT_S),
                    connect(self._servers[name]) as toolbox,
                ):
                    result = await investigate(SPECIALISTS[name], llm, toolbox, task, on_step)
            except TimeoutError:
                result = AgentResult(failure=f"No answer within {AGENT_TIMEOUT_S} seconds")
            except Exception as error:  # One broken server must not stop the other agents.
                result = AgentResult(failure=f"Unexpected {type(error).__name__}")
            _record(work, result)
        assignment.result = result
        state.usage += result.usage
        self._save(state)
        outcome = result.output.hypothesis if result.output else f"FAILED: {result.failure}"
        self._on_event(name, f"finding: {outcome}")

    async def _decide[T: BaseModel](
        self, state: InvestigationState, step: str, work: Awaitable[AgentResult[T]]
    ) -> T:
        """Run one step of the orchestrator. Nothing can replace it, so a failure stops here."""
        with span("agent", f"orchestrator: {step}") as decision:
            result = await work
            _record(decision, result)
        state.usage += result.usage
        if result.output is None:
            state.failure = result.failure
            self._save(state)
            raise InvestigationError(f"{result.failure} (investigation {state.id})", state.id)
        return result.output

    def _save(self, state: InvestigationState) -> None:
        save_state(self._runs_dir, state)


def _record[T: BaseModel](step: Span, result: AgentResult[T]) -> None:
    step.error = result.failure
    step.output = result.output.model_dump_json() if result.output else ""
