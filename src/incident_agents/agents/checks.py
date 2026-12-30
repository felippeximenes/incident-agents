"""Catch invented evidence by comparing a finding with what the tools really returned."""

import re
from collections.abc import Callable
from datetime import UTC

from incident_agents.state import Evidence, Finding, ToolStep

NUMBER = re.compile(r"\d+(?:\.\d+)?")


def copied_evidence(finding: Finding, steps: list[ToolStep]) -> str | None:
    """Every excerpt must be an exact copy of a text the tools returned."""
    seen = [_plain(text) for text in _results(steps)]

    def is_real(evidence: Evidence) -> bool:
        excerpt = _plain(evidence.excerpt)
        return bool(excerpt) and any(excerpt in text for text in seen)

    return _problem(finding, steps, is_real, "are not in any tool result, copy them exactly")


def measured_evidence(finding: Finding, steps: list[ToolStep]) -> str | None:
    """Metrics are described in words, but every number must come from the tools."""
    seen = {float(number) for text in _results(steps) for number in NUMBER.findall(text)}

    def is_real(evidence: Evidence) -> bool:
        numbers: list[str] = NUMBER.findall(evidence.excerpt)
        return bool(numbers) and all(_is_known(number, seen) for number in numbers)

    return _problem(finding, steps, is_real, "need numbers, and only numbers that a tool returned")


def _problem(
    finding: Finding,
    steps: list[ToolStep],
    is_real: Callable[[Evidence], bool],
    explanation: str,
) -> str | None:
    problems = []
    if invented := [item.excerpt for item in finding.evidence if not is_real(item)]:
        problems.append(f"These excerpts {explanation}: {' | '.join(invented)}")
    results = _results(steps)
    if wrong := [
        item.timestamp.isoformat()
        for item in finding.evidence
        if item.timestamp
        and not any(f"{item.timestamp.astimezone(UTC):%Y-%m-%dT%H:%M}" in r for r in results)
    ]:
        problems.append(f"These timestamps are not in any tool result: {', '.join(wrong)}")
    return "\n".join(problems) or None


def _results(steps: list[ToolStep]) -> list[str]:
    return [step.outcome.text for step in steps if not step.outcome.is_error]


def _plain(text: str) -> str:
    """Ignore JSON escaping and spacing, which say nothing about the content."""
    return " ".join(text.replace("\\n", " ").replace("\\", "").split())


def _is_known(number: str, seen: set[float]) -> bool:
    """Accept a rounded number: 18 when the tool returned 18.03."""
    decimals = len(number.partition(".")[2])
    return any(round(value, decimals) == float(number) for value in seen)
