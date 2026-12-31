"""Command line: uv run incident-agents investigate "..." """

import asyncio
import sys
from io import TextIOWrapper
from pathlib import Path
from typing import Annotated

import typer

from incident_agents.config import ConfigError, load_settings
from incident_agents.observability.trace import read_trace
from incident_agents.observability.view import render
from incident_agents.orchestrator.report import to_markdown
from incident_agents.orchestrator.runner import TRACE_FILE, InvestigationError
from incident_agents.wiring import RUNS_DIR, run_investigation

PREVIEW_CHARS = 160  # The trace has the full text.
COLORS = {"orchestrator": "magenta", "logs": "cyan", "metrics": "yellow", "knowledge": "green"}

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


@app.callback()
def main() -> None:
    """Investigate incidents of ShopLite, a fictional store with synthetic data."""
    if isinstance(sys.stdout, TextIOWrapper):
        # When redirected to a file, Windows uses an encoding that lacks some characters.
        sys.stdout.reconfigure(errors="replace")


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


@app.command()
def trace(
    run_id: Annotated[str, typer.Argument(help="Folder name of the investigation in runs/.")],
    full: Annotated[bool, typer.Option("--full", help="Do not shorten any text.")] = False,
) -> None:
    """Show every step of an investigation: who did what, why, for how long and at what cost."""
    file = RUNS_DIR / Path(run_id).name / TRACE_FILE
    spans = read_trace(file) if file.exists() else []
    if not spans:
        typer.echo(f"Error: there is no trace for {run_id}", err=True)
        raise typer.Exit(1)
    typer.echo(render(spans, full), nl=False)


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
    typer.echo(f"See every step: uv run incident-agents trace {state.id}")


def _print_event(who: str, what: str) -> None:
    text = " ".join(what.split())
    preview = text if len(text) <= PREVIEW_CHARS else f"{text[:PREVIEW_CHARS]}..."
    # Agents work at the same time, so their lines mix. Colors tell them apart.
    typer.echo(f"{typer.style(f'[{who}]', fg=COLORS.get(who), bold=True)} {preview}")
