"""The OpenAI adapter against a fake HTTP server: no network, no key, no cost."""

import json
from typing import Any

import httpx2
import pytest
from openai import AsyncOpenAI

from incident_agents.llm.base import (
    AssistantMessage,
    LLMError,
    Message,
    ToolResult,
    ToolSpec,
    Usage,
    UserMessage,
)
from incident_agents.llm.openai import OpenAILLM
from incident_agents.state import Finding

pytestmark = pytest.mark.anyio

REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "abc"}
CALL = {
    "type": "function_call",
    "id": "fc_1",
    "call_id": "call_1",
    "name": "list_services",
    "arguments": "{}",
    "status": "completed",
}
TOOL = ToolSpec(name="list_services", description="List", parameters={"type": "object"})


def message(part: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": "completed",
        "content": [part],
    }


def body(*output: dict[str, Any], status: str = "completed") -> dict[str, Any]:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": "fake",
        "status": status,
        "incomplete_details": {"reason": "max_output_tokens"} if status == "incomplete" else None,
        "output": list(output),
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 50,
            "input_tokens_details": {"cached_tokens": 20, "cache_write_tokens": 30},
            "output_tokens": 5,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 55,
        },
    }


async def complete(
    response: dict[str, Any], messages: list[Message], status_code: int = 200
) -> tuple[AssistantMessage, dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(status_code, json=response)

    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    async with AsyncOpenAI(api_key="fake", http_client=http_client, max_retries=0) as client:
        llm = OpenAILLM(client, "fake-model")
        reply = await llm.complete(
            system="Be brief", messages=messages, tools=[TOOL], output_type=Finding
        )
    return reply, sent[0]


async def test_tool_call_round_trip_keeps_reasoning_items() -> None:
    question = UserMessage(text="hi")
    reply, request = await complete(body(REASONING, CALL), [question])
    assert [(call.id, call.name) for call in reply.tool_calls] == [("call_1", "list_services")]
    expected = Usage(
        input_tokens=50, cached_input_tokens=20, cache_write_tokens=30, output_tokens=5
    )
    assert (reply.usage, reply.model) == (expected, "fake-model")
    assert request["store"] is False
    assert request["tools"][0]["name"] == "list_services"
    assert request["text"]["format"]["schema"]["additionalProperties"] is False

    result = ToolResult(call_id="call_1", text="[]")
    _, request = await complete(body(CALL), [question, reply, result])
    kinds = [item.get("type", item.get("role")) for item in request["input"]]
    assert kinds == ["user", "reasoning", "function_call", "function_call_output"]
    assert request["input"][1]["encrypted_content"] == "abc"


async def test_refusal_and_cut_off_answers_are_errors() -> None:
    refusal = message({"type": "refusal", "refusal": "no"})
    with pytest.raises(LLMError, match="refused"):
        await complete(body(refusal), [UserMessage(text="hi")])
    with pytest.raises(LLMError, match="max_output_tokens"):
        await complete(body(status="incomplete"), [UserMessage(text="hi")])


async def test_api_error_does_not_repeat_the_key() -> None:
    error = {"error": {"message": "Incorrect key: sk-secret", "code": "invalid_api_key"}}
    with pytest.raises(LLMError) as raised:
        await complete(error, [UserMessage(text="hi")], status_code=401)
    assert "invalid_api_key" in str(raised.value)
    assert "sk-secret" not in str(raised.value)
