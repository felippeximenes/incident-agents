"""The agent loop: think, call tools, read the results, repeat, conclude."""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from incident_agents.llm.base import LLM, LLMError, Message, ToolResult, UserMessage
from incident_agents.mcp_client.toolbox import Toolbox
from incident_agents.state import AgentName, AgentResult, Finding, ToolStep

MAX_ROUNDS = 8

OnStep = Callable[[ToolStep], None]


@dataclass(frozen=True)
class Specialist:
    name: AgentName
    description: str  # Read by the orchestrator to decide what to ask.
    system_prompt: str
    # Compares a finding with the tool results. Returns what is wrong, or None.
    check: Callable[[Finding, list[ToolStep]], str | None]


async def investigate(
    specialist: Specialist,
    llm: LLM,
    toolbox: Toolbox,
    task: str,
    on_step: OnStep = lambda _step: None,
) -> AgentResult[Finding]:
    return await run_agent(
        llm,
        system=specialist.system_prompt,
        task=task,
        output_type=Finding,
        check=specialist.check,
        toolbox=toolbox,
        max_rounds=MAX_ROUNDS,
        on_step=on_step,
    )


async def run_agent[T: BaseModel](
    llm: LLM,
    *,
    system: str,
    task: str,
    output_type: type[T],
    check: Callable[[T, list[ToolStep]], str | None],
    toolbox: Toolbox | None = None,
    max_rounds: int = 0,
    on_step: OnStep = lambda _step: None,
) -> AgentResult[T]:
    """Run until the model concludes. It may ask for tools in at most max_rounds turns."""
    messages: list[Message] = [UserMessage(text=task)]
    result = AgentResult[T]()
    rounds = 0
    repairing = False
    while True:
        # Without tools on offer, the model can only answer.
        may_use_tools = toolbox is not None and not repairing and rounds < max_rounds
        tools = toolbox.tools if toolbox and may_use_tools else []
        try:
            reply = await llm.complete(
                system=system, messages=messages, tools=tools, output_type=output_type
            )
        except LLMError as error:
            result.failure = str(error)
            return result
        result.usage += reply.usage
        messages.append(reply)

        if reply.tool_calls and toolbox and may_use_tools:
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
            output = output_type.model_validate_json(reply.text)
            problem = check(output, result.steps)
        except ValidationError as error:
            problem = str(error)
        if not problem:
            result.output = output
            return result
        if repairing:
            result.failure = f"Invalid answer after one correction: {problem}"
            return result
        repairing = True
        messages.append(UserMessage(text=f"Your answer is invalid. Correct it.\n{problem}"))
