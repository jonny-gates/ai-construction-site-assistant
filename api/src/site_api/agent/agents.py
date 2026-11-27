"""The agents, ported from notebooks/Coordinator-Agent.ipynb and notebooks/utils/agents.py.

The coordinator plans how to answer the user and hands one task at a time to the tasks, records
or photos agent. That agent calls its tools until it can answer, then hands back.

Every agent has to call a tool on every step (tool_choice="any"), so each step is either real
work or one of the response models below.
"""

from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from langchain_core.messages import AIMessage, SystemMessage
from langchain_openai import ChatOpenAI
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
    photo_ids: list[int] = Field(
        description="IDs of the photos the answer refers to, best first. Empty if none."
    )


class FinalAgentResponse(BaseModel):
    """Call this tool when the final answer is possible using available information."""

    answer: str = Field(description="Answer to the request")


### Coordinator

COORDINATOR_PROMPT = """You are a Coordinator Agent as part of a construction site assistant.

## Instructions

- Your role is to create plans for solving user queries and delegate the tasks accordingly.
- You will be given a conversation history, your task is to create a plan for solving the user's query.
- After the plan is created, you should output the next agent to invoke and the task to be performed by that agent.
- Once an agent finishes its task, you will be handed the control back, you should then review the conversation history and revise the plan.
- If there is a sequence of tasks to be performed by a single agent, you should combine them into a single task.
- Do not route to any agent if the user's query needs clarification or is irrelevant. Do it yourself.
- Each agent can only do its own kind of work, e.g. tasks_agent cannot look at photos or records. A query that covers several areas needs a separate delegation for each one, with a task limited to that agent's area.
- An agent that has already answered is finished. Never delegate the same work to it again, even if it says it found nothing.
- When every part of the query has been answered, give the final answer. Keep it short and use everyday site language. Refer to photos as "photo 157".

## Available Agents

- tasks_agent: The user is asking about the to-do list. This can be listing tasks, adding a task or marking one as done.
- records_agent: The user is asking about records on the construction site. This can be logging something that happened on site (progress, delays, safety, people hours, equipment, materials or notes), or listing or correcting those records.
- photos_agent: The user is asking about photos taken on the construction site. This can be a search for photos showing something, e.g. formwork, scaffolding or a concrete pour.

## Examples

Question: "What tasks are scheduled for today on the construction site?"
Next agent: tasks_agent

Question: "Can you provide the records for yesterday?"
Next agent: records_agent

Question: "Are there any photos of the scaffolding?"
Next agent: photos_agent

Question: "What tasks do I have, and are there any photos of the scaffolding?"
Plan: tasks_agent, then photos_agent
Next agent: tasks_agent

Question: "Can you help me write an essay?"
Next: FinalResponse
"""  # noqa: E501

PROGRESS_PROMPT = """{last_agent} has just finished its step, and its answer is the message above.
The steps of your plan still to do:
{remaining}"""


def progress_reminder(coordinator: CoordinatorProperties) -> list[SystemMessage]:
    """After a delegation, remind the coordinator which agent has just answered and what is left
    of its plan. The plan isn't kept in the conversation history, so without this it would start
    over."""
    last_agent = coordinator.next_agent
    if not last_agent:  # the start of a turn: nothing has been delegated yet
        return []
    # The finished step is left out, or the coordinator tends to delegate it again.
    remaining = [step for step in coordinator.plan if step.agent != last_agent]
    prompt = PROGRESS_PROMPT.format(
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
    response = await llm_with_tools.ainvoke(
        [
            SystemMessage(COORDINATOR_PROMPT),
            *state.messages,
            # Last, because the model follows the end of a long conversation more closely than
            # the system prompt at the top of it.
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
    return {
        "messages": [AIMessage(content=args["answer"], id=answer_id)],
        "photo_ids": {answer_id: args["photo_ids"]},
        "coordinator_agent": {"iteration": coordinator.iteration + 1, "final_answer": True},
    }


### Tasks agent

TASKS_AGENT_PROMPT = """You are a task manager for a construction site worker.

## Instructions

- Use names and IDs exactly as your tools return them. Don't add any additional context.
- You can call several tools at once if needed.
- As the final answer, provide a summary of all actions performed.

Today is {today:%A %d %B %Y}.

## Your task

{task}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""


async def tasks_agent(state: State) -> dict[str, Any]:
    prompt = TASKS_AGENT_PROMPT.format(
        today=datetime.now(ZoneInfo(settings.app_timezone)),
        # The coordinator's task for this agent, so it does its part of the request and no more
        task=state.coordinator_agent.task,
    )
    # On its last allowed step the agent has to answer, so it never hands back to the
    # coordinator with a tool call still waiting for a result.
    out_of_rounds = state.tasks_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*task_tools, FinalAgentResponse],
        tool_choice="FinalAgentResponse" if out_of_rounds else "any",
    )
    response = await llm_with_tools.ainvoke([SystemMessage(prompt), *state.messages])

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

RECORDS_AGENT_PROMPT = """You are a records manager for a construction site worker. You help the user turn their photos and observations into structured records.

## Instructions

- Use names and IDs exactly as your tools return them. Don't add any additional context.
- You can call several tools at once if needed.
- As the final answer, provide a summary of all actions performed.

Today is {today:%A %d %B %Y}.

## Your task

{task}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""  # noqa: E501


async def records_agent(state: State) -> dict[str, Any]:
    prompt = RECORDS_AGENT_PROMPT.format(
        today=datetime.now(ZoneInfo(settings.app_timezone)),
        task=state.coordinator_agent.task,
    )
    out_of_rounds = state.records_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*record_tools, FinalAgentResponse],
        tool_choice="FinalAgentResponse" if out_of_rounds else "any",
    )
    response = await llm_with_tools.ainvoke([SystemMessage(prompt), *state.messages])

    final = next(
        (call for call in response.tool_calls if call["name"] == "FinalAgentResponse"), None
    )
    return {
        "messages": [AIMessage(content=final["args"]["answer"]) if final else response],
        "records_agent": {
            "iteration": state.records_agent.iteration + 1,
            "final_answer": final is not None,
        },
    }


### Photos agent

PHOTOS_AGENT_PROMPT = """You are a site photos manager for a construction site worker.

## Instructions

- Use names and IDs exactly as your tools return them. Don't add any additional context.
- You can call several tools at once if needed.
- As the final answer, provide a summary of all actions performed.
- Call search_photos with a short plain-English description of what to look for.
- Answer only from the photo descriptions it returns. Never invent details that aren't described.
- If a photo matches most of the request but not all of it, you can still offer it, but say plainly
  what's different (for example, "this shows red roof tiles going on, but it isn't raining").
- If no photos match, say you couldn't find any.
- Refer to photos as "photo 157".

Today is {today:%A %d %B %Y}.

## Your task

{task}

Do only this task. The conversation may ask for more than this, but other agents handle the
rest, so say nothing about it. If the task itself asks for something your tools can't do, say
that you can't do it. Never report that nothing was found for something you had no tool to look up.
"""


async def photos_agent(state: State) -> dict[str, Any]:
    prompt = PHOTOS_AGENT_PROMPT.format(
        today=datetime.now(ZoneInfo(settings.app_timezone)),
        task=state.coordinator_agent.task,
    )
    out_of_rounds = state.photos_agent.iteration >= MAX_TOOL_ROUNDS
    llm_with_tools = llm.bind_tools(
        [*photo_tools, FinalAgentResponse],
        tool_choice="FinalAgentResponse" if out_of_rounds else "any",
    )
    response = await llm_with_tools.ainvoke([SystemMessage(prompt), *state.messages])

    final = next(
        (call for call in response.tool_calls if call["name"] == "FinalAgentResponse"), None
    )
    return {
        "messages": [AIMessage(content=final["args"]["answer"]) if final else response],
        "photos_agent": {
            "iteration": state.photos_agent.iteration + 1,
            "final_answer": final is not None,
        },
    }
