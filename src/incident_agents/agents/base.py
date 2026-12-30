"""The agent loop: think, call tools, read the results, repeat, conclude."""

from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from incident_agents.llm.base import (
    LLM,
    LLMError,
    Message,
    ToolCall,
    ToolResult,
    Usage,
    UserMessage,
)
from incident_agents.mcp_client.toolbox import Toolbox, ToolOutcome
from incident_agents.state import Finding


class ToolStep(BaseModel):
    call: ToolCall
    outcome: ToolOutcome


class AgentResult(BaseModel):
    """Either a finding or the reason why there is none. A failure is reported, not hidden."""

    finding: Finding | None = None
    failure: str | None = None
    steps: list[ToolStep] = []
    usage: Usage = Usage()


OnStep = Callable[[ToolStep], None]


async def run_agent(
    llm: LLM,
    toolbox: Toolbox,
    *,
    system: str,
    task: str,
    max_rounds: int,
    on_step: OnStep = lambda _step: None,
) -> AgentResult:
    """Run until the model concludes. It may ask for tools in at most max_rounds turns."""
    messages: list[Message] = [UserMessage(text=task)]
    result = AgentResult()
    rounds = 0
    repairing = False
    while True:
        # Without tools on offer, the model can only answer.
        tools = [] if repairing or rounds == max_rounds else toolbox.tools
        try:
            reply = await llm.complete(
                system=system, messages=messages, tools=tools, output_type=Finding
            )
        except LLMError as error:
            result.failure = str(error)
            return result
        result.usage += reply.usage
        messages.append(reply)

        if reply.tool_calls and tools:
            rounds += 1
            for call in reply.tool_calls:
                step = ToolStep(call=call, outcome=await toolbox.call(call))
                result.steps.append(step)
                on_step(step)
                messages.append(ToolResult(call_id=call.id, text=step.outcome.text))
            if rounds == max_rounds:
                messages.append(
                    UserMessage(text="No tool calls left. Conclude with what you have.")
                )
            continue

        try:
            finding = Finding.model_validate_json(reply.text)
            problem = _unsupported_evidence(finding, result.steps)
        except ValidationError as error:
            problem = str(error)
        if not problem:
            result.finding = finding
            return result
        if repairing:
            result.failure = f"Invalid answer after one correction: {problem}"
            return result
        repairing = True
        messages.append(UserMessage(text=f"Your answer is invalid. Correct it.\n{problem}"))


def _unsupported_evidence(finding: Finding, steps: list[ToolStep]) -> str | None:
    """Catch invented evidence: every excerpt must exist in something a tool returned."""
    seen = [_plain(step.outcome.text) for step in steps if not step.outcome.is_error]
    missing = [
        evidence.excerpt
        for evidence in finding.evidence
        if not evidence.excerpt.strip()
        or not any(_plain(evidence.excerpt) in text for text in seen)
    ]
    if not missing:
        return None
    return "These excerpts are not in any tool result, copy them exactly: " + " | ".join(missing)


def _plain(text: str) -> str:
    """Ignore JSON escaping and spacing, which say nothing about the content."""
    return " ".join(text.replace("\\", "").split())
