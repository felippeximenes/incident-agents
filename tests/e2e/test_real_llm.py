"""Paid tests: the ten cases against the real model. Run on request: uv run pytest -m llm

Needs OPENAI_API_KEY, generated data, and Postgres with the knowledge base ingested. The reports
stay in runs/. Whether each root cause is right is measured by the evaluation, not here.
"""

import pytest

from evals.schema import Case, load_cases
from incident_agents.cli import run_investigation
from incident_agents.config import load_settings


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
