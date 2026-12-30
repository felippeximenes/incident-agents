"""Schema of an evaluation case: the incident shown to the agents and its answer key."""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

CASES_DIR = Path(__file__).parent / "cases"


class StrictModel(BaseModel):
    """Rejects unknown fields, so a typo in a case file fails instead of being ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Window(StrictModel):
    start: AwareDatetime
    end: AwareDatetime

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end


class LogEvidence(StrictModel):
    source: Literal["logs"]
    service: str
    contains: str


class MetricEvidence(StrictModel):
    source: Literal["metrics"]
    service: str
    metric: str
    reaches: float = Field(description="Value hit inside the window and never in the baseline.")


class KnowledgeEvidence(StrictModel):
    source: Literal["knowledge"]
    doc_id: str


Evidence = Annotated[
    LogEvidence | MetricEvidence | KnowledgeEvidence, Field(discriminator="source")
]


class Case(StrictModel):
    id: str
    title: str
    description: str = Field(description="The only text the agents receive.")
    window: Window
    root_cause: str | None = Field(description="None when the data cannot confirm a cause.")
    required_facts: list[list[str]] = Field(
        description="What a right root cause must mention. Each fact lists its accepted wordings."
    )
    expected_evidence: list[Evidence] = Field(min_length=1)
    expected_tools: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _facts_only_with_a_cause(self) -> Self:
        if bool(self.required_facts) != (self.root_cause is not None):
            raise ValueError("required_facts must be given exactly when there is a root cause")
        return self


def load_cases(directory: Path = CASES_DIR) -> list[Case]:
    return [
        Case.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
    ]
