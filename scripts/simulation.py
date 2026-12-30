"""ShopLite simulator: healthy behavior of each service, plus helpers to break it.

Randomness is uniform only. It needs plain arithmetic, so a seed gives the same data on
Windows and Linux, while gaussian noise would depend on the platform's math library.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from random import Random
from typing import Literal

from pydantic import BaseModel

Level = Literal["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
Message = Callable[[Random], str]

MINUTES_BEFORE = 180
MINUTES_AFTER = 60
TOTAL_MINUTES = MINUTES_BEFORE + MINUTES_AFTER

# Healthy value and relative jitter of every metric.
BASELINE: dict[str, dict[str, tuple[float, float]]] = {
    "api-gateway": {
        "request_rate_per_min": (600, 0.10),
        "error_rate_percent": (0.2, 0.50),
        "latency_p95_ms": (180, 0.12),
        "cpu_percent": (35, 0.12),
        "memory_percent": (45, 0.03),
    },
    "checkout": {
        "request_rate_per_min": (120, 0.10),
        "error_rate_percent": (0.3, 0.50),
        "latency_p95_ms": (250, 0.12),
        "cpu_percent": (30, 0.12),
        "memory_percent": (50, 0.03),
        "db_connections_active": (18, 0.15),
    },
    "payments": {
        "request_rate_per_min": (90, 0.10),
        "error_rate_percent": (0.4, 0.50),
        "latency_p95_ms": (320, 0.12),
        "cpu_percent": (25, 0.12),
        "memory_percent": (40, 0.03),
    },
    "inventory": {
        "request_rate_per_min": (300, 0.10),
        "error_rate_percent": (0.2, 0.50),
        "latency_p95_ms": (90, 0.12),
        "cpu_percent": (30, 0.12),
        "memory_percent": (48, 0.03),
        "db_connections_active": (12, 0.15),
    },
    "postgres": {
        "query_latency_p95_ms": (12, 0.15),
        "cpu_percent": (35, 0.12),
        "memory_percent": (60, 0.03),
        "disk_used_percent": (62, 0.005),
        "db_connections_active": (45, 0.10),
    },
}
SERVICES = tuple(BASELINE)

ENDPOINTS = {
    "api-gateway": ("GET /products", "GET /cart", "POST /checkout"),
    "checkout": ("POST /checkout", "GET /checkout/summary"),
    "payments": ("POST /payments/authorize", "GET /payments/status"),
    "inventory": ("GET /stock", "POST /stock/reserve"),
}

# Harmless warnings present on every day, so that "a warning exists" is never the answer.
ROUTINE_WARNINGS = {
    "api-gateway": "client closed connection before response path=/products",
    "checkout": "cart expired before checkout, asking customer to retry",
    "payments": "card declined by issuer reason=insufficient_funds",
    "inventory": "stock cache miss, reading from database",
    "postgres": "checkpoint took longer than usual duration_ms=3100",
}


class LogRecord(BaseModel):
    timestamp: datetime
    service: str
    level: Level
    message: str
    trace_id: str


class Simulation:
    """Four hours of ShopLite around one incident. Minute 0 is the onset."""

    def __init__(self, onset: datetime, rng: Random) -> None:
        self.start = onset - timedelta(minutes=MINUTES_BEFORE)
        self.rng = rng
        self.logs: list[LogRecord] = []
        self.metrics: dict[tuple[str, str], list[float]] = {
            (service, metric): [self._jitter(base, spread) for _ in range(TOTAL_MINUTES)]
            for service, metrics in BASELINE.items()
            for metric, (base, spread) in metrics.items()
        }

    def shift(
        self,
        service: str,
        metric: str,
        to: float,
        *,
        at: int = 0,
        until: int = MINUTES_AFTER,
        ramp: int = 1,
        cap: float | None = None,
    ) -> None:
        """Move a metric to a new level, reaching it `ramp` minutes after `at`."""
        if metric.endswith("_percent"):
            cap = 100
        series = self.metrics[service, metric]
        origin = series[at + MINUTES_BEFORE]
        for minute in range(at, until):
            progress = min(1.0, (minute - at + 1) / ramp)
            value = self._jitter(origin + (to - origin) * progress, 0.02)
            series[minute + MINUTES_BEFORE] = value if cap is None else min(value, cap)

    def log(
        self, service: str, level: Level, minute: int, message: str, trace_id: str | None = None
    ) -> None:
        self._append(service, level, self._moment(minute), message, trace_id)

    def repeat(
        self,
        service: str,
        level: Level,
        message: Message,
        *,
        at: int = 0,
        until: int = MINUTES_AFTER,
        per_minute: tuple[int, int] = (1, 3),
    ) -> None:
        self.cascade([(service, level, message)], at=at, until=until, per_minute=per_minute)

    def cascade(
        self,
        chain: list[tuple[str, Level, Message]],
        *,
        at: int = 0,
        until: int = MINUTES_AFTER,
        per_minute: tuple[int, int] = (2, 5),
    ) -> None:
        """One failing request seen by several services, all sharing the same trace id."""
        for minute in range(at, until):
            for _ in range(self.rng.randint(*per_minute)):
                moment, trace_id = self._moment(minute), self._trace_id()
                for service, level, message in chain:
                    self._append(service, level, moment, message(self.rng), trace_id)
                    moment += timedelta(milliseconds=self.rng.randint(2, 20))

    def finish(self) -> None:
        """Add routine traffic. Runs last because its durations follow the final metrics."""
        for service in SERVICES:
            for minute in range(-MINUTES_BEFORE, MINUTES_AFTER):
                if service in ENDPOINTS:
                    self._routine_requests(service, minute)
                if self.rng.random() < 0.05:
                    self.log(service, "WARN", minute, ROUTINE_WARNINGS[service])
        self.logs.sort(key=lambda record: record.timestamp)

    def _routine_requests(self, service: str, minute: int) -> None:
        index = minute + MINUTES_BEFORE
        if self.metrics[service, "request_rate_per_min"][index] < 1:
            return
        latency = self.metrics[service, "latency_p95_ms"][index]
        error_rate = self.metrics[service, "error_rate_percent"][index]
        for _ in range(self.rng.randint(2, 4)):
            if self.rng.uniform(0, 100) < error_rate:
                continue  # Failures are logged by the scenario, with their own message.
            endpoint = self.rng.choice(ENDPOINTS[service])
            duration = int(latency * self.rng.uniform(0.3, 1.0))
            message = f"request completed {endpoint} status=200 duration_ms={duration}"
            self.log(service, "INFO", minute, message)

    def _append(
        self, service: str, level: Level, moment: datetime, message: str, trace_id: str | None
    ) -> None:
        self.logs.append(
            LogRecord(
                timestamp=moment,
                service=service,
                level=level,
                message=message,
                trace_id=trace_id or self._trace_id(),
            )
        )

    def _jitter(self, value: float, spread: float) -> float:
        return round(value * (1 + self.rng.uniform(-spread, spread)), 2)

    def _moment(self, minute: int) -> datetime:
        offset = timedelta(minutes=minute + MINUTES_BEFORE, milliseconds=self.rng.randrange(60_000))
        return self.start + offset

    def _trace_id(self) -> str:
        return f"{self.rng.getrandbits(64):016x}"
