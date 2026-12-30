"""Command line: uv run incident-agents investigate "..." """

import asyncio
import sys
from typing import Annotated

import typer
from mcp import StdioServerParameters
from openai import AsyncOpenAI

from incident_agents.agents.base import AgentResult, ToolStep
from incident_agents.agents.logs import investigate_logs
from incident_agents.config import PROJECT_ROOT, ConfigError, Settings, load_settings
from incident_agents.llm.openai import OpenAILLM
from incident_agents.mcp_client.toolbox import connect

PREVIEW_CHARS = 300
LLM_TIMEOUT_S = 90

LOGS_SERVER = StdioServerParameters(
    command=sys.executable, args=["-m", "servers.logs_server"], cwd=PROJECT_ROOT
)

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


@app.callback()
def main() -> None:
    """Investigate incidents of ShopLite, a fictional store with synthetic data."""


@app.command()
def investigate(
    incident: Annotated[str, typer.Argument(help="What happened, with date and time in UTC.")],
) -> None:
    """Investigate an incident with the Logs Agent. Calls the paid OpenAI API."""
    try:
        settings = load_settings()
    except ConfigError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(2) from error
    result = asyncio.run(_investigate(settings, incident))
    _print_result(result)
    if result.finding is None:
        raise typer.Exit(1)


async def _investigate(settings: Settings, incident: str) -> AgentResult:
    key = settings.openai_api_key.get_secret_value()
    async with (
        AsyncOpenAI(api_key=key, timeout=LLM_TIMEOUT_S) as client,
        connect(LOGS_SERVER) as toolbox,
    ):
        llm = OpenAILLM(client, settings.openai_model)
        return await investigate_logs(llm, toolbox, incident, on_step=_print_step)


def _print_step(step: ToolStep) -> None:
    text = step.outcome.text
    preview = text if len(text) <= PREVIEW_CHARS else f"{text[:PREVIEW_CHARS]}..."
    typer.echo(f"\nAGENT  > {step.call.name} {step.call.arguments}")
    typer.echo(f"SERVER < {'error: ' if step.outcome.is_error else ''}{preview}")


def _print_result(result: AgentResult) -> None:
    if result.finding is None:
        typer.echo(f"\nNO FINDING: {result.failure}")
    else:
        finding = result.finding
        typer.echo(f"\nHYPOTHESIS ({finding.confidence:.0%} confidence)\n{finding.hypothesis}")
        typer.echo("\nEVIDENCE")
        for evidence in finding.evidence:
            when = evidence.timestamp.isoformat() if evidence.timestamp else "no time"
            typer.echo(f"- [{evidence.source}, {when}] {evidence.excerpt}")
        typer.echo("\nOPEN QUESTIONS")
        for question in finding.open_questions:
            typer.echo(f"- {question}")
    usage = result.usage
    typer.echo(
        f"\n{len(result.steps)} tool calls, {usage.input_tokens} input tokens "
        f"({usage.cached_input_tokens} cached), {usage.output_tokens} output tokens"
    )
