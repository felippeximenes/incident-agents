"""The ten ShopLite incidents. Each function plants one known cause and its symptoms.

The matching answer key lives in evals/cases/<id>.json.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from random import Random

from scripts.simulation import MINUTES_AFTER, MINUTES_BEFORE, Message, Simulation


def text(message: str) -> Message:
    return lambda _rng: message


def gateway_error(upstream: str, path: str, status: int) -> Message:
    return text(f"upstream error service={upstream} path={path} status={status}")


def db_pool_exhausted(sim: Simulation) -> None:
    """A cart job leaks connections until checkout has none left. Postgres itself is fine."""
    sim.shift("checkout", "db_connections_active", 50, at=-25, ramp=25, cap=50)
    sim.shift("postgres", "db_connections_active", 77, at=-25, ramp=25)
    sim.shift("checkout", "latency_p95_ms", 5100)
    sim.shift("checkout", "error_rate_percent", 38, ramp=5)
    sim.shift("api-gateway", "error_rate_percent", 8, ramp=5)
    sim.repeat(
        "checkout",
        "WARN",
        lambda rng: (
            "connection not returned to pool job=abandoned-cart-sweep "
            f"held_s={rng.randint(60, 900)}"
        ),
        at=-25,
        per_minute=(0, 1),
    )

    def exhausted(rng: Random) -> str:
        return (
            "could not acquire database connection: pool exhausted "
            f"active=50 idle=0 max=50 waiting={rng.randint(8, 60)} timeout_ms=5000"
        )

    sim.cascade(
        [
            ("checkout", "ERROR", exhausted),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 500)),
        ]
    )


def inventory_memory_leak(sim: Simulation) -> None:
    """An unbounded cache fills memory, the container is killed, and the cycle restarts."""
    second_kill = 40
    sim.shift("inventory", "memory_percent", 99, at=-150, until=0, ramp=150)
    sim.shift("inventory", "memory_percent", 99, at=2, until=second_kill, ramp=38)
    for minute in range(-150, 0, 15):
        entries = 200_000 + (minute + 150) * 12_000
        sim.log("inventory", "INFO", minute, f"stock cache size entries={entries} evicted=0")
    sim.repeat(
        "inventory",
        "WARN",
        lambda rng: f"garbage collection pause duration_ms={rng.randint(400, 1800)}",
        at=-30,
        until=0,
        per_minute=(0, 2),
    )
    for kill in (0, second_kill):
        sim.shift("inventory", "request_rate_per_min", 0, at=kill, until=kill + 2)
        sim.shift("inventory", "error_rate_percent", 100, at=kill, until=kill + 2)
        sim.log("inventory", "FATAL", kill, "container killed reason=OOMKilled exit_code=137")
        sim.log("inventory", "INFO", kill + 1, "service starting version=3.8.1 restart=true")
        sim.shift("inventory", "memory_percent", 38, at=kill, until=kill + 2)
        sim.cascade(
            [("api-gateway", "ERROR", gateway_error("inventory", "/stock", 503))],
            at=kill,
            until=kill + 2,
            per_minute=(8, 14),
        )
        sim.shift("api-gateway", "error_rate_percent", 30, at=kill, until=kill + 2)


def payments_missing_config(sim: Simulation) -> None:
    """A deploy ships without a required environment variable."""
    sim.log("payments", "INFO", -1, "deploy started version=2.14.0 previous=2.13.4")
    sim.shift("payments", "error_rate_percent", 100)
    sim.shift("payments", "request_rate_per_min", 0)
    sim.shift("payments", "cpu_percent", 4)
    sim.shift("checkout", "error_rate_percent", 72)
    sim.shift("api-gateway", "error_rate_percent", 15)
    sim.repeat(
        "payments",
        "FATAL",
        text(
            "startup failed version=2.14.0: "
            "missing required environment variable PAYMENT_GATEWAY_URL"
        ),
        per_minute=(1, 2),
    )
    sim.cascade(
        [
            ("checkout", "ERROR", text("payment authorization failed: payments unavailable")),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 502)),
        ]
    )


def tls_certificate_expired(sim: Simulation) -> None:
    """The external payment gateway lets its own certificate expire at midnight."""
    sim.shift("payments", "error_rate_percent", 97)
    sim.shift("checkout", "error_rate_percent", 70)
    sim.shift("api-gateway", "error_rate_percent", 14)
    sim.cascade(
        [
            (
                "payments",
                "ERROR",
                text(
                    "TLS handshake failed host=api.paygate.example: "
                    "certificate has expired notAfter=2026-03-05T00:00:00Z"
                ),
            ),
            ("checkout", "ERROR", text("payment authorization failed: payments status=502")),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 502)),
        ]
    )


def shipping_api_timeout(sim: Simulation) -> None:
    """A slow third party blocks checkout workers, and the slowness climbs to the gateway."""
    sim.shift("checkout", "latency_p95_ms", 10400, ramp=5)
    sim.shift("checkout", "error_rate_percent", 14, ramp=10)
    sim.shift("api-gateway", "latency_p95_ms", 6200, ramp=10)
    sim.shift("api-gateway", "error_rate_percent", 4, ramp=10)
    sim.repeat(
        "checkout",
        "WARN",
        lambda rng: (
            "shipping quote timed out host=api.fastfreight.example "
            f"timeout_ms=10000 attempt={rng.randint(1, 3)}"
        ),
        per_minute=(3, 6),
    )
    sim.repeat("checkout", "WARN", text("worker pool saturated busy=64 max=64"), at=8)
    sim.cascade(
        [
            ("checkout", "ERROR", text("request aborted: no worker available within 10000 ms")),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 504)),
        ],
        at=8,
        per_minute=(1, 3),
    )


def campaign_traffic(sim: Simulation) -> None:
    """Five times the traffic from a sale. Slower, but nothing is broken."""
    for service, rate in (
        ("api-gateway", 3100),
        ("checkout", 610),
        ("payments", 455),
        ("inventory", 1540),
    ):
        sim.shift(service, "request_rate_per_min", rate, ramp=8)
        sim.shift(service, "cpu_percent", 88, ramp=8)
    sim.shift("api-gateway", "latency_p95_ms", 520, ramp=8)
    sim.shift("checkout", "latency_p95_ms", 780, ramp=8)
    sim.shift("postgres", "cpu_percent", 71, ramp=8)
    sim.repeat(
        "api-gateway",
        "INFO",
        lambda rng: (
            f"traffic summary utm_campaign=autumn-sale share_percent={rng.randint(68, 76)} "
            "conversion=normal"
        ),
        per_minute=(0, 1),
    )
    sim.repeat(
        "api-gateway",
        "WARN",
        text("autoscaler at maximum replicas=6 target_cpu_percent=60"),
        at=8,
        per_minute=(0, 1),
    )


def postgres_disk_full(sim: Simulation) -> None:
    """An abandoned replication slot retains WAL files until the disk is full."""
    sim.shift("postgres", "disk_used_percent", 100, at=-120, ramp=120)
    for minute in range(-120, MINUTES_AFTER, 20):
        retained = 40 + (min(minute, 0) + 120)
        sim.log(
            "postgres",
            "WARN",
            minute,
            f"replication slot analytics_sync is inactive retained_wal_gb={retained}",
        )
    sim.repeat(
        "postgres",
        "ERROR",
        text('could not extend file "base/16384/24601": No space left on device'),
        per_minute=(2, 4),
    )
    for service, path, rate in (("checkout", "/checkout", 64), ("inventory", "/stock", 41)):
        sim.shift(service, "error_rate_percent", rate)
        sim.cascade(
            [
                (service, "ERROR", text("database write failed: server reported an I/O error")),
                ("api-gateway", "ERROR", gateway_error(service, path, 500)),
            ]
        )
    sim.shift("api-gateway", "error_rate_percent", 22)


def fraud_api_rate_limit(sim: Simulation) -> None:
    """Payments retries without backoff and burns the quota of the external fraud API."""
    sim.shift("payments", "error_rate_percent", 31, ramp=3)
    sim.shift("checkout", "error_rate_percent", 23, ramp=3)
    sim.shift("api-gateway", "error_rate_percent", 5, ramp=3)
    sim.repeat(
        "payments",
        "WARN",
        lambda rng: f"retrying fraud check immediately attempt={rng.randint(2, 5)} backoff_ms=0",
        at=-6,
        per_minute=(3, 6),
    )
    sim.cascade(
        [
            (
                "payments",
                "ERROR",
                text(
                    "fraud check failed host=api.fraudshield.example: "
                    "HTTP 429 Too Many Requests limit_per_min=100"
                ),
            ),
            ("checkout", "ERROR", text("payment authorization failed: payments status=503")),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 503)),
        ]
    )


def dropped_index_with_noise(sim: Simulation) -> None:
    """A migration drops an index. Louder, older and unrelated errors try to steal attention."""
    everything = {"at": -MINUTES_BEFORE, "until": MINUTES_AFTER}
    sim.repeat(
        "checkout",
        "ERROR",
        text("receipt email not sent: smtp relay refused recipient (known issue SHOP-1182)"),
        per_minute=(2, 4),
        **everything,
    )
    sim.repeat(
        "payments",
        "ERROR",
        text("legacy settlement export failed: file not found (job disabled in 2025)"),
        per_minute=(1, 2),
        **everything,
    )
    sim.log(
        "postgres", "INFO", -2, "migration 0147_cleanup applied: DROP INDEX idx_stock_items_sku"
    )
    sim.shift("postgres", "query_latency_p95_ms", 2300, ramp=3)
    sim.shift("postgres", "cpu_percent", 93, ramp=5)
    sim.shift("inventory", "latency_p95_ms", 2600, ramp=3)
    sim.shift("api-gateway", "latency_p95_ms", 1400, ramp=3)
    sim.repeat(
        "postgres",
        "WARN",
        lambda rng: (
            f"slow query duration_ms={rng.randint(1500, 2900)} plan=seq_scan "
            "table=stock_items filter=sku"
        ),
        per_minute=(1, 3),
    )


def unexplained_checkout_errors(sim: Simulation) -> None:
    """Symptoms only. Nothing in the data explains them, so the right answer is to say so."""
    sim.shift("checkout", "error_rate_percent", 9, until=25)
    sim.shift("checkout", "latency_p95_ms", 900, until=25)
    sim.cascade(
        [
            ("checkout", "ERROR", text("request failed: internal error")),
            ("api-gateway", "ERROR", gateway_error("checkout", "/checkout", 500)),
        ],
        until=25,
        per_minute=(0, 2),
    )


@dataclass(frozen=True)
class Scenario:
    id: str
    onset: datetime
    apply: Callable[[Simulation], None]


def at(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 3, day, hour, minute, tzinfo=UTC)


SCENARIOS = (
    Scenario("01_db_pool_exhausted", at(2, 14, 5), db_pool_exhausted),
    Scenario("02_inventory_memory_leak", at(3, 9, 40), inventory_memory_leak),
    Scenario("03_payments_missing_config", at(4, 16, 20), payments_missing_config),
    Scenario("04_tls_certificate_expired", at(5, 0, 0), tls_certificate_expired),
    Scenario("05_shipping_api_timeout", at(6, 11, 15), shipping_api_timeout),
    Scenario("06_campaign_traffic", at(7, 20, 0), campaign_traffic),
    Scenario("07_postgres_disk_full", at(8, 3, 30), postgres_disk_full),
    Scenario("08_fraud_api_rate_limit", at(9, 13, 10), fraud_api_rate_limit),
    Scenario("09_dropped_index_with_noise", at(10, 10, 30), dropped_index_with_noise),
    Scenario("10_unexplained_checkout_errors", at(11, 15, 45), unexplained_checkout_errors),
)
