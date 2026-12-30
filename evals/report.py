"""Turns results into a Markdown table."""

from collections import Counter
from collections.abc import Iterable, Iterator

from pydantic import AwareDatetime, BaseModel

from evals.scoring import Result


class Evaluation(BaseModel):
    """Saved as JSON next to the Markdown, so a table can be checked without paying again."""

    label: str
    date: AwareDatetime
    commit: str
    model: str
    judge_cost_usd: float | None
    results: list[Result]


def to_markdown(evaluation: Evaluation) -> str:
    return "\n".join(_lines(evaluation)) + "\n"


def _lines(evaluation: Evaluation) -> Iterator[str]:
    results = evaluation.results
    grades = Counter(result.grade for result in results)
    expected = sum(result.expected_evidence for result in results)
    cited = expected - sum(len(result.missing_evidence) for result in results)
    all_tools = sum(1 for result in results if not result.missing_tools)
    seconds = [result.seconds for result in results]

    yield f"# Evaluation: {evaluation.label}"
    yield ""
    yield f"- Date: {evaluation.date:%Y-%m-%d %H:%M} UTC"
    yield f"- Code: commit {evaluation.commit}"
    yield f"- Model, for the agents and the judge: {evaluation.model}"
    yield f"- Investigations: {len(results)}, on synthetic data"
    yield ""
    yield "## Summary"
    yield ""
    yield "| Measure | Result |"
    yield "|---|---|"
    for name in ("right", "partial", "wrong", "failed"):
        yield f"| Root cause {name} | {grades[name]} of {len(results)} |"
    yield f"| Expected evidence cited in the report | {cited} of {expected} |"
    yield f"| Investigations that used every expected tool | {all_tools} of {len(results)} |"
    yield f"| Average time | {sum(seconds) / len(seconds):.0f} s |"
    yield f"| Average cost | {_dollars(_total(results), len(results))} |"
    yield f"| Total cost of the investigations | {_dollars(_total(results))} |"
    yield f"| Total cost of the judge | {_dollars(evaluation.judge_cost_usd)} |"
    yield ""
    yield "Costs are estimated from the tokens that the API reports."
    yield ""
    yield "## Investigations"
    yield ""
    yield (
        "| Case | Root cause | Rubric | Judge | Confidence | Evidence | Tools "
        "| Model calls | Tool calls | Time | Cost |"
    )
    yield "|---|---|---|---|---|---|---|---|---|---|---|"
    for result in results:
        yield _row(result)
    if problems := [result for result in results if _has_problem(result)]:
        yield ""
        yield "## What was missing"
        for result in problems:
            yield ""
            yield from _details(result)


def _row(result: Result) -> str:
    cited = result.expected_evidence - len(result.missing_evidence)
    confidence = "-" if result.confidence is None else f"{result.confidence:.0%}"
    cells = [
        result.case_id,
        f"**{result.grade}**",
        "-" if result.judgement is None else "incomplete" if result.missing_facts else "complete",
        _verdict(result),
        confidence,
        f"{cited}/{result.expected_evidence}",
        "all" if not result.missing_tools else f"without {', '.join(result.missing_tools)}",
        str(result.model_calls),
        str(result.tool_calls),
        f"{result.seconds:.0f} s",
        _dollars(result.cost_usd),
    ]
    return f"| {' | '.join(cells)} |"


def _verdict(result: Result) -> str:
    if not (judgement := result.judgement):
        return "-"
    if not judgement.same_cause:
        return "other cause"
    if judgement.blames_other:
        return "blames another too"
    return "agrees" if judgement.commits else "only suspects it"


def _has_problem(result: Result) -> bool:
    return result.grade != "right" or bool(result.missing_evidence or result.missing_tools)


def _details(result: Result) -> Iterator[str]:
    yield f"### {result.case_id} ({result.run_id})"
    yield ""
    if result.failure:
        yield f"- Stopped: {_one_line(result.failure)}"
    if result.grade != "right":
        yield f"- Conclusion: {_one_line(result.root_cause or 'not confirmed')}"
        if result.judgement:
            yield f"- Judge: {_one_line(result.judgement.reasoning)}"
    if result.missing_facts:
        yield f"- Facts not mentioned: {', '.join(result.missing_facts)}"
    if result.missing_evidence:
        yield f"- Evidence not cited: {', '.join(result.missing_evidence)}"
    if result.missing_tools:
        yield f"- Tools not used: {', '.join(result.missing_tools)}"


def _total(results: Iterable[Result]) -> float | None:
    costs = [result.cost_usd for result in results]
    return None if None in costs else sum(cost or 0 for cost in costs)


def _dollars(cost: float | None, count: int = 1) -> str:
    return "unknown" if cost is None else f"US$ {cost / count:.4f}"


def _one_line(text: str) -> str:
    return " ".join(text.split())
