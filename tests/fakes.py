"""A fake LLM that replays scripted answers: free, instant and always the same."""

import json

from pydantic import BaseModel

from incident_agents.llm.base import AssistantMessage, Message, ToolCall, ToolSpec, Usage

USAGE = Usage(input_tokens=100, output_tokens=10)


class ScriptedLLM:
    def __init__(self, *replies: AssistantMessage | Exception) -> None:
        self._replies = list(replies)
        self.requests: list[tuple[list[Message], list[ToolSpec]]] = []

    async def complete(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        output_type: type[BaseModel],
    ) -> AssistantMessage:
        self.requests.append((list(messages), tools))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def calls(tool: str, **arguments: str) -> AssistantMessage:
    call = ToolCall(id="call_1", name=tool, arguments=json.dumps(arguments))
    return AssistantMessage(tool_calls=[call], usage=USAGE)


def answers(text: str) -> AssistantMessage:
    return AssistantMessage(text=text, usage=USAGE)
