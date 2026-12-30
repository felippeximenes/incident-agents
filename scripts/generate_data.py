"""Generate the synthetic ShopLite dataset: uv run python -m scripts.generate_data

Writes data/logs/<service>.jsonl and data/metrics.db. All incidents share one timeline, one
per day, and nothing in the data names the scenario: agents must narrow it down by time.
"""

import argparse
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from random import Random

from scripts.scenarios import SCENARIOS
from scripts.simulation import SERVICES, LogRecord, Simulation

DEFAULT_SEED = 42
DEFAULT_OUTPUT = Path(__file__).parent.parent / "data"

MetricRow = tuple[str, str, str, float]


def simulate(seed: int) -> list[Simulation]:
    simulations = []
    for scenario in SCENARIOS:
        # One generator per scenario: changing an incident leaves the other nine untouched.
        simulation = Simulation(scenario.onset, Random(f"{seed}:{scenario.id}"))
        scenario.apply(simulation)
        simulation.finish()
        simulations.append(simulation)
    return simulations


def write_logs(records: list[LogRecord], directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for service in SERVICES:
        lines = [record.model_dump_json() for record in records if record.service == service]
        path = directory / f"{service}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def metric_rows(simulation: Simulation) -> list[MetricRow]:
    return [
        (
            service,
            metric,
            (simulation.start + timedelta(minutes=index)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            value,
        )
        for (service, metric), series in simulation.metrics.items()
        for index, value in enumerate(series)
    ]


def write_metrics(rows: list[MetricRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TABLE IF EXISTS metrics")
        connection.execute(
            "CREATE TABLE metrics ("
            "service TEXT, metric TEXT, timestamp TEXT, value REAL, "
            "PRIMARY KEY (service, metric, timestamp)) WITHOUT ROWID"
        )
        connection.executemany("INSERT INTO metrics VALUES (?, ?, ?, ?)", rows)


def generate(output: Path, seed: int = DEFAULT_SEED) -> tuple[int, int]:
    """Write the dataset and return how many log lines and metric points it has."""
    simulations = simulate(seed)
    records = [record for simulation in simulations for record in simulation.logs]
    rows = [row for simulation in simulations for row in metric_rows(simulation)]
    write_logs(records, output / "logs")
    write_metrics(rows, output / "metrics.db")
    return len(records), len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic ShopLite dataset.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    logs, metrics = generate(args.output, args.seed)
    print(f"Wrote {logs} log lines and {metrics} metric points to {args.output}")


if __name__ == "__main__":
    main()
