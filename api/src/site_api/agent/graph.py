"""The chat agent as a LangGraph graph, ported from notebooks/Coordinator-Agent.ipynb.

    START -> coordinator_agent -> (Plan)          -> tasks_agent | records_agent | photos_agent
                               -> (FinalResponse) -> END

    tasks_agent -> (tool calls)         -> tasks_agent_tool_node -> tasks_agent -> ...
                -> (FinalAgentResponse) -> coordinator_agent
    (records_agent and photos_agent are wired the same way)

main.py compiles `workflow` with a Postgres checkpointer, so each chat's state (its messages and
the photos and records each answer cites) is saved under the chat's id, which LangGraph calls the
thread id.
"""

import asyncio
from collections.abc import AsyncIterator, Mapping
from typing import Any
from uuid import UUID, uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode

from site_api import rag, titles
from site_api.agent.agents import coordinator_agent, photos_agent, records_agent, tasks_agent
from site_api.agent.state import State
from site_api.agent.tools import photo_tools, record_tools, sessions, task_tools
from site_api.config import get_settings
from site_api.db.repositories import RecordRepository
from site_api.llm import tracing
from site_api.schemas.records import RecordOut

settings = get_settings()


### Edges


def coordinator_agent_edge(state: State) -> str:
    """Stop once the coordinator has answered, otherwise go to the agent it picked."""
    return END if state.coordinator_agent.final_answer else state.coordinator_agent.next_agent


def tasks_agent_edge(state: State) -> str:
    """Back to the coordinator once the agent has answered, otherwise run the tools it asked
    for. The other two agents' edges do the same."""
    return "coordinator_agent" if state.tasks_agent.final_answer else "tasks_agent_tool_node"


def records_agent_edge(state: State) -> str:
    return "coordinator_agent" if state.records_agent.final_answer else "records_agent_tool_node"


def photos_agent_edge(state: State) -> str:
    return "coordinator_agent" if state.photos_agent.final_answer else "photos_agent_tool_node"


### Graph

workflow = StateGraph(State)

workflow.add_node("coordinator_agent", coordinator_agent)
workflow.add_node("tasks_agent", tasks_agent)
workflow.add_node("records_agent", records_agent)
workflow.add_node("photos_agent", photos_agent)

workflow.add_node("tasks_agent_tool_node", ToolNode(task_tools))
workflow.add_node("records_agent_tool_node", ToolNode(record_tools))
workflow.add_node("photos_agent_tool_node", ToolNode(photo_tools))

workflow.add_edge(START, "coordinator_agent")

workflow.add_conditional_edges(
    "coordinator_agent",
    coordinator_agent_edge,
    ["tasks_agent", "records_agent", "photos_agent", END],
)
workflow.add_conditional_edges(
    "tasks_agent", tasks_agent_edge, ["tasks_agent_tool_node", "coordinator_agent"]
)
workflow.add_conditional_edges(
    "records_agent", records_agent_edge, ["records_agent_tool_node", "coordinator_agent"]
)
workflow.add_conditional_edges(
    "photos_agent", photos_agent_edge, ["photos_agent_tool_node", "coordinator_agent"]
)

workflow.add_edge("tasks_agent_tool_node", "tasks_agent")
workflow.add_edge("records_agent_tool_node", "records_agent")
workflow.add_edge("photos_agent_tool_node", "photos_agent")


### Running it


def thread(chat_id: Any) -> RunnableConfig:
    return {"configurable": {"thread_id": str(chat_id)}}


def run_config(chat_id: Any, turn: tracing.ChatTurn) -> RunnableConfig:
    """thread() plus the turn's tracing callbacks, for the runs that call the model."""
    config = thread(chat_id)
    config["callbacks"] = turn.callbacks
    return config


def attached_photos_note(photos: list[dict[str, Any]]) -> SystemMessage:
    """Tells the agents which photos came with the user's message. They can't see the pictures,
    so each one is given as its library id and written description."""
    lines = [f"- Photo {photo['id']}: {photo['description']}" for photo in photos]
    return SystemMessage(
        "The user attached these photos to the message above. They are already saved in the "
        "photo library. If the message asks for a site record, pass the IDs of the photos that "
        "show it as that record's photo_ids.\n" + "\n".join(lines)
    )


def new_turn(content: str, photo_ids: list[int] | None = None) -> dict[str, Any]:
    """The graph's input for one turn: the user's message, a coordinator starting afresh, and no
    photos or records found yet. Without the resets, the checkpointer would carry the
    coordinator's step count and plan, and the last turn's photos and records, over from the
    chat's last turn.

    `photo_ids` are the photos the user attached, already in the library (POST /photos)."""
    message = HumanMessage(content, id=str(uuid4()))
    turn: dict[str, Any] = {
        "messages": [message],
        "coordinator_agent": {},
        "found_photo_ids": [],
        "found_record_ids": [],
    }
    photos = rag.get_photos(photo_ids) if photo_ids else {}
    # An id that isn't in the library is dropped.
    attached = [photos[i] for i in photo_ids or [] if i in photos]
    if attached:
        ids = [photo["id"] for photo in attached]
        # A separate message, so the chat history shows the user's message as they typed it:
        # get_messages leaves this one out.
        turn["messages"].append(attached_photos_note(attached))
        # Filed under the user's message, so it comes back with its photos when the chat is
        # reloaded.
        turn["photo_ids"] = {message.id: ids}
        # And counted as found, so the answer's gallery shows what was attached.
        turn["found_photo_ids"] = ids
    return turn


async def get_records(ids: list[UUID]) -> list[dict[str, Any]]:
    """Look up records by id, in the order given, as the API sends them (see RecordOut)."""
    if not ids:
        return []
    async with sessions.begin() as session:
        records = {record.id: record for record in await RecordRepository(session).get_many(ids)}
    return [
        RecordOut.model_validate(records[i]).model_dump(mode="json") for i in ids if i in records
    ]


async def to_dict(message: Any, state: Mapping[str, Any]) -> dict[str, Any]:
    """A message as the API sends it, with the photos and records filed under it in `state`.
    A chat from before an answer had either has no entry for it, hence the defaults."""
    ids = state.get("photo_ids", {}).get(message.id, [])
    photos = rag.get_photos(ids)
    return {
        "role": "user" if isinstance(message, HumanMessage) else "assistant",
        "content": message.content,
        "photos": [photos[i] for i in ids if i in photos],
        "records": await get_records(state.get("record_ids", {}).get(message.id, [])),
        # Only final answers have one (see coordinator_agent); feedback is scored against it.
        "trace_id": message.additional_kwargs.get("trace_id"),
    }


# The chats being named right now. asyncio keeps only a weak reference to a task, so one that
# nothing else holds could be garbage-collected before it finishes.
naming: set[asyncio.Task[str | None]] = set()


async def start_naming(
    graph: CompiledStateGraph[Any], chat_id: Any, content: str
) -> asyncio.Task[str | None] | None:
    """On a chat's first message, start naming the chat from it (see titles.py) and return the
    task, whose result is the name or None. Returns None for any later message.

    The task runs alongside the turn, so the answer doesn't wait for it. Call this before the
    turn starts: the turn saves the message, after which it no longer looks like the first, and
    a task started inside tracing.chat_turn would join the answer's trace.
    """
    state = (await graph.aget_state(thread(chat_id))).values
    if state.get("messages"):
        return None
    task = asyncio.create_task(titles.name_chat(chat_id, content))
    naming.add(task)
    task.add_done_callback(naming.discard)
    return task


async def send_message(
    graph: CompiledStateGraph[Any], chat_id: Any, content: str, photo_ids: list[int] | None = None
) -> dict[str, Any]:
    """Run one turn. The checkpointer loads the chat's earlier messages and saves the new ones."""
    # Not waited for: the reply has nowhere to put the name, and name_chat saves it itself.
    await start_naming(graph, chat_id, content)
    with tracing.chat_turn(settings, chat_id, content) as turn:
        state = await graph.ainvoke(new_turn(content, photo_ids), run_config(chat_id, turn))
        reply = await to_dict(state["messages"][-1], state)
        turn.set_output(reply["content"])
    return reply


# What the UI shows while each tool runs.
TOOL_LABELS = {
    "list_tasks": "Listing tasks",
    "create_task": "Creating a task",
    "complete_task": "Completing a task",
    "list_records": "Listing records",
    "create_record": "Creating a record",
    "update_record": "Updating a record",
    "search_photos": "Searching photos",
}


async def to_events(node: str, changes: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
    """Turn one node's update (what the node returned) into events for the UI."""
    if node == "coordinator_agent":
        coordinator = changes["coordinator_agent"]
        if coordinator.get("final_answer"):
            answer = await to_dict(changes["messages"][-1], changes)
            yield {"type": "final_answer", "message": answer}
        else:
            agent = coordinator["next_agent"].replace("_", " ")  # "tasks_agent" -> "tasks agent"
            yield {"type": "step", "text": f"Asking the {agent}: {coordinator['task']}"}
    elif node in ("tasks_agent", "records_agent", "photos_agent"):
        # Empty once the agent has answered: its answer goes to the coordinator, not the UI.
        for call in changes["messages"][-1].tool_calls:
            text = TOOL_LABELS[call["name"]]
            if "query" in call["args"]:  # search_photos: show what it's looking for
                text += f": *{call['args']['query']}*"
            yield {"type": "step", "text": text}
    # Tool nodes send nothing: the agent's next step says what happened.


async def stream_message(
    graph: CompiledStateGraph[Any], chat_id: Any, content: str, photo_ids: list[int] | None = None
) -> AsyncIterator[dict[str, Any]]:
    """Run one turn like send_message, but yield events as each node finishes.

    stream_mode="updates" gives {node_name: what_that_node_returned} after every step.

    A chat's first turn ends with one more event, `title`, once the chat has been named.
    """
    naming_task = await start_naming(graph, chat_id, content)
    with tracing.chat_turn(settings, chat_id, content) as turn:
        async for update in graph.astream(
            new_turn(content, photo_ids), run_config(chat_id, turn), stream_mode="updates"
        ):
            for node, changes in update.items():
                async for event in to_events(node, changes):
                    if event["type"] == "final_answer":
                        turn.set_output(event["message"]["content"])
                    yield event
    # The name is nearly always ready by now, since the agents take far longer than naming does.
    # shield: if the client hangs up while we wait, naming carries on and the name is still saved.
    if naming_task is not None and (title := await asyncio.shield(naming_task)):
        yield {"type": "title", "title": title}


async def delete_messages(graph: CompiledStateGraph[Any], chat_id: Any) -> None:
    """Forget the chat: drop everything the checkpointer saved under its thread id."""
    if isinstance(graph.checkpointer, BaseCheckpointSaver):
        await graph.checkpointer.adelete_thread(str(chat_id))


async def get_messages(graph: CompiledStateGraph[Any], chat_id: Any) -> list[dict[str, Any]]:
    """The chat as the user saw it: their messages and the final answers, without the other
    agents' tool calls and answers."""
    state = (await graph.aget_state(thread(chat_id))).values
    photo_ids = state.get("photo_ids", {})  # a new chat has no saved state yet
    return [
        await to_dict(message, state)
        for message in state.get("messages", [])
        # Every final answer has an entry in photo_ids, even when it cites no photos. So does a
        # user message that had photos attached.
        if isinstance(message, HumanMessage) or message.id in photo_ids
    ]
