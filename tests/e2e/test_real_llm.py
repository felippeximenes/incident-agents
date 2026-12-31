"""Paid tests: the ten cases and the evaluation judge. On request: uv run pytest -m llm

Needs OPENAI_API_KEY, generated data, and Postgres with the knowledge base ingested. The reports
stay in runs/. Whether each root cause is right is measured by the evaluation, not here.
"""

import pytest
from openai import AsyncOpenAI

from evals.judge import judge
from evals.schema import Case, load_cases
from incident_agents.config import load_settings
from incident_agents.llm.openai import OpenAILLM
from incident_agents.wiring import run_investigation


@pytest.mark.llm
@pytest.mark.anyio
@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case.id)
async def test_case_ends_with_a_valid_report(case: Case) -> None:
    state = await run_investigation(load_settings(), case.description, "", lambda *_: None)
    report = state.report
    assert report is not None
    assert report.gaps == []
    if case.root_cause is None:
        assert report.root_cause is None


@pytest.mark.llm
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("conclusion", "same_cause", "commits"),
    [
        ("The abandoned-cart-sweep job kept connections until the pool of 50 ran out.", True, True),
        (
            "The connection pool ran out. It is possible that the abandoned-cart-sweep job did not "
            "return its connections, but the evidence does not show that it caused this.",
            True,
            False,
        ),
        ("A traffic peak from a campaign used all the connections.", False, None),
    ],
)
async def test_the_judge_tells_sure_from_unsure_and_wrong(
    conclusion: str, same_cause: bool, commits: bool | None
) -> None:
    known = load_cases()[0].root_cause
    assert known is not None
    settings = load_settings()
    async with AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value()) as client:
        answer = await judge(OpenAILLM(client, settings.openai_model), known, conclusion)
    assert answer.output is not None
    assert answer.output.same_cause is same_cause
    if commits is not None:
        assert answer.output.commits is commits
