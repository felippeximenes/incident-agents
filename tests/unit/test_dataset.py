"""The dataset must be reproducible, and every incident must leave its planted evidence."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from evals.schema import Case, KnowledgeEvidence, LogEvidence, MetricEvidence, load_cases
from scripts.generate_data import DEFAULT_SEED, generate, simulate
from scripts.scenarios import SCENARIOS
from scripts.simulation import MINUTES_BEFORE, Simulation

KNOWLEDGE_DIR = Path(__file__).parents[2] / "knowledge"
CASES = load_cases()
CASE_IDS = [case.id for case in CASES]
SIMULATIONS = dict(zip(CASE_IDS, simulate(DEFAULT_SEED), strict=True))
SYMPTOM_ONLY = "10_unexplained_checkout_errors"

# Changes whenever the default dataset changes. CI runs on Linux, so this also proves that it
# is identical on Windows. After an intended change, copy the new value from the failure.
FINGERPRINT = "7644b4f1770dc4642ba19898ebe038de00a04d5881074cad4af7b9c32428e256"


def fingerprint(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted((directory / "logs").glob("*.jsonl")):
        digest.update(path.name.encode() + path.read_bytes())
    # Rows, not the file: the SQLite version is written in the file header.
    with closing(sqlite3.connect(directory / "metrics.db")) as connection:
        query = "SELECT * FROM metrics ORDER BY service, metric, timestamp"
        for row in connection.execute(query):
            digest.update(json.dumps(row).encode())
    return digest.hexdigest()


def log_times(simulation: Simulation, evidence: LogEvidence) -> list[datetime]:
    return [
        record.timestamp
        for record in simulation.logs
        if record.service == evidence.service and evidence.contains in record.message
    ]


def metric_points(
    simulation: Simulation, service: str, metric: str
) -> list[tuple[datetime, float]]:
    series = simulation.metrics[service, metric]
    return [(simulation.start + timedelta(minutes=i), value) for i, value in enumerate(series)]


def front_matter(path: Path) -> dict[str, str]:
    header = path.read_text(encoding="utf-8").split("---\n")[1]
    return dict(line.split(": ", 1) for line in header.splitlines())


def test_same_seed_gives_the_same_known_dataset(tmp_path: Path) -> None:
    generate(tmp_path / "first")
    generate(tmp_path / "second")
    assert fingerprint(tmp_path / "first") == fingerprint(tmp_path / "second")
    assert fingerprint(tmp_path / "first") == FINGERPRINT


def test_another_seed_gives_another_dataset(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED + 1)
    assert fingerprint(tmp_path) != FINGERPRINT


def test_regenerating_replaces_the_previous_dataset(tmp_path: Path) -> None:
    generate(tmp_path, seed=DEFAULT_SEED + 1)
    generate(tmp_path)
    assert fingerprint(tmp_path) == FINGERPRINT


def test_every_scenario_has_an_answer_key() -> None:
    assert len(CASES) == 10
    assert CASE_IDS == [scenario.id for scenario in SCENARIOS]
    for case, scenario in zip(CASES, SCENARIOS, strict=True):
        assert case.window.contains(scenario.onset)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_planted_logs_appear_only_in_their_incident(case: Case) -> None:
    for evidence in case.expected_evidence:
        if not isinstance(evidence, LogEvidence):
            continue
        for case_id, simulation in SIMULATIONS.items():
            times = log_times(simulation, evidence)
            if case_id == case.id:
                assert any(case.window.contains(time) for time in times), evidence
            else:
                assert not times, f"{evidence} also appears in {case_id}"


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_planted_metrics_are_abnormal_only_during_the_incident(case: Case) -> None:
    for evidence in case.expected_evidence:
        if not isinstance(evidence, MetricEvidence):
            continue
        points = metric_points(SIMULATIONS[case.id], evidence.service, evidence.metric)
        inside = [value for time, value in points if case.window.contains(time)]
        before = [value for time, value in points if time < case.window.start]
        assert max(inside) >= evidence.reaches, evidence
        assert max(before) < evidence.reaches, evidence


def test_noise_starts_long_before_its_incident() -> None:
    case = CASES[8]
    noise = LogEvidence(source="logs", service="checkout", contains="receipt email not sent")
    times = log_times(SIMULATIONS[case.id], noise)
    before = [time for time in times if time < case.window.start]
    signal = LogEvidence(source="logs", service="postgres", contains="plan=seq_scan")
    assert len(before) > len(log_times(SIMULATIONS[case.id], signal))


def test_unexplained_incident_shows_symptoms_but_no_cause() -> None:
    case = next(case for case in CASES if case.id == SYMPTOM_ONLY)
    simulation = SIMULATIONS[SYMPTOM_ONLY]
    assert case.root_cause is None
    messages = {r.message for r in simulation.logs if r.level in ("ERROR", "FATAL")}
    assert messages == {
        "request failed: internal error",
        "upstream error service=checkout path=/checkout status=500",
    }
    symptoms = {("checkout", "error_rate_percent"), ("checkout", "latency_p95_ms")}
    for key, series in simulation.metrics.items():
        if key not in symptoms:
            assert max(series[MINUTES_BEFORE:]) < 2 * max(series[:MINUTES_BEFORE]), key


def test_only_the_unexplained_incident_has_no_root_cause() -> None:
    assert [case.id for case in CASES if case.root_cause is None] == [SYMPTOM_ONLY]


def test_knowledge_base_has_source_dates_and_covers_the_cases() -> None:
    documents = {path.stem: front_matter(path) for path in KNOWLEDGE_DIR.rglob("*.md")}
    types = [document["type"] for document in documents.values()]
    assert (types.count("runbook"), types.count("postmortem")) == (10, 5)
    for document in documents.values():
        assert document["title"] and document["services"]
        # Knowledge written after the incidents would leak the answers.
        assert date.fromisoformat(document["date"]) < SCENARIOS[0].onset.date()
    for case in CASES:
        for evidence in case.expected_evidence:
            if isinstance(evidence, KnowledgeEvidence):
                assert evidence.doc_id in documents


def test_one_runbook_is_outdated_on_purpose() -> None:
    old = front_matter(KNOWLEDGE_DIR / "runbooks" / "runbook-checkout-database-errors.md")
    current = front_matter(KNOWLEDGE_DIR / "runbooks" / "runbook-db-connection-pool.md")
    assert date.fromisoformat(old["date"]).year == 2023
    assert old["date"] < current["date"]
