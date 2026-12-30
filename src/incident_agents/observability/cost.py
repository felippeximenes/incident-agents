"""Estimated cost of model calls, from the tokens that the API reports."""

from dataclasses import dataclass

from incident_agents.llm.base import Usage


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: float
    cached_input: float
    cache_write: float
    output: float


# Standard rates on 2026-12-30: https://developers.openai.com/api/docs/models/gpt-6-luna
# Above 272,000 input tokens in one request the rates are higher. Our requests stay far below.
PRICES = {"gpt-6-luna": Price(input=0.10, cached_input=0.01, cache_write=0.125, output=0.50)}


def estimate_cost(model: str, usage: Usage) -> float | None:
    """US dollars, or None if the price of the model is unknown: better than a wrong number."""
    if not (price := PRICES.get(model)):
        return None
    regular = usage.input_tokens - usage.cached_input_tokens - usage.cache_write_tokens
    return (
        regular * price.input
        + usage.cached_input_tokens * price.cached_input
        + usage.cache_write_tokens * price.cache_write
        + usage.output_tokens * price.output
    ) / 1_000_000
