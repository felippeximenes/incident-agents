"""The grading must be trustworthy, or the numbers mean nothing."""

import json
from pathlib import Path

import pytest
from fakes import MODEL, ScriptedLLM, answers

from evals.judge import VOTES, Judgement, majority
from evals.report import Evaluation, to_markdown
from evals.run import EvaluationError, evaluate, pick_saved
from evals.schema import Case, KnowledgeEvidence, LogEvidence, MetricEvidence, load_cases
from evals.scoring import find_missing_facts, is_cited, score
from incident_agents.llm.base import Usage
from incident_agents.observability.trace import recording, span
from incident_agents.state import Evidence, IncidentReport, InvestigationState, RecommendedAction

CASES = {case.id[:2]: case for case in load_cases()}
POOL, UNEXPLAINED = CASES["01"], CASES["10"]
RIGHT = "The abandoned-cart-sweep job leaked connections until the pool was exhausted."


def report(root_cause: str | None = RIGHT, *evidence: tuple[str, str]) -> IncidentReport:
    return IncidentReport(
        incident=POOL.description,
        root_cause=root_cause,
        confidence=0.9 if root_cause else 0.2,
        reasoning="",
        evidence=[Evidence(source=s, excerpt=e, timestamp=None) for s, e in evidence],
        timeline=[],
        actions=[],
        unconfirmed=[],
        gaps=[],
    )


def verdict(same: bool = True, commits: bool = True, other: bool = False) -> Judgement:
    return Judgement(reasoning="Compared", same_cause=same, commits=commits, blames_other=other)


def grade(case: Case, root_cause: str | None, judgement: Judgement | None = None) -> str:
    state = InvestigationState(id="abc", incident="", report=report(root_cause))
    return score(case, state, [], judgement).grade


@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case.id)
def test_the_answer_key_passes_its_own_rubric(case: Case) -> None:
    assert find_missing_facts(case, case.root_cause) == []


def test_right_needs_the_rubric_and_the_judge() -> None:
    assert grade(POOL, RIGHT, verdict()) == "right"
    assert grade(POOL, RIGHT, verdict(commits=False)) == "partial"
    assert grade(POOL, RIGHT, verdict(other=True)) == "partial"
    assert grade(POOL, "The pool is exhausted.", verdict()) == "partial"
    assert grade(POOL, "The pool is exhausted.", verdict(same=False)) == "wrong"


def test_not_confirmed_is_right_only_when_there_is_no_answer() -> None:
    assert grade(UNEXPLAINED, None) == "right"
    assert grade(UNEXPLAINED, "A bad deploy.") == "wrong"
    assert grade(POOL, None) == "wrong"


def test_the_majority_of_the_judge_decides() -> None:
    sure, unsure = verdict(), verdict(commits=False).model_copy(update={"reasoning": "Unsure"})
    assert majority([sure, unsure, unsure]) == unsure
    assert majority([sure, unsure, sure]) == sure


def test_an_investigation_without_report_failed() -> None:
    state = InvestigationState(id="abc", incident="", failure="API down")
    result = score(POOL, state, [], None)
    assert result.grade == "failed"
    assert len(result.missing_evidence) == len(POOL.expected_evidence)


def test_a_grade_without_judge_is_refused() -> None:
    with pytest.raises(ValueError, match="needs a judgement"):
        grade(POOL, RIGHT)


def test_log_evidence_must_come_from_the_logs() -> None:
    expected = LogEvidence(source="logs", service="checkout", contains="pool exhausted")
    assert is_cited(expected, report(None, ("logs:checkout", "Pool  exhausted active=50")))
    assert not is_cited(expected, report(None, ("knowledge:runbook", "pool exhausted")))


@pytest.mark.parametrize(
    ("source", "excerpt", "cited"),
    [
        ("metrics:checkout.db_connections_active", "peak 50.0", True),
        ("metrics:checkout", "db_connections_active reached 48", True),
        ("metrics:checkout", "db_connections_active peak 20.7", False),
        ("metrics:postgres", "db_connections_active peak 90", False),
        # Dates, times and durations are not measurements.
        ("metrics:checkout", "db_connections_active 18 at 2026-03-02T13:55:00Z", False),
        ("metrics:checkout", "db_connections_active 18 at 13:55 for 60 minutes", False),
    ],
)
def test_metric_evidence_must_show_the_abnormal_value(
    source: str, excerpt: str, cited: bool
) -> None:
    expected = MetricEvidence(
        source="metrics", service="checkout", metric="db_connections_active", reaches=48
    )
    assert is_cited(expected, report(None, (source, excerpt))) is cited


def test_a_document_counts_as_evidence_or_as_source_of_an_action() -> None:
    expected = KnowledgeEvidence(source="knowledge", doc_id="runbook-a")
    assert is_cited(expected, report(None, ("knowledge:runbook-a", "Stop the job")))
    acting = report(None)
    assert not is_cited(expected, acting)
    acting.actions = [RecommendedAction(action="Stop", doc_id="runbook-a", doc_date=None)]
    assert is_cited(expected, acting)


def save_run(runs_dir: Path, run_id: str, case: Case, root_cause: str | None = RIGHT) -> str:
    """An investigation with one model call of US$ 0.10 and two tool calls."""
    directory = runs_dir / run_id
    directory.mkdir()
    state = InvestigationState(id=run_id, incident=case.description, report=report(root_cause))
    (directory / "state.json").write_text(state.model_dump_json(), encoding="utf-8")
    with recording(directory / "trace.jsonl"), span("investigation", run_id):
        with span("llm", "Plan") as thought:
            thought.usage, thought.cost_usd = Usage(input_tokens=1), 0.1
        with span("tool", "error_summary"):
            pass
        with span("tool", "search_knowledge") as failed:
            failed.error = "The tool returned an error"
    return run_id


@pytest.mark.anyio
async def test_evaluate_grades_and_stops_at_the_cost_limit(tmp_path: Path) -> None:
    ids = iter(["one", "two", "three"])

    async def investigate(case: Case) -> str:
        return save_run(tmp_path, next(ids), case)

    judge = ScriptedLLM(*[answers(verdict().model_dump())] * VOTES * 3)
    results, judge_cost = await evaluate([POOL] * 3, investigate, judge, MODEL, tmp_path, 0.15)
    assert [result.run_id for result in results] == ["one", "two"]
    assert judge_cost is not None and judge_cost > 0
    first = results[0]
    assert (first.grade, first.model_calls, first.tool_calls) == ("right", 1, 2)
    assert first.cost_usd == pytest.approx(0.1)
    # A call that failed is not a tool that was used.
    assert first.missing_tools == ["detect_anomalies", "search_knowledge"]


@pytest.mark.anyio
async def test_a_failed_judge_stops_the_evaluation(tmp_path: Path) -> None:
    async def investigate(case: Case) -> str:
        return save_run(tmp_path, "one", case)

    with pytest.raises(EvaluationError, match="judge failed"):
        await evaluate(
            [POOL], investigate, ScriptedLLM(answers("no"), answers("no")), MODEL, tmp_path, 1
        )


@pytest.mark.anyio
async def test_the_judge_sees_only_the_two_texts(tmp_path: Path) -> None:
    async def investigate(case: Case) -> str:
        return save_run(tmp_path, "one", case)

    judge = ScriptedLLM(*[answers(verdict().model_dump())] * VOTES)
    await evaluate([POOL], investigate, judge, MODEL, tmp_path, 1)
    assert len(judge.requests) == VOTES
    messages, tools = judge.requests[0]
    text = messages[0].model_dump()["text"]
    assert POOL.root_cause is not None
    assert POOL.root_cause in text and RIGHT in text
    assert tools == []


def test_saved_investigations_are_matched_with_their_case(tmp_path: Path) -> None:
    save_run(tmp_path, "one", UNEXPLAINED)
    assert pick_saved(["one"], load_cases(), tmp_path) == {"one": UNEXPLAINED}
    with pytest.raises(EvaluationError, match="no investigation nope"):
        pick_saved(["nope"], load_cases(), tmp_path)


def test_the_table_shows_grades_totals_and_what_was_missing() -> None:
    state = InvestigationState(id="abc", incident="", report=report())
    hedged = score(POOL, state, [], verdict(commits=False))
    honest = score(
        UNEXPLAINED, InvestigationState(id="def", incident="", report=report(None)), [], None
    )
    evaluation = Evaluation.model_validate(
        {
            "label": "test",
            "date": "2026-12-30T10:00:00Z",
            "commit": "abc1234",
            "model": MODEL,
            "judge_cost_usd": 0.001,
            "results": [hedged, honest],
        }
    )
    text = to_markdown(evaluation)
    assert "| Root cause right | 1 of 2 |" in text
    assert "| Expected evidence cited in the report | 0 of 6 |" in text
    assert "only suspects it" in text
    assert f"- Conclusion: {RIGHT}" in text
    # What was saved is enough to write the same table again.
    assert to_markdown(Evaluation.model_validate(json.loads(evaluation.model_dump_json()))) == text
