"""What the agents produce. Every LLM answer is validated against these models.

Fields have no defaults and unknown fields are forbidden because the strict structured output
of the OpenAI API requires both.
"""

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(LLMOutput):
    source: str = Field(description="Where it came from, e.g. logs:checkout.")
    excerpt: str = Field(description="Exact text copied from a tool result, never paraphrased.")
    timestamp: AwareDatetime | None = Field(description="When it happened, if known.")


class Finding(LLMOutput):
    hypothesis: str = Field(description="Most likely explanation, or that none was confirmed.")
    confidence: float = Field(ge=0, le=1)
    evidence: list[Evidence]
    open_questions: list[str] = Field(description="What could not be confirmed.")
