"""Provider-neutral LLM interface. Agents depend on this file only, never on a vendor SDK."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel

# Fewer dimensions than the default 1536 make smaller vectors, with little loss for short texts.
EMBEDDING_DIMENSIONS = 512


class LLMError(Exception):
    """The model gave no usable answer: API failure, refusal or cut-off response."""


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    """The model asking us to run a tool. The arguments are its raw, unchecked JSON."""

    id: str
    name: str
    arguments: str


class Usage(BaseModel):
    input_tokens: int = 0
    cached_input_tokens: int = 0  # Read from the cache. Part of input_tokens, but cheaper.
    cache_write_tokens: int = 0  # Written to the cache. Part of input_tokens, but dearer.
    output_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            cached_input_tokens=self.cached_input_tokens + other.cached_input_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )


class UserMessage(BaseModel):
    role: Literal["user"] = "user"
    text: str


class ToolResult(BaseModel):
    role: Literal["tool"] = "tool"
    call_id: str
    text: str


class AssistantMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    text: str = ""
    tool_calls: list[ToolCall] = []
    usage: Usage = Usage()
    model: str = ""  # Which model answered, to estimate the cost.
    # The turn in the provider's own format. OpenAI needs its reasoning items sent back.
    provider_items: list[dict[str, Any]] = []


Message = UserMessage | AssistantMessage | ToolResult


class LLM(Protocol):
    async def complete(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec],
        output_type: type[BaseModel],
    ) -> AssistantMessage:
        """One turn. The model either calls tools or answers with JSON for output_type."""
        ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Turn each text into a vector. Texts with similar meaning get nearby vectors."""
        ...
