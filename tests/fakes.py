"""A fake LLM that replays scripted answers: free, instant and always the same."""

import json

from pydantic import BaseModel

from incident_agents.llm.base import AssistantMessage, Message, ToolCall, ToolSpec, Usage

USAGE = Usage(input_tokens=100, output_tokens=10)
MODEL = "gpt-6-luna"  # So that the traces have a cost.

Reply = AssistantMessage | Exception


class ScriptedLLM:
    """Replays its answers in order."""

    def __init__(self, *replies: Reply) -> None:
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


class TeamLLM:
    """One script per role, because agents that run in parallel ask in any order."""

    def __init__(self, scripts: dict[str, list[Reply]]) -> None:
        self.roles = {role: ScriptedLLM(*replies) for role, replies in scripts.items()}

    async def complete(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        output_type: type[BaseModel],
    ) -> AssistantMessage:
        role = output_type.__name__
        if role == "Finding":
            role = next(n for n in ("logs", "metrics", "knowledge") if f"the {n} spec" in system)
        return await self.roles[role].complete(
            system=system, messages=messages, tools=tools, output_type=output_type
        )


def calls(tool: str, **arguments: str) -> AssistantMessage:
    call = ToolCall(id="call_1", name=tool, arguments=json.dumps(arguments))
    return AssistantMessage(tool_calls=[call], usage=USAGE, model=MODEL)


def answers(content: str | dict[str, object]) -> AssistantMessage:
    text = content if isinstance(content, str) else json.dumps(content)
    return AssistantMessage(text=text, usage=USAGE, model=MODEL)
