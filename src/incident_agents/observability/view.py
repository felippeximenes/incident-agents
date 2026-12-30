"""Show a trace as readable text: who did what, in which order, and why."""

from collections.abc import Iterable, Iterator

from incident_agents.llm.base import Usage
from incident_agents.observability.trace import Span
from incident_agents.state import AgentName, Conclusion, Finding, IncidentReport, Plan, Review

CLIP_CHARS = 160
AGENTS: set[AgentName] = {"logs", "metrics", "knowledge"}


def render(spans: list[Span], full: bool = False) -> str:
    """Spans must be sorted by start time. With full, no text is shortened."""
    return "\n".join(_View(spans, full).lines()) + "\n"


class _View:
    def __init__(self, spans: list[Span], full: bool) -> None:
        self._spans = spans
        self._full = full
        self._start = spans[0].started_at
        ids = {span.id for span in spans}
        self._children: dict[str | None, list[Span]] = {}
        for span in spans:
            # After a crash the parent may be missing, and its children move to the top.
            parent = span.parent_id if span.parent_id in ids else None
            self._children.setdefault(parent, []).append(span)

    def lines(self) -> Iterator[str]:
        for span in self._children[None]:
            show = self._investigation if span.kind == "investigation" else self._step
            yield from show(span)
        yield ""
        yield from self._totals()

    def _investigation(self, span: Span) -> Iterator[str]:
        yield f"INVESTIGATION {span.name} ({span.duration_s:.1f}s)"
        yield f"  {self._text(span.input)}"
        for child in self._children.get(span.id, []):
            yield ""
            yield from self._step(child)
        yield ""
        if span.error:
            yield f"STOPPED: {span.error}"
        if span.output:
            yield from self._report(IncidentReport.model_validate_json(span.output))

    def _step(self, span: Span) -> Iterator[str]:
        """An agent, with its calls to the model and to the tools."""
        children = self._children.get(span.id, [])
        cost = _dollars(child.cost_usd for child in children if child.kind == "llm")
        # The start shows which agents worked at the same time.
        offset = (span.started_at - self._start).total_seconds()
        yield f"{span.name.upper()}  at {offset:.1f}s, took {span.duration_s:.1f}s, {cost}"
        if span.input:
            yield f"  question: {self._text(span.input)}"
        for child in children:
            yield f"  {self._call(child)}"
            if child.kind == "tool":
                yield f"      -> {self._text(child.output)}"
        if span.error:
            yield f"  FAILED: {self._text(span.error)}"
        if span.output:
            yield from (f"  {line}" for line in self._answer(span))

    def _call(self, span: Span) -> str:
        if span.kind == "tool":
            mark = " (error)" if span.error else ""
            return f"  tool {span.name} {self._text(span.input)} {span.duration_s:.2f}s{mark}"
        tokens = _tokens(span.usage) if span.usage else "no answer"
        problem = f"  PROBLEM: {self._text(span.error)}" if span.error else ""
        return f"model: {self._text(span.output)} {span.duration_s:.1f}s, {tokens}{problem}"

    def _answer(self, span: Span) -> Iterator[str]:
        match span.name:
            case "orchestrator: plan":
                plan = Plan.model_validate_json(span.output)
                yield f"why: {self._text(plan.reasoning)}"
                yield f"asked: {', '.join(task.agent for task in plan.tasks)}"
            case "orchestrator: review":
                review = Review.model_validate_json(span.output)
                yield f"why: {self._text(review.reasoning)}"
                yield f"asked: {', '.join(t.agent for t in review.follow_ups) or 'nothing more'}"
            case "orchestrator: conclude":
                conclusion = Conclusion.model_validate_json(span.output)
                yield f"cause ({conclusion.confidence:.0%}): {self._text(conclusion.root_cause)}"
            case _:
                finding = Finding.model_validate_json(span.output)
                yield f"answer ({finding.confidence:.0%}): {self._text(finding.hypothesis)}"

    def _report(self, report: IncidentReport) -> Iterator[str]:
        """Never shortened: this is what the trace has to explain."""
        yield f"CONCLUSION ({report.confidence:.0%}): {report.root_cause or 'Not confirmed.'}"
        yield f"  why: {_one_line(report.reasoning)}"
        found_by = self._found_by()
        for evidence in report.evidence:
            who = found_by.get(evidence.excerpt, "unknown")
            yield f"  evidence from {who}: {_one_line(evidence.excerpt)}"
        for item in report.unconfirmed:
            yield f"  not confirmed: {_one_line(item)}"
        for gap in report.gaps:
            yield f"  not analyzed: {_one_line(gap)}"

    def _found_by(self) -> dict[str, str]:
        found: dict[str, str] = {}
        for span in self._spans:
            if span.kind == "agent" and span.output and span.name.split()[0] in AGENTS:
                for evidence in Finding.model_validate_json(span.output).evidence:
                    found.setdefault(evidence.excerpt, span.name)
        return found

    def _totals(self) -> Iterator[str]:
        llm = [span for span in self._spans if span.kind == "llm"]
        tools = [span for span in self._spans if span.kind == "tool"]
        usage = sum((span.usage for span in llm if span.usage), Usage())
        failed = sum(1 for span in tools if span.error)
        yield (
            f"TOTAL: {len(llm)} model calls, {len(tools)} tool calls ({failed} failed), "
            f"{_tokens(usage)}, {_dollars(span.cost_usd for span in llm)} (estimated)"
        )

    def _text(self, text: str | None) -> str:
        line = _one_line(text or "none")
        return line if self._full or len(line) <= CLIP_CHARS else f"{line[:CLIP_CHARS]}..."


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _tokens(usage: Usage) -> str:
    cached = f" ({usage.cached_input_tokens} cached)" if usage.cached_input_tokens else ""
    return f"{usage.input_tokens} tokens in{cached}, {usage.output_tokens} out"


def _dollars(costs: Iterable[float | None]) -> str:
    known = list(costs)
    if None in known:
        return "unknown cost"
    return f"US$ {sum(cost or 0 for cost in known):.4f}"
