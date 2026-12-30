"""Read-only access to the metrics database, and the anomaly rule. Knows nothing about MCP."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import fmean, pstdev
from typing import Any, Literal

from pydantic import BaseModel

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# A point is abnormal when it is this many standard deviations away from the baseline average.
DEVIATIONS = 4
# Very stable metrics have almost no deviation. Changes below 5 percent never count.
MIN_RELATIVE_CHANGE = 0.05


class Point(BaseModel):
    timestamp: datetime
    value: float


class Bucket(BaseModel):
    start: datetime
    average: float
    minimum: float
    maximum: float


class Baseline(BaseModel):
    average: float
    minimum: float
    maximum: float
    points: int


class Anomaly(BaseModel):
    """Consecutive abnormal minutes in the same direction."""

    start: datetime
    end: datetime
    direction: Literal["above", "below"]
    peak: float
    minutes: int


class MetricStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def names(self) -> dict[str, list[str]]:
        """Metric names by service. Empty when the dataset was not generated."""
        names: dict[str, list[str]] = {}
        if self._path.exists():
            for service, metric in self._query("SELECT DISTINCT service, metric FROM metrics"):
                names.setdefault(service, []).append(metric)
        return names

    def points(self, service: str, metric: str, start: datetime, end: datetime) -> list[Point]:
        rows = self._query(
            "SELECT timestamp, value FROM metrics WHERE service = ? AND metric = ? "
            "AND timestamp >= ? AND timestamp < ? ORDER BY timestamp",
            service,
            metric,
            start.astimezone(UTC).strftime(TIME_FORMAT),
            end.astimezone(UTC).strftime(TIME_FORMAT),
        )
        return [Point(timestamp=timestamp, value=value) for timestamp, value in rows]

    def _query(self, sql: str, *parameters: str) -> list[tuple[Any, ...]]:
        # mode=ro: SQLite itself refuses any write.
        uri = f"{self._path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            return connection.execute(sql, parameters).fetchall()


def group(points: list[Point], start: datetime, step: timedelta) -> list[Bucket]:
    buckets: dict[int, list[float]] = {}
    for point in points:
        buckets.setdefault((point.timestamp - start) // step, []).append(point.value)
    return [
        Bucket(
            start=start + index * step,
            average=round(fmean(values), 2),
            minimum=min(values),
            maximum=max(values),
        )
        for index, values in buckets.items()
    ]


def describe(points: list[Point]) -> Baseline:
    values = [point.value for point in points]
    return Baseline(
        average=round(fmean(values), 2),
        minimum=min(values),
        maximum=max(values),
        points=len(values),
    )


def find_anomalies(points: list[Point], before: list[Point]) -> list[Anomaly]:
    """Compare each point with the values seen before the window."""
    values = [point.value for point in before]
    average = fmean(values)
    tolerance = max(DEVIATIONS * pstdev(values), MIN_RELATIVE_CHANGE * abs(average))
    anomalies: list[Anomaly] = []
    current: Anomaly | None = None
    for point in points:
        if abs(point.value - average) <= tolerance:
            current = None
            continue
        direction: Literal["above", "below"] = "above" if point.value > average else "below"
        if current is None or current.direction != direction:
            current = Anomaly(
                start=point.timestamp,
                end=point.timestamp,
                direction=direction,
                peak=point.value,
                minutes=0,
            )
            anomalies.append(current)
        current.end = point.timestamp
        current.minutes += 1
        extreme = max if direction == "above" else min
        current.peak = extreme(current.peak, point.value)
    return anomalies
