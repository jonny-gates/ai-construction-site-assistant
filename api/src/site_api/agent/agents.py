"""The agents, ported from notebooks/Coordinator-Agent.ipynb and notebooks/utils/agents.py.

The coordinator plans how to answer the user and hands one task at a time to the tasks, records
or photos agent. That agent calls its tools until it can answer, then hands back.

Every agent has to call a tool on every step (tool_choice="any"), so each step is either real
work or one of the response models below.

The prompts live in Langfuse (Prompts in the project sidebar), not in this file, so they can
be edited and versioned without a code change. See get_prompt below.
"""

from contextlib import suppress
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langfuse import get_client, propagate_attributes
from langfuse.model import TextPromptClient
from pydantic import BaseModel, Field, SecretStr

from site_api.agent.state import AgentName, CoordinatorProperties, Delegation, State
from site_api.agent.tools import photo_tools, record_tools, task_tools
from site_api.config import get_settings

settings = get_settings()

MAX_DELEGATIONS = 4  # after this many, the coordinator has to answer
MAX_TOOL_ROUNDS = 5  # after this many, the tasks, records or photos agent has to answer

llm = ChatOpenAI(
    model=settings.model_chat,
    api_key=SecretStr(settings.openai_api_key),
    reasoning_effort="none",
    use_responses_api=True,
)


### Prompts


def get_prompt(name: str) -> TextPromptClient:
    """The version of a prompt that is labelled `production` in Langfuse.

    The Langfuse client keeps a copy for a minute and refreshes it in the background, so only the
    first call after startup waits on the network, and an edit in Langfuse reaches the agents
    about a minute after it is labelled `production`.
    """
    return get_client().get_prompt(name, label="production")


def today() -> str:
    """Today's date as the agent prompts show it, e.g. "Friday 27 November 2026"."""
    return f"{datetime.now(ZoneInfo(settings.app_timezone)):%A %d %B %Y}"


### What the agents can reply with


class Plan(BaseModel):
    """Call this to hand the next part of the request to an agent."""

    next_agent: AgentName = Field(description="The next agent to be called.")
    task: str = Field(
        description="The task for next_agent only: just the part of the request that agent "
        "handles. Leave out anything another agent handles."
    )
    plan: list[Delegation] = Field(
        description="The delegations still to be done, in order, starting with next_agent. "
        "Leave out agents that have already answered."
    )


class FinalResponse(BaseModel):
    """Call this to give the user your final answer."""

    answer: str = Field(description="The answer to show the user.")


class FinalAgentResponse(BaseModel):
    """Call this tool when the final answer is possible using available information."""

    answer: str = Field(description="Answer to the request")


class FinalRecordsAgentResponse(FinalAgentResponse):
    """Call this tool when the final answer is possible using available information."""

    photo_ids: list[int] = Field(
        description="IDs of the photos attached to the records in your answer, as listed on "
        "each record. Empty if they have none."
    )
    record_ids: list[UUID] = Field(
        description="IDs of the records your answer is about: the ones you listed, created or "
        "updated, in the order you mention them. Empty if there are none."
    )


class FinalPhotosAgentResponse(FinalAgentResponse):
    """Call this tool when the final answer is possible using available information."""

    photo_ids: list[int] = Field(
        description="IDs of the photos that match the request, best first. Empty if none match."
    )


### Coordinator


def progress_reminder(coordinator: CoordinatorProperties) -> list[SystemMessage]:
    """After a delegation, remind the coordinator which agent has just answered and what is left
    of its plan. The plan isn't kept in the conversation history, so without this it would start
    over."""
    last_agent = coordinator.next_agent
    if not last_agent:  # the start of a turn: nothing has been delegated yet
        return []
    # The finished step is left out, or the coordinator tends to delegate it again.
    remaining = [step for step in coordinator.plan if step.agent != last_agent]
    prompt = get_prompt("coordinator-agent-progress").compile(
        last_agent=last_agent,
        remaining="\n".join(f"- {step.agent}: {step.task}" for step in remaining)
        or "None. Every step is done, so give the final answer now.",
    )
    return [SystemMessage(prompt)]


async def coordinator_agent(state: State) -> dict[str, Any]:
    coordinator = state.coordinator_agent
    # Once it's out of delegations the coordinator has to answer, so every turn ends with one.
    out_of_delegations = coordinator.iteration >= MAX_DELEGATIONS
    llm_with_tools = llm.bind_tools(
        [Plan, FinalResponse],
        tool_choice="FinalResponse" if out_of_delegations else "any",
        # One decision per step: either the next delegation or the final answer
        parallel_tool_calls=False,
    )
    prompt = get_prompt("coordinator-agent")
    # propagate_attributes links the model call to this prompt version in the Langfuse trace.
    with propagate_attributes(prompt=prompt):
        response = await llm_with_tools.ainvoke(
            [
                SystemMessage(prompt.compile()),
                *state.messages,
                # Last, because the model follows the end of a long conversation more closely
                # than the system prompt at the top of it.
                *progress_reminder(coordinator),
            ]
        )
    decision = response.tool_calls[0]
    args = decision["args"]

    if decision["name"] == "Plan":
        # The plan stays out of the conversation; it lives in the state, where the edges and
        # the chosen agent read it.
        return {
            "coordinator_agent": {
                "iteration": coordinator.iteration + 1,
                "next_agent": args["next_agent"],
                "task": args["task"],
                "plan": args["plan"],
            },
            # Every delegation starts that agent's step count from zero.
            args["next_agent"]: {},
        }

    # Save the answer as a plain message rather than the FinalResponse tool call. OpenAI rejects a
    # history holding a tool call with no result, which would break the chat's next turn.
    answer_id = str(uuid4())
    answer = AIMessage(
        content=args["answer"],
        id=answer_id,
        # The Langfuse trace of this turn, kept on the message so the user's feedback on the
        # answer can be attached to it, even after the chat is reloaded. None when untraced.
        additional_kwargs={"trace_id": get_client().get_current_trace_id()},
    )
    return {
        "messages": [answer],
        # The photos and records behind this answer are the ones the agents handed back this
        # turn.
        "photo_ids": {answer_id: state.found_photo_ids},
        "record_ids": {answer_id: state.found_record_ids},
        "coordinator_agent": {"iteration": coordinator.iteration + 1, "final_answer": True},
    }


### Tasks agent


async def tasks_agent(state: State) -> dict[str, Any]:
    prompt = get_prompt("tasks-agent")
    # The coordinator's task for this agent, so it does its part of the request and no more
    system = prompt.compile(today=today(), task=state.coordinator_agent.task)
    # On its last allowed step the agent has to answer, so it never hands back to the
    # coordinator with a tool call still waiting for a result.
    out_of_rounds = state.tasks_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*task_tools, FinalAgentResponse],
        tool_choice="FinalAgentResponse" if out_of_rounds else "any",
    )
    with propagate_attributes(prompt=prompt):
        response = await llm_with_tools.ainvoke([SystemMessage(system), *state.messages])

    final = next(
        (call for call in response.tool_calls if call["name"] == "FinalAgentResponse"), None
    )
    return {
        # Like the coordinator, save the answer as a plain message, not a tool call.
        "messages": [AIMessage(content=final["args"]["answer"]) if final else response],
        "tasks_agent": {
            "iteration": state.tasks_agent.iteration + 1,
            "final_answer": final is not None,
        },
    }


### Records agent


def to_uuids(ids: list[str]) -> list[UUID]:
    """The record IDs the model gave, leaving out any it didn't copy exactly. A bad one kept in
    the chat's state would fail the record lookup every time the chat is loaded."""
    uuids = []
    for id_ in ids:
        with suppress(ValueError):
            uuids.append(UUID(id_))
    return uuids


async def records_agent(state: State) -> dict[str, Any]:
    prompt = get_prompt("records-agent")
    system = prompt.compile(today=today(), task=state.coordinator_agent.task)
    out_of_rounds = state.records_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*record_tools, FinalRecordsAgentResponse],
        tool_choice="FinalRecordsAgentResponse" if out_of_rounds else "any",
    )
    with propagate_attributes(prompt=prompt):
        response = await llm_with_tools.ainvoke([SystemMessage(system), *state.messages])

    final = next(
        (call for call in response.tool_calls if call["name"] == "FinalRecordsAgentResponse"), None
    )
    update: dict[str, Any] = {
        "messages": [AIMessage(content=final["args"]["answer"]) if final else response],
        "records_agent": {
            "iteration": state.records_agent.iteration + 1,
            "final_answer": final is not None,
        },
    }
    if final:
        # The records go in the answer's records panel. Added to what an earlier delegation
        # this turn found: dict.fromkeys drops repeats and keeps the order.
        records = [*state.found_record_ids, *to_uuids(final["args"]["record_ids"])]
        update["found_record_ids"] = list(dict.fromkeys(records))
        # Their evidence photos go in the answer's gallery, the same way the photos agent's
        # finds do below.
        found = [*state.found_photo_ids, *final["args"]["photo_ids"]]
        update["found_photo_ids"] = list(dict.fromkeys(found))
    return update


### Photos agent


async def photos_agent(state: State) -> dict[str, Any]:
    prompt = get_prompt("photos-agent")
    system = prompt.compile(today=today(), task=state.coordinator_agent.task)
    out_of_rounds = state.photos_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*photo_tools, FinalPhotosAgentResponse],
        tool_choice="FinalPhotosAgentResponse" if out_of_rounds else "any",
    )
    with propagate_attributes(prompt=prompt):
        response = await llm_with_tools.ainvoke([SystemMessage(system), *state.messages])

    final = next(
        (call for call in response.tool_calls if call["name"] == "FinalPhotosAgentResponse"), None
    )
    update: dict[str, Any] = {
        "messages": [AIMessage(content=final["args"]["answer"]) if final else response],
        "photos_agent": {
            "iteration": state.photos_agent.iteration + 1,
            "final_answer": final is not None,
        },
    }
    if final:
        # Added to what an earlier delegation this turn found. dict.fromkeys drops repeats and
        # keeps the order.
        found = [*state.found_photo_ids, *final["args"]["photo_ids"]]
        update["found_photo_ids"] = list(dict.fromkeys(found))
    return update
