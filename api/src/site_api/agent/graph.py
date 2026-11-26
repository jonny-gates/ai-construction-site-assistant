"""The chat agent as a LangGraph graph, following the course's QnA agent.

    START -> agent_node -> (search_photos call) -> tool_node -> agent_node -> ...
                        -> (FinalResponse call)  -> END

main.py compiles `workflow` with a Postgres checkpointer, so each chat's state (its messages and
the photos each answer cites) is saved under the chat's id, which LangGraph calls the thread id.
"""

import operator
from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Any
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field, SecretStr

from site_api import rag
from site_api.config import get_settings
from site_api.llm import tracing

settings = get_settings()

SYSTEM_PROMPT = """You are an assistant for people working on construction projects.
You can chat normally, and you can search the site photo library with the search_photos tool.

When someone asks about photos or what's been seen on site:
- Call search_photos with a short plain-English description of what to look for. If the question
  covers several things, make all the searches at once.
- Answer only from the photo descriptions it returns. Never invent details that aren't described.
- If a photo matches most of the request but not all of it, you can still offer it, but say plainly
  what's different (for example, "this shows red roof tiles going on, but it isn't raining").
- If no photos match, say you couldn't find any.
- Refer to photos as "photo 157".

Always finish by calling FinalResponse with your answer and the IDs of the photos it refers to.
Keep answers short and use everyday site language."""


### Tools


@tool
def search_photos(query: str) -> str:
    """Search the site photo library for photos matching a plain-English description, e.g.
    'orange drainage pipe laid on sand'. Returns up to 5 photos, best first, each with its ID,
    a relevance score from 0 to 1 and a written description of what it shows."""
    photos = rag.search_photos(query)
    lines = [f"- Photo {p['id']} (relevance {p['relevance']}): {p['description']}" for p in photos]
    return "\n".join(lines) or "No photos matched."


class FinalResponse(BaseModel):
    """Your final answer to the user. Always finish by calling this, even if you didn't search."""

    answer: str = Field(description="The answer to show the user.")
    photo_ids: list[int] = Field(
        description="IDs of the photos the answer refers to, best first. Empty if none."
    )


### State


class State(BaseModel):
    # add_messages appends new messages to the chat's history (and gives each one an id).
    messages: Annotated[list[Any], add_messages] = []
    # Photo ids each final answer cites, keyed by that answer's message id. Kept in the state so
    # the photos come back when the chat is reloaded. operator.or_ merges in each new entry.
    photo_ids: Annotated[dict[str, list[int]], operator.or_] = {}


### Nodes

llm = ChatOpenAI(
    model=settings.model_chat,
    api_key=SecretStr(settings.openai_api_key),
    reasoning_effort="none",
    use_responses_api=True,
).bind_tools(
    [search_photos, FinalResponse],
    tool_choice="any",  # must call a tool every time, so it always ends with FinalResponse
)


async def agent_node(state: State) -> dict:
    # async so the model call doesn't block the API's event loop while it waits
    response = await llm.ainvoke([SystemMessage(SYSTEM_PROMPT), *state.messages])

    final = next((call for call in response.tool_calls if call["name"] == "FinalResponse"), None)
    if final is None:
        return {"messages": [response]}  # it asked to search: tool_node runs next

    # Save the answer as a plain message rather than the FinalResponse tool call. OpenAI rejects a
    # history holding a tool call with no result, which would break the chat's next turn.
    answer = AIMessage(content=final["args"]["answer"], id=str(uuid4()))
    return {"messages": [answer], "photo_ids": {answer.id: final["args"]["photo_ids"]}}


### Edges


def route(state: State) -> str:
    """After the agent: run the tools it asked for, or stop once it has answered."""
    return "tool_node" if state.messages[-1].tool_calls else END


### Graph

workflow = StateGraph(State)
workflow.add_node("agent_node", agent_node)
workflow.add_node("tool_node", ToolNode([search_photos]))
workflow.add_edge(START, "agent_node")
workflow.add_conditional_edges("agent_node", route, ["tool_node", END])
workflow.add_edge("tool_node", "agent_node")


### Running it


def thread(chat_id: Any) -> RunnableConfig:
    return {"configurable": {"thread_id": str(chat_id)}}


def run_config(chat_id: Any, turn: tracing.ChatTurn) -> RunnableConfig:
    """thread() plus the turn's tracing callbacks, for the runs that call the model."""
    config = thread(chat_id)
    config["callbacks"] = turn.callbacks
    return config


def to_dict(message: Any, photo_ids: dict[str, list[int]]) -> dict:
    ids = photo_ids.get(message.id, [])
    photos = rag.get_photos(ids)
    return {
        "role": "user" if isinstance(message, HumanMessage) else "assistant",
        "content": message.content,
        "photos": [photos[i] for i in ids if i in photos],
    }


async def send_message(graph: CompiledStateGraph, chat_id: Any, content: str) -> dict:
    """Run one turn. The checkpointer loads the chat's earlier messages and saves the new ones."""
    with tracing.chat_turn(settings, chat_id, content) as turn:
        state = await graph.ainvoke(
            {"messages": [HumanMessage(content)]}, run_config(chat_id, turn)
        )
        reply = to_dict(state["messages"][-1], state["photo_ids"])
        turn.set_output(reply["content"])
    return reply


def to_events(node: str, changes: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Turn one node's update (what the node returned) into events for the UI."""
    messages = changes["messages"]
    if node == "tool_node":
        for message in messages:  # one ToolMessage per search (they can run in parallel)
            found = sum(line.startswith("- Photo") for line in message.content.splitlines())
            yield {"type": "tool_result", "name": message.name, "found": found}
    elif messages[-1].tool_calls:  # agent_node asked for searches; tool_node runs next
        for call in messages[-1].tool_calls:
            yield {"type": "tool_call", "name": call["name"], "args": call["args"]}
    else:  # agent_node answered (FinalResponse already turned into a plain AIMessage)
        answer = to_dict(messages[-1], changes["photo_ids"])
        yield {"type": "final_answer", "message": answer}


async def stream_message(
    graph: CompiledStateGraph, chat_id: Any, content: str
) -> AsyncIterator[dict[str, Any]]:
    """Run one turn like send_message, but yield events as each node finishes.

    stream_mode="updates" gives {node_name: what_that_node_returned} after every step.
    """
    with tracing.chat_turn(settings, chat_id, content) as turn:
        async for update in graph.astream(
            {"messages": [HumanMessage(content)]}, run_config(chat_id, turn), stream_mode="updates"
        ):
            for node, changes in update.items():
                for event in to_events(node, changes):
                    if event["type"] == "final_answer":
                        turn.set_output(event["message"]["content"])
                    yield event


async def get_messages(graph: CompiledStateGraph, chat_id: Any) -> list[dict]:
    """The chat as the user saw it: their messages and the final answers, without tool calls."""
    state = (await graph.aget_state(thread(chat_id))).values
    photo_ids = state.get("photo_ids", {})
    return [
        to_dict(message, photo_ids)
        for message in state.get("messages", [])  # a new chat has no saved state yet
        if isinstance(message, HumanMessage)
        or (isinstance(message, AIMessage) and not message.tool_calls)
    ]
