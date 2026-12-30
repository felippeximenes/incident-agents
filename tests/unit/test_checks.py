"""Invented evidence must be caught, and honest evidence must pass."""

import json

import pytest

from incident_agents.agents.checks import copied_evidence, measured_evidence
from incident_agents.llm.base import ToolCall
from incident_agents.state import Evidence, Finding, ToolOutcome, ToolStep

LOG = 'could not extend file "base/1": No space left'
STEPS = [
    ToolStep(
        call=ToolCall(id="1", name="tool", arguments="{}"),
        outcome=ToolOutcome(text=text, is_error=is_error),
    )
    for text, is_error in [
        (json.dumps({"timestamp": "2026-03-08T03:30:05Z", "message": LOG}), False),
        (json.dumps({"average": 18.03, "peak": 50.0, "text": "1. Stop it.\n2. Fix it."}), False),
        ("secret error 777", True),
    ]
]


def finding(excerpt: str, timestamp: str | None = None) -> Finding:
    evidence = Evidence.model_validate({"source": "x", "excerpt": excerpt, "timestamp": timestamp})
    return Finding(hypothesis="h", confidence=0.5, evidence=[evidence], open_questions=[])


@pytest.mark.parametrize("excerpt", [LOG, "No space left", "1. Stop it.\n2. Fix it."])
def test_copied_excerpts_pass_despite_json_escaping(excerpt: str) -> None:
    assert copied_evidence(finding(excerpt), STEPS) is None


@pytest.mark.parametrize("excerpt", ["the disk exploded", "", "secret error 777"])
def test_excerpts_that_no_tool_returned_are_rejected(excerpt: str) -> None:
    assert copied_evidence(finding(excerpt), STEPS)


@pytest.mark.parametrize("excerpt", ["rose from 18.03 to 50.0", "rose from 18 to 50"])
def test_measured_numbers_pass_even_when_rounded(excerpt: str) -> None:
    assert measured_evidence(finding(excerpt), STEPS) is None


@pytest.mark.parametrize("excerpt", ["rose from 18 to 99", "it rose a lot"])
def test_numbers_that_no_tool_returned_are_rejected(excerpt: str) -> None:
    assert measured_evidence(finding(excerpt), STEPS)


def test_timestamps_are_checked_in_any_time_zone() -> None:
    assert copied_evidence(finding(LOG, "2026-03-08T00:30:05-03:00"), STEPS) is None
    assert "timestamps" in (copied_evidence(finding(LOG, "2026-03-08T09:00:00Z"), STEPS) or "")
