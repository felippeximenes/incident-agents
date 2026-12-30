import asyncio
from pathlib import Path

import pytest

from incident_agents.llm.base import Usage
from incident_agents.observability.cost import estimate_cost
from incident_agents.observability.trace import read_trace, recording, span


@pytest.mark.anyio
async def test_parallel_steps_find_their_own_parent(tmp_path: Path) -> None:
    async def agent(name: str) -> None:
        with span("agent", name):
            await asyncio.sleep(0.01)
            with span("tool", f"{name} tool"):
                await asyncio.sleep(0.01)

    file = tmp_path / "trace.jsonl"
    with recording(file), span("investigation", "run"):
        async with asyncio.TaskGroup() as group:
            group.create_task(agent("a"))
            group.create_task(agent("b"))
    spans = {item.name: item for item in read_trace(file)}
    assert spans["run"].parent_id is None
    for name in ("a", "b"):
        assert spans[name].parent_id == spans["run"].id
        assert spans[f"{name} tool"].parent_id == spans[name].id
        assert spans["run"].duration_s >= spans[name].duration_s > 0


def test_unexpected_errors_are_recorded_without_their_text(tmp_path: Path) -> None:
    file = tmp_path / "trace.jsonl"
    with pytest.raises(ValueError), recording(file), span("tool", "broken"):
        raise ValueError("the key is secret")
    assert read_trace(file)[0].error == "ValueError"
    assert "secret" not in file.read_text(encoding="utf-8")


def test_half_a_line_after_a_crash_is_ignored(tmp_path: Path) -> None:
    file = tmp_path / "trace.jsonl"
    with recording(file), span("tool", "ok"):
        pass
    with file.open("a", encoding="utf-8") as stream:
        stream.write('{"id": "abc", "par')
    assert [item.name for item in read_trace(file)] == ["ok"]


def test_nothing_is_written_outside_a_recording() -> None:
    with span("tool", "free") as step:
        pass
    assert step.error is None


def test_cost_separates_the_kinds_of_tokens() -> None:
    million = 1_000_000
    usage = Usage(
        input_tokens=3 * million,
        cached_input_tokens=million,
        cache_write_tokens=million,
        output_tokens=million,
    )
    assert estimate_cost("gpt-6-luna", usage) == pytest.approx(0.10 + 0.01 + 0.125 + 0.50)
    assert estimate_cost("some-new-model", usage) is None
