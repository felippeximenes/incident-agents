"""Investigate the cases with the real model, grade the reports and save a table.

    uv run python -m evals.run --label baseline --repeat 2

Calls the paid OpenAI API. Needs the generated data, and Postgres with the knowledge base.
"""

import asyncio
import subprocess
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from openai import AsyncOpenAI

from evals.judge import judge
from evals.report import Evaluation, to_markdown
from evals.schema import Case, load_cases
from evals.scoring import Result, score
from incident_agents.config import PROJECT_ROOT, ConfigError, load_settings
from incident_agents.llm.base import LLM, Usage
from incident_agents.llm.openai import OpenAILLM
from incident_agents.observability.cost import estimate_cost
from incident_agents.observability.trace import read_trace
from incident_agents.orchestrator.runner import TRACE_FILE, InvestigationError
from incident_agents.state import InvestigationState
from incident_agents.wiring import LLM_TIMEOUT_S, RUNS_DIR, run_investigation

RESULTS_DIR = Path(__file__).parent / "results"

Investigate = Callable[[Case], Awaitable[str]]  # Returns the id of the saved investigation.


class EvaluationError(Exception):
    """The evaluation cannot continue, and a partial grade would mislead."""


async def evaluate(
    cases: list[Case],
    investigate: Investigate,
    llm: LLM,
    model: str,
    runs_dir: Path,
    max_cost: float,
) -> tuple[list[Result], float | None]:
    """One case at a time, so that the measured time is not distorted by the other cases."""
    results: list[Result] = []
    judge_usage = Usage()
    spent = 0.0
    for case in cases:
        if spent >= max_cost:
            typer.echo(f"Stopped: the limit of US$ {max_cost:.2f} was reached")
            break
        directory = runs_dir / await investigate(case)
        state = InvestigationState.model_validate_json(
            (directory / "state.json").read_text(encoding="utf-8")
        )
        judgement = None
        if case.root_cause and state.report and state.report.root_cause:
            answer = await judge(llm, case.root_cause, state.report.root_cause)
            judge_usage += answer.usage
            if answer.output is None:
                raise EvaluationError(f"The judge failed on {state.id}: {answer.failure}")
            judgement = answer.output
        result = score(case, state, read_trace(directory / TRACE_FILE), judgement)
        results.append(result)
        if result.cost_usd is None:
            raise EvaluationError(f"The price of {model} is unknown, so the limit cannot work")
        spent = sum(r.cost_usd or 0 for r in results) + (estimate_cost(model, judge_usage) or 0)
        typer.echo(f"{case.id}: {result.grade} ({result.run_id}), US$ {spent:.4f} so far")
    return results, estimate_cost(model, judge_usage)


async def investigate_now(case: Case) -> str:
    """Only the description is sent. The answer key never reaches the agents."""
    try:
        state = await run_investigation(load_settings(), case.description, "", lambda *_: None)
    except InvestigationError as error:
        return error.run_id  # A failed investigation is a result too.
    return state.id


def pick_saved(run_ids: list[str], cases: list[Case], runs_dir: Path) -> dict[str, Case]:
    """Match saved investigations with their cases, by the incident text."""
    by_text = {case.description: case for case in cases}
    picked = {}
    for run_id in run_ids:
        file = runs_dir / Path(run_id).name / "state.json"
        if not file.exists():
            raise EvaluationError(f"There is no investigation {run_id}")
        state = InvestigationState.model_validate_json(file.read_text(encoding="utf-8"))
        if state.incident not in by_text:
            raise EvaluationError(f"{run_id} is not an investigation of a case")
        picked[run_id] = by_text[state.incident]
    return picked


def main(
    label: Annotated[str, typer.Option(help="Name of this evaluation, used in the file name.")],
    case: Annotated[list[str] | None, typer.Option(help="Only cases starting with this.")] = None,
    repeat: Annotated[int, typer.Option(min=1, help="Investigations per case.")] = 1,
    max_cost: Annotated[float, typer.Option(help="US dollars. No new case starts above it.")] = 0.3,
    run_id: Annotated[
        list[str] | None, typer.Option(help="Grade this saved investigation instead of a new one.")
    ] = None,
) -> None:
    """Measure the system against the answer keys. Calls the paid OpenAI API."""
    now = datetime.now(UTC)
    file = RESULTS_DIR / f"{now:%Y-%m-%d}-{label}.md"
    try:
        if file.exists():
            raise EvaluationError(f"{file.name} exists, choose another label")
        cases = [c for c in load_cases() if not case or c.id.startswith(tuple(case))]
        if not cases:
            raise EvaluationError("No case matches")
        settings = load_settings()
        order = cases * repeat
        investigate: Investigate = investigate_now
        if run_id:
            saved = pick_saved(run_id, cases, RUNS_DIR)
            order, waiting = list(saved.values()), iter(saved)

            async def next_saved(_case: Case) -> str:
                return next(waiting)

            investigate = next_saved

        async def run() -> tuple[list[Result], float | None]:
            key = settings.openai_api_key.get_secret_value()
            async with AsyncOpenAI(api_key=key, timeout=LLM_TIMEOUT_S) as client:
                llm = OpenAILLM(client, settings.openai_model)
                return await evaluate(
                    order, investigate, llm, settings.openai_model, RUNS_DIR, max_cost
                )

        results, judge_cost = asyncio.run(run())
    except (ConfigError, EvaluationError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    evaluation = Evaluation(
        label=label,
        date=now,
        commit=current_commit() + (", grading saved investigations" if run_id else ""),
        model=settings.openai_model,
        judge_cost_usd=judge_cost,
        results=sorted(results, key=lambda result: result.case_id),
    )
    RESULTS_DIR.mkdir(exist_ok=True)
    file.write_text(to_markdown(evaluation), encoding="utf-8", newline="\n")
    file.with_suffix(".json").write_text(
        evaluation.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    typer.echo(f"\n{to_markdown(evaluation)}\nSaved in evals/results/{file.name}")


def current_commit() -> str:
    """Says so when the code differs from the commit, because then nobody can reproduce it."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    changes = git("status", "--porcelain", "--", "src", "servers", "scripts", "evals/*.py")
    return git("rev-parse", "--short", "HEAD") + (" with local changes" if changes else "")


if __name__ == "__main__":
    typer.run(main)
