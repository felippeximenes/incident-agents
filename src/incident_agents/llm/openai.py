"""OpenAI implementation of the LLM interface, on the Responses API."""

from typing import Any, cast

from openai import AsyncOpenAI, OpenAI, OpenAIError
from openai.types.responses import Response, ResponseInputParam, ToolParam
from pydantic import BaseModel

from incident_agents.llm.base import (
    EMBEDDING_DIMENSIONS,
    AssistantMessage,
    LLMError,
    Message,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
    UserMessage,
)

MAX_OUTPUT_TOKENS = 8_000
EMBEDDING_MODEL = "text-embedding-3-small"


class OpenAILLM:
    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client  # The SDK already retries rate limits, 5xx and network errors.
        self._model = model

    async def complete(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        output_type: type[BaseModel],
    ) -> AssistantMessage:
        input_items = [item for message in messages for item in _to_input(message)]
        try:
            response = await self._client.responses.create(
                model=self._model,
                instructions=system,
                input=cast(ResponseInputParam, input_items),
                tools=[cast(ToolParam, _to_tool(tool)) for tool in tools],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": output_type.__name__,
                        "schema": output_type.model_json_schema(),
                        "strict": True,
                    }
                },
                reasoning={"effort": "low"},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                store=False,  # We resend the history ourselves, so OpenAI need not keep it.
            )
        except OpenAIError as error:
            raise LLMError(f"OpenAI request failed: {_describe(error)}") from error
        return _to_message(response, self._model)


class OpenAIEmbedder:
    def __init__(self, client: OpenAI) -> None:
        self._client = client

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = self._client.embeddings.create(
                model=EMBEDDING_MODEL, input=texts, dimensions=EMBEDDING_DIMENSIONS
            )
        except OpenAIError as error:
            raise LLMError(f"OpenAI request failed: {_describe(error)}") from error
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]


def _describe(error: OpenAIError) -> str:
    """Type and code only. The full text of an authentication error repeats part of the key."""
    code = getattr(error, "code", None)
    return f"{type(error).__name__} ({code})" if code else type(error).__name__


def _to_tool(tool: ToolSpec) -> dict[str, Any]:
    # Strict mode would forbid optional parameters. The MCP server validates every call anyway,
    # and its error message lets the model correct itself.
    return {"type": "function", **tool.model_dump(), "strict": False}


def _to_input(message: Message) -> list[dict[str, Any]]:
    match message:
        case UserMessage():
            return [{"role": "user", "content": message.text}]
        case ToolResult():
            return [
                {
                    "type": "function_call_output",
                    "call_id": message.call_id,
                    "output": message.text,
                }
            ]
        case AssistantMessage():
            return message.provider_items


def _to_message(response: Response, model: str) -> AssistantMessage:
    if response.status != "completed":
        details = response.incomplete_details
        raise LLMError(f"Response {response.status}: {details.reason if details else 'unknown'}")
    calls = []
    for item in response.output:
        if item.type == "function_call":
            calls.append(ToolCall(id=item.call_id, name=item.name, arguments=item.arguments))
        elif item.type == "message":
            for part in item.content:
                if part.type == "refusal":
                    raise LLMError(f"The model refused: {part.refusal}")
    usage = Usage()
    if response.usage:
        usage = Usage(
            input_tokens=response.usage.input_tokens,
            cached_input_tokens=response.usage.input_tokens_details.cached_tokens,
            cache_write_tokens=response.usage.input_tokens_details.cache_write_tokens,
            output_tokens=response.usage.output_tokens,
        )
    return AssistantMessage(
        text=response.output_text,
        tool_calls=calls,
        usage=usage,
        model=model,
        provider_items=[item.to_dict(mode="json") for item in response.output],
    )
