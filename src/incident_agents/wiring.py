"""Connects the orchestrator to the real model and servers, for the CLI, the API and the evals."""

import os
import sys

from mcp import StdioServerParameters
from openai import AsyncOpenAI

from incident_agents.config import PROJECT_ROOT, Settings
from incident_agents.llm.openai import OpenAILLM
from incident_agents.mcp_client.toolbox import Server
from incident_agents.orchestrator.runner import SPECIALISTS, OnEvent, Orchestrator
from incident_agents.state import AgentName, InvestigationState

LLM_TIMEOUT_S = 90
RUNS_DIR = PROJECT_ROOT / "runs"


def find_servers() -> dict[AgentName, Server]:
    """Use the server at LOGS_SERVER_URL and so on. Without a URL, start it here over stdio."""
    return {
        name: os.environ.get(f"{name.upper()}_SERVER_URL")
        or StdioServerParameters(
            command=sys.executable, args=["-m", f"servers.{name}_server"], cwd=PROJECT_ROOT
        )
        for name in SPECIALISTS
    }


async def run_investigation(
    settings: Settings, incident: str, run_id: str, on_event: OnEvent
) -> InvestigationState:
    """Start a new investigation, or continue the one with run_id."""
    key = settings.openai_api_key.get_secret_value()
    async with AsyncOpenAI(api_key=key, timeout=LLM_TIMEOUT_S) as client:
        llm = OpenAILLM(client, settings.openai_model)
        orchestrator = Orchestrator(llm, find_servers(), RUNS_DIR, on_event)
        if run_id:
            return await orchestrator.resume(run_id)
        return await orchestrator.start(incident)
