"""Grades one saved investigation. Everything here is plain code: same input, same grade."""

import re
from typing import Literal

from pydantic import BaseModel

from evals.judge import Judgement
from evals.schema import Case, Evidence, KnowledgeEvidence, LogEvidence, MetricEvidence
from incident_agents.observability.trace import Span
from incident_agents.state import IncidentReport, InvestigationState

Grade = Literal["right", "partial", "wrong", "failed"]

# Digits that are not measurements: dates, times of day and durations in minutes.
NOT_A_VALUE = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?|\d{1,2}:\d{2}(?::\d{2})?|\d+[- ]min\w*", re.IGNORECASE
)
NUMBER = re.compile(r"\d+(?:\.\d+)?")


class Result(BaseModel):
    case_id: str
    run_id: str
    grade: Grade
    root_cause: str | None
    confidence: float | None
    missing_facts: list[str]  # From the rubric.
    judgement: Judgement | None  # None when there was nothing to compare.
    expected_evidence: int
    missing_evidence: list[str]
    missing_tools: list[str]
    model_calls: int
    tool_calls: int
    seconds: float
    cost_usd: float | None  # None when the price of the model is unknown.
    failure: str | None


def score(
    case: Case, state: InvestigationState, spans: list[Span], judgement: Judgement | None
) -> Result:
    report = state.report
    missing_facts = find_missing_facts(case, report.root_cause) if report else []
    model = [span for span in spans if span.kind == "llm"]
    tools = [span for span in spans if span.kind == "tool"]
    costs = [span.cost_usd for span in model if span.usage]
    used = {span.name for span in tools if not span.error}
    return Result(
        case_id=case.id,
        run_id=state.id,
        grade=grade(case, report, missing_facts, judgement),
        root_cause=report.root_cause if report else None,
        confidence=report.confidence if report else None,
        missing_facts=missing_facts,
        judgement=judgement,
        expected_evidence=len(case.expected_evidence),
        missing_evidence=[
            _name(expected)
            for expected in case.expected_evidence
            if report is None or not is_cited(expected, report)
        ],
        missing_tools=[tool for tool in case.expected_tools if tool not in used],
        model_calls=len(model),
        tool_calls=len(tools),
        seconds=sum(span.duration_s for span in spans if span.kind == "investigation"),
        cost_usd=None if None in costs else sum(cost or 0 for cost in costs),
        failure=state.failure,
    )


def grade(
    case: Case,
    report: IncidentReport | None,
    missing_facts: list[str],
    judgement: Judgement | None,
) -> Grade:
    if report is None:
        return "failed"
    if case.root_cause is None or report.root_cause is None:
        # Admitting that the cause is unknown is only right when nobody could know it.
        return "right" if case.root_cause == report.root_cause else "wrong"
    if judgement is None:
        raise ValueError(f"{case.id} needs a judgement")
    if not judgement.same_cause and missing_facts:
        return "wrong"
    agrees = judgement.same_cause and judgement.commits and not judgement.blames_other
    return "right" if agrees and not missing_facts else "partial"


def find_missing_facts(case: Case, root_cause: str | None) -> list[str]:
    text = _plain(root_cause or "")
    return [
        wordings[0]
        for wordings in case.required_facts
        if not any(_plain(wording) in text for wording in wordings)
    ]


def is_cited(expected: Evidence, report: IncidentReport) -> bool:
    """Whether the final report shows it. Found by an agent but left out does not count."""
    match expected:
        case LogEvidence():
            return any(
                item.source.startswith("logs") and _plain(expected.contains) in _plain(item.excerpt)
                for item in report.evidence
            )
        case MetricEvidence():
            return any(_shows(expected, f"{e.source} {e.excerpt}") for e in report.evidence)
        case KnowledgeEvidence():
            sources = [item.source for item in report.evidence]
            sources += [action.doc_id or "" for action in report.actions]
            return any(expected.doc_id in source for source in sources)


def _shows(expected: MetricEvidence, text: str) -> bool:
    plain = _plain(text)
    if _plain(expected.service) not in plain or _plain(expected.metric) not in plain:
        return False
    values = NUMBER.findall(NOT_A_VALUE.sub(" ", text))
    return any(float(value) >= expected.reaches for value in values)


def _plain(text: str) -> str:
    """Ignore case, spacing, and the difference between rate-limit, rate_limit and rate limit."""
    return re.sub(r"[-_\s]+", " ", text).lower()


def _name(expected: Evidence) -> str:
    match expected:
        case LogEvidence():
            return f"log '{expected.contains}'"
        case MetricEvidence():
            return f"metric {expected.service}.{expected.metric}"
        case KnowledgeEvidence():
            return f"document {expected.doc_id}"
