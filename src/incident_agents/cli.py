"""Command line: uv run incident-agents investigate "..." """

import asyncio
import sys
from typing import Annotated

import typer
from mcp import StdioServerParameters
from openai import AsyncOpenAI

from incident_agents.config import PROJECT_ROOT, ConfigError, Settings, load_settings
from incident_agents.llm.openai import OpenAILLM
from incident_agents.orchestrator.report import to_markdown
from incident_agents.orchestrator.runner import InvestigationError, OnEvent, Orchestrator
from incident_agents.state import AgentName, InvestigationState

PREVIEW_CHARS = 300
LLM_TIMEOUT_S = 90
RUNS_DIR = PROJECT_ROOT / "runs"


def stdio_server(module: str) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", module], cwd=PROJECT_ROOT)


SERVERS: dict[AgentName, StdioServerParameters] = {
    "logs": stdio_server("servers.logs_server"),
    "metrics": stdio_server("servers.metrics_server"),
    "knowledge": stdio_server("servers.knowledge_server"),
}

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


@app.callback()
def main() -> None:
    """Investigate incidents of ShopLite, a fictional store with synthetic data."""


@app.command()
def investigate(
    incident: Annotated[str, typer.Argument(help="What happened, with date and time in UTC.")],
) -> None:
    """Investigate an incident with all the agents. Calls the paid OpenAI API."""
    _run(incident=incident)


@app.command()
def resume(
    run_id: Annotated[str, typer.Argument(help="Folder name of the investigation in runs/.")],
) -> None:
    """Continue an investigation that stopped, without repeating the finished work."""
    _run(run_id=run_id)


def _run(incident: str = "", run_id: str = "") -> None:
    try:
        state = asyncio.run(run_investigation(load_settings(), incident, run_id, _print_event))
    except (ConfigError, InvestigationError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    assert state.report is not None
    typer.echo(f"\n{to_markdown(state.report)}")
    usage = state.usage
    typer.echo(
        f"Saved in runs/{state.id}. {usage.input_tokens} input tokens "
        f"({usage.cached_input_tokens} cached), {usage.output_tokens} output tokens"
    )


async def run_investigation(
    settings: Settings, incident: str, run_id: str, on_event: OnEvent
) -> InvestigationState:
    key = settings.openai_api_key.get_secret_value()
    async with AsyncOpenAI(api_key=key, timeout=LLM_TIMEOUT_S) as client:
        llm = OpenAILLM(client, settings.openai_model)
        orchestrator = Orchestrator(llm, SERVERS, RUNS_DIR, on_event)
        if run_id:
            return await orchestrator.resume(run_id)
        return await orchestrator.start(incident)


def _print_event(who: str, what: str) -> None:
    text = " ".join(what.split())
    preview = text if len(text) <= PREVIEW_CHARS else f"{text[:PREVIEW_CHARS]}..."
    typer.echo(f"[{who}] {preview}")
