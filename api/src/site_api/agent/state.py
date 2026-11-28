"""The graph's state: what the agents read and write. The checkpointer saves it per chat."""

import operator
from typing import Annotated, Any, Literal
from uuid import UUID

from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

# A Literal puts the allowed names in the tool schema, so the model picks one of these
# instead of inventing an agent that has no route in the graph.
AgentName = Literal["tasks_agent", "records_agent", "photos_agent"]


class Delegation(BaseModel):
    agent: AgentName = Field(description="The agent to be called.")
    task: str = Field(
        description="The part of the request this agent handles. "
        "Leave out anything another agent handles."
    )


class CoordinatorProperties(BaseModel):
    iteration: int = 0  # delegations made so far this turn
    final_answer: bool = False
    next_agent: str = ""  # the agent now running (or that has just finished)
    task: str = ""  # what that agent was asked to do
    plan: list[Delegation] = []


class AgentProperties(BaseModel):
    iteration: int = 0  # model calls made so far in this delegation
    final_answer: bool = False


class State(BaseModel):
    # The whole conversation: the user's messages, the agents' tool calls and answers, and the
    # coordinator's final answers. add_messages appends new messages and gives each one an id.
    messages: Annotated[list[Any], add_messages] = []
    # Photo ids each final answer cites, keyed by that answer's message id. A user message that
    # had photos attached has an entry too. Kept in the state so the photos come back when the
    # chat is reloaded. operator.or_ merges in each new entry.
    photo_ids: Annotated[dict[str, list[int]], operator.or_] = {}
    # Photo ids gathered so far this turn: the ones the user attached, then the ones the records
    # and photos agents hand back. The coordinator files them under its final answer in
    # photo_ids. Reset at the start of every turn.
    found_photo_ids: list[int] = []
    # The same pair for site records: the ids each final answer is about, keyed by that answer's
    # message id, and the ids the records agent has handed back so far this turn.
    record_ids: Annotated[dict[str, list[UUID]], operator.or_] = {}
    found_record_ids: list[UUID] = []
    coordinator_agent: CoordinatorProperties = CoordinatorProperties()
    tasks_agent: AgentProperties = AgentProperties()
    records_agent: AgentProperties = AgentProperties()
    photos_agent: AgentProperties = AgentProperties()
