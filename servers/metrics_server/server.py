"""The metrics MCP server: numbers per minute, and what is unusual about them."""

from datetime import timedelta
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import AwareDatetime, BaseModel, Field

from servers.common import NO_DATA, READ_ONLY, End, Start, check_known, check_window
from servers.metrics_server.store import (
    Anomaly,
    Baseline,
    Bucket,
    MetricStore,
    Point,
    describe,
    find_anomalies,
    group,
)

MAX_BUCKETS = 120
MAX_ANOMALIES = 20
MIN_BASELINE_POINTS = 10

Service = Annotated[str, Field(description="Service name, e.g. checkout.")]
Metric = Annotated[str, Field(description="Metric name, as returned by list_metrics.")]


class Series(BaseModel):
    buckets: list[Bucket]


class AnomalyReport(BaseModel):
    baseline: Baseline = Field(description="Normal values, from just before the window.")
    total_anomalies: int
    truncated: bool = Field(description="True when only the longest anomalies are listed.")
    anomalies: list[Anomaly]


def create_server(database: Path) -> MCPServer:
    store = MetricStore(database)
    server = MCPServer(
        "metrics-server",
        instructions="Read-only per-minute metrics of ShopLite. Use detect_anomalies to find "
        "what changed, then get_metric to see how. All times are UTC.",
    )

    def metrics_of(service: str) -> list[str]:
        names = store.names()
        if not names:
            raise ToolError(NO_DATA)
        check_known("service", service, sorted(names))
        return names[service]

    def read(service: str, metric: str, start: AwareDatetime, end: AwareDatetime) -> list[Point]:
        check_known("metric", metric, metrics_of(service))
        check_window(start, end)
        if points := store.points(service, metric, start, end):
            return points
        raise ToolError("There is no data in this window. Check the date.")

    @server.tool(annotations=READ_ONLY)
    def list_metrics(service: Service) -> list[str]:
        """List the metrics of a service. The unit is part of each name."""
        return metrics_of(service)

    @server.tool(annotations=READ_ONLY)
    def get_metric(
        service: Service,
        metric: Metric,
        start: Start,
        end: End,
        step_minutes: Annotated[
            int, Field(ge=1, le=60, description="Minutes summarized in each bucket.")
        ] = 5,
    ) -> Series:
        """Return a metric over time, with average, minimum and maximum of each bucket."""
        step = timedelta(minutes=step_minutes)
        check_window(start, end)
        if (end - start) / step > MAX_BUCKETS:
            raise ToolError(
                f"More than {MAX_BUCKETS} buckets. Use a larger step_minutes or a shorter window"
            )
        return Series(buckets=group(read(service, metric, start, end), start, step))

    @server.tool(annotations=READ_ONLY)
    def detect_anomalies(service: Service, metric: Metric, start: Start, end: End) -> AnomalyReport:
        """Find when a metric left its normal range, compared with the period just before.

        The period before the window has the same length and must be healthy, so start the
        window some time before the incident began.
        """
        points = read(service, metric, start, end)
        before = store.points(service, metric, start - (end - start), start)
        if len(before) < MIN_BASELINE_POINTS:
            raise ToolError("Not enough data before the window to compare. Use a later start")
        anomalies = find_anomalies(points, before)
        longest = sorted(anomalies, key=lambda anomaly: -anomaly.minutes)[:MAX_ANOMALIES]
        return AnomalyReport(
            baseline=describe(before),
            total_anomalies=len(anomalies),
            truncated=len(anomalies) > MAX_ANOMALIES,
            anomalies=sorted(longest, key=lambda anomaly: anomaly.start),
        )

    return server
