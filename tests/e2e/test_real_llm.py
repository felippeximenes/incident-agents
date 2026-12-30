"""Paid tests against the real model. Run on request: uv run pytest -m llm"""

from pathlib import Path

import pytest
from openai import AsyncOpenAI

from evals.schema import load_cases
from incident_agents.agents.logs import investigate_logs
from incident_agents.config import load_settings
from incident_agents.llm.openai import OpenAILLM
from incident_agents.mcp_client.toolbox import connect
from servers.logs_server.server import create_server


@pytest.mark.llm
@pytest.mark.anyio
async def test_logs_agent_solves_the_first_case(data_dir: Path) -> None:
    settings = load_settings()
    case = load_cases()[0]
    async with (
        AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value()) as client,
        connect(create_server(data_dir / "logs")) as toolbox,
    ):
        llm = OpenAILLM(client, settings.openai_model)
        result = await investigate_logs(llm, toolbox, case.description)
    assert result.finding is not None, result.failure
    assert any("pool" in evidence.excerpt for evidence in result.finding.evidence)
