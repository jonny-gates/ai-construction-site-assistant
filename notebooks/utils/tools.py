import os

import dotenv
import httpx
from langchain_core.tools import tool

dotenv.load_dotenv(dotenv.find_dotenv(usecwd=True))

# .env's API_BASE_URL uses the Docker name "api"; from the notebook the API is on localhost.
API_URL = f"http://localhost:{os.getenv('API_PORT', '8000')}"
api = httpx.Client(base_url=API_URL, timeout=10)


def describe(task: dict) -> str:
    status = "done" if task["completed"] else "open"
    due = f", due {task['due_at']}" if task["due_at"] else ""
    return f"Task {task['id']} ({status}{due}): {task['description']}"


@tool(parse_docstring=True)
def create_task(description: str, due_at: str | None = None) -> str:
    """Add a task to the to-do list. Returns the new task, including the ID needed to complete it.

    Args:
        description: What needs doing, in plain English, e.g. "Order rebar for the level 3 slab".
        due_at: When it's due, as an ISO 8601 date and time with timezone, e.g.
            "2026-12-01T09:00:00Z". Leave it out if no deadline was given.
    """
    r = api.post("/tasks", json={"description": description, "due_at": due_at})
    if r.status_code == 422:
        return f"Couldn't create the task: {r.json()['detail']}"
    r.raise_for_status()
    return "Created " + describe(r.json())


@tool(parse_docstring=True)
def complete_task(task_id: str) -> str:
    """Mark a task as done.

    Args:
        task_id: The task's ID, as returned by create_task.
    """
    r = api.patch(f"/tasks/{task_id}", json={"completed": True})
    if r.status_code == 404:
        return f"There's no task with ID {task_id}."
    if r.status_code == 422:
        return f"{task_id!r} isn't a valid task ID."
    r.raise_for_status()
    return "Completed " + describe(r.json())

@tool(parse_docstring=True)
def list_tasks() -> str:
    """List all tasks."""
    r = api.get("/tasks")
    r.raise_for_status()
    tasks = r.json()
    if not tasks:
        return "No tasks found."
    return "\n".join(describe(task) for task in tasks)


task_tools = [create_task, complete_task, list_tasks]