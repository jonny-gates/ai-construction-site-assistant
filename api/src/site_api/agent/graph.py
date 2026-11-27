"""The chat agent as a LangGraph graph, ported from notebooks/Coordinator-Agent.ipynb.

    START -> coordinator_agent -> (Plan)          -> tasks_agent | records_agent | photos_agent
                               -> (FinalResponse) -> END

    tasks_agent -> (tool calls)         -> tasks_agent_tool_node -> tasks_agent -> ...
                -> (FinalAgentResponse) -> coordinator_agent
    (records_agent and photos_agent are wired the same way)

main.py compiles `workflow` with a Postgres checkpointer, so each chat's state (its messages and
the photos each answer cites) is saved under the chat's id, which LangGraph calls the thread id.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode

from site_api import rag
from site_api.agent.agents import coordinator_agent, photos_agent, records_agent, tasks_agent
from site_api.agent.state import State
from site_api.agent.tools import photo_tools, record_tools, task_tools
from site_api.config import get_settings
from site_api.llm import tracing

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


def new_turn(content: str) -> dict[str, Any]:
    """The graph's input for one turn: the user's message, a coordinator starting afresh, and no
    photos found yet. Without the resets, the checkpointer would carry the coordinator's step
    count and plan, and the last turn's photos, over from the chat's last turn."""
    return {"messages": [HumanMessage(content)], "coordinator_agent": {}, "found_photo_ids": []}


def to_dict(message: Any, photo_ids: dict[str, list[int]]) -> dict[str, Any]:
    ids = photo_ids.get(message.id, [])
    photos = rag.get_photos(ids)
    return {
        "role": "user" if isinstance(message, HumanMessage) else "assistant",
        "content": message.content,
        "photos": [photos[i] for i in ids if i in photos],
        # Only final answers have one (see coordinator_agent); feedback is scored against it.
        "trace_id": message.additional_kwargs.get("trace_id"),
    }


async def send_message(
    graph: CompiledStateGraph[Any], chat_id: Any, content: str
) -> dict[str, Any]:
    """Run one turn. The checkpointer loads the chat's earlier messages and saves the new ones."""
    with tracing.chat_turn(settings, chat_id, content) as turn:
        state = await graph.ainvoke(new_turn(content), run_config(chat_id, turn))
        reply = to_dict(state["messages"][-1], state["photo_ids"])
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


def to_events(node: str, changes: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Turn one node's update (what the node returned) into events for the UI."""
    if node == "coordinator_agent":
        coordinator = changes["coordinator_agent"]
        if coordinator.get("final_answer"):
            answer = to_dict(changes["messages"][-1], changes["photo_ids"])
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
    graph: CompiledStateGraph[Any], chat_id: Any, content: str
) -> AsyncIterator[dict[str, Any]]:
    """Run one turn like send_message, but yield events as each node finishes.

    stream_mode="updates" gives {node_name: what_that_node_returned} after every step.
    """
    with tracing.chat_turn(settings, chat_id, content) as turn:
        async for update in graph.astream(
            new_turn(content), run_config(chat_id, turn), stream_mode="updates"
        ):
            for node, changes in update.items():
                for event in to_events(node, changes):
                    if event["type"] == "final_answer":
                        turn.set_output(event["message"]["content"])
                    yield event


async def get_messages(graph: CompiledStateGraph[Any], chat_id: Any) -> list[dict[str, Any]]:
    """The chat as the user saw it: their messages and the final answers, without the other
    agents' tool calls and answers."""
    state = (await graph.aget_state(thread(chat_id))).values
    photo_ids = state.get("photo_ids", {})  # a new chat has no saved state yet
    return [
        to_dict(message, photo_ids)
        for message in state.get("messages", [])
        # Every final answer has an entry in photo_ids, even when it cites no photos.
        if isinstance(message, HumanMessage) or message.id in photo_ids
    ]
