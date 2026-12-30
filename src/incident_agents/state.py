"""Everything an investigation produces and saves. LLM answers are validated against LLMOutput.

LLMOutput models have no defaults and forbid unknown fields because the strict structured output
of the OpenAI API requires both.
"""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from incident_agents.llm.base import ToolCall, Usage

AgentName = Literal["logs", "metrics", "knowledge"]


class LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


# What a specialist answers.


class Evidence(LLMOutput):
    source: str = Field(description="Where it came from, e.g. logs:checkout.")
    excerpt: str = Field(description="What the tool result says.")
    timestamp: AwareDatetime | None = Field(description="When it happened, if known.")


class Finding(LLMOutput):
    hypothesis: str = Field(description="Most likely explanation, or that none was confirmed.")
    confidence: float = Field(ge=0, le=1)
    evidence: list[Evidence]
    open_questions: list[str] = Field(description="What could not be confirmed.")


# What the orchestrator answers.


class Task(LLMOutput):
    agent: AgentName
    question: str = Field(description="One specific question for this agent.")
    needs_findings: bool = Field(
        description="True if the agent must see what the others found before it starts."
    )


class Plan(LLMOutput):
    language: str = Field(description="Language of the incident description, such as English.")
    reasoning: str
    tasks: list[Task]


class Review(LLMOutput):
    reasoning: str = Field(description="What is contradictory or weakly supported, if anything.")
    follow_ups: list[Task] = Field(description="Empty when the findings are sufficient.")


class ActionDraft(LLMOutput):
    action: str
    doc_id: str | None = Field(description="The runbook or postmortem that recommends it.")


class Conclusion(LLMOutput):
    # The model writes the fields in this order: first it reasons and lists its doubts, then it
    # decides. With the cause first, the doubts ended up inside the cause.
    reasoning: str = Field(description="How the evidence leads to the conclusion.")
    unconfirmed: list[str] = Field(description="Every doubt, and what could not be confirmed.")
    root_cause: str | None = Field(
        description="The chain from the trigger to the symptom, in one or two plain sentences "
        "without doubts. null when the evidence does not confirm a cause."
    )
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(description="Ids of the evidence that matters, e.g. E3.")
    actions: list[ActionDraft]


# What our code builds and saves.


class ToolOutcome(BaseModel):
    text: str
    is_error: bool


class ToolStep(BaseModel):
    call: ToolCall
    outcome: ToolOutcome


class AgentResult[T: BaseModel](BaseModel):
    """Either an output or the reason why there is none. A failure is reported, not hidden."""

    output: T | None = None
    failure: str | None = None
    steps: list[ToolStep] = []
    usage: Usage = Usage()


class Assignment(BaseModel):
    round: int
    task: Task
    result: AgentResult[Finding] | None = None


class TimelineEvent(BaseModel):
    timestamp: datetime
    source: str
    event: str


class RecommendedAction(BaseModel):
    action: str
    doc_id: str | None
    doc_date: str | None


class IncidentReport(BaseModel):
    incident: str
    root_cause: str | None
    confidence: float
    reasoning: str
    evidence: list[Evidence]
    timeline: list[TimelineEvent]
    actions: list[RecommendedAction]
    unconfirmed: list[str]
    gaps: list[str] = Field(description="Agents that failed, so their part was not analyzed.")


class InvestigationState(BaseModel):
    id: str
    incident: str
    plan: Plan | None = None
    assignments: list[Assignment] = []
    review: Review | None = None
    report: IncidentReport | None = None
    failure: str | None = None
    usage: Usage = Usage()

    @property
    def brief(self) -> str:
        """How every task starts. Models drift to other languages unless told each time."""
        language = f"\nWrite in {self.plan.language}." if self.plan else ""
        return f"Incident: {self.incident}{language}"
