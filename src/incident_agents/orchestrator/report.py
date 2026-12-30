"""Build the final report and render it as Markdown."""

from collections.abc import Iterable

from incident_agents.orchestrator.planner import collect_documents, collect_evidence
from incident_agents.state import (
    Assignment,
    Conclusion,
    Evidence,
    IncidentReport,
    RecommendedAction,
    TimelineEvent,
)


def build_report(
    incident: str, conclusion: Conclusion, assignments: list[Assignment]
) -> IncidentReport:
    """The model only chose ids. Excerpts, dates and the timeline are filled in from the data."""
    available = collect_evidence(assignments)
    documents = collect_documents(assignments)
    # Two agents, or two rounds, may bring the same line.
    chosen = [available[id_] for id_ in conclusion.evidence_ids]
    evidence = list({(item.excerpt, item.timestamp): item for item in chosen}.values())
    return IncidentReport(
        incident=incident,
        root_cause=conclusion.root_cause,
        confidence=conclusion.confidence,
        reasoning=conclusion.reasoning,
        evidence=evidence,
        timeline=_timeline(evidence),
        actions=[
            RecommendedAction(
                action=draft.action,
                doc_id=draft.doc_id,
                doc_date=documents[draft.doc_id] if draft.doc_id else None,
            )
            for draft in conclusion.actions
        ],
        unconfirmed=conclusion.unconfirmed,
        gaps=[
            f"{assignment.task.agent}: {assignment.result.failure}"
            for assignment in assignments
            if assignment.result and assignment.result.failure
        ],
    )


def _timeline(evidence: Iterable[Evidence]) -> list[TimelineEvent]:
    events = [
        TimelineEvent(timestamp=item.timestamp, source=item.source, event=item.excerpt)
        for item in evidence
        if item.timestamp
    ]
    return sorted(events, key=lambda event: event.timestamp)


def to_markdown(report: IncidentReport) -> str:
    cause = report.root_cause or "Not confirmed."
    sections = [
        ("Root cause", f"{cause}\n\nConfidence: {report.confidence:.0%}"),
        ("Reasoning", report.reasoning),
        ("Evidence", _bullets(f"[{e.source}] {e.excerpt}" for e in report.evidence)),
        (
            "Timeline (UTC)",
            _bullets(f"{e.timestamp:%Y-%m-%d %H:%M:%S} {e.event}" for e in report.timeline),
        ),
        ("Recommended actions", _bullets(_describe(action) for action in report.actions)),
        ("Not confirmed", _bullets(report.unconfirmed)),
        ("Not analyzed", _bullets(report.gaps)),
    ]
    body = "\n\n".join(f"## {title}\n\n{text}" for title, text in sections if text)
    return f"# Incident report\n\n{report.incident}\n\n{body}\n"


def _bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {' '.join(item.split())}" for item in items)


def _describe(action: RecommendedAction) -> str:
    if not action.doc_id:
        return f"{action.action} (no document)"
    return f"{action.action} ({action.doc_id}, {action.doc_date})"
