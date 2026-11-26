import json
import os
from typing import Any, Literal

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


# Mirrors RecordType in api/src/site_api/db/models.py. A Literal puts the allowed values in the
# tool schema, so the model picks from the list instead of guessing.
RecordType = Literal[
    "progress", "delay", "safety", "people_hours", "equipment", "materials", "note"
]


def describe_record(record: dict) -> str:
    text = (
        f"Record {record['id']} ({record['date']}, {record['type']}): "
        f"{record['short_description']}"
    )
    if record["description"]:
        text += f"\n  Details: {record['description']}"
    if record["meta_data"]:
        text += f"\n  Data: {json.dumps(record['meta_data'])}"
    return text


@tool(parse_docstring=True)
def create_record(
    type: RecordType,
    short_description: str,
    description: str | None = None,
    date: str | None = None,
    meta_data: dict[str, Any] | None = None,
) -> str:
    """Log something that happened on site. Returns the new record, including its ID.

    Args:
        type: What kind of entry it is: "progress" (work done), "delay" (work held up),
            "safety" (an incident, near miss or observation), "people_hours" (who worked and
            for how long), "equipment" (plant and machinery), "materials" (deliveries or
            usage) or "note" (anything else).
        short_description: A one-line summary under 200 characters, e.g. "Poured level 2 slab".
        description: Fuller details, if the user gave any.
        date: The day it happened, as YYYY-MM-DD. Leave it out if it happened today.
        meta_data: Structured details as a JSON object with whatever keys fit, e.g.
            {"quantity": 42.5, "unit": "m3"} for progress, {"trade": "groundworks",
            "people": 6, "hours": 48} for people_hours, or {"hours_lost": 3, "cause": "rain"}
            for a delay. Only include values the user actually stated.
    """
    fields = {
        "type": type,
        "short_description": short_description,
        "description": description,
        "date": date,
        "meta_data": meta_data,
    }
    # Leave out what wasn't given so the API's defaults apply (date: today, meta_data: {}).
    r = api.post("/records", json={k: v for k, v in fields.items() if v is not None})
    if r.status_code == 422:
        return f"Couldn't create the record: {r.json()['detail']}"
    r.raise_for_status()
    return "Created " + describe_record(r.json())


@tool(parse_docstring=True)
def list_records() -> str:
    """List every site record, newest first."""
    r = api.get("/records")
    r.raise_for_status()
    records = r.json()
    if not records:
        return "No records found."
    return "\n".join(describe_record(record) for record in records)


@tool(parse_docstring=True)
def update_record(
    record_id: str,
    type: RecordType | None = None,
    short_description: str | None = None,
    description: str | None = None,
    date: str | None = None,
    meta_data: dict[str, Any] | None = None,
) -> str:
    """Correct a site record. Only the fields you pass are changed.

    Args:
        record_id: The record's ID, as returned by create_record or list_records.
        type: The new type, from the same list as create_record.
        short_description: The new one-line summary.
        description: The new details. Pass an empty string to remove them.
        date: The new day it happened, as YYYY-MM-DD.
        meta_data: The new structured details. This replaces the old ones entirely, so
            include any existing keys you want to keep.
    """
    fields = {
        "type": type,
        "short_description": short_description,
        "description": description,
        "date": date,
        "meta_data": meta_data,
    }
    changes = {k: v for k, v in fields.items() if v is not None}
    if changes.get("description") == "":
        changes["description"] = None  # the API clears the description when sent null
    if not changes:
        return "Nothing to change: pass at least one field to update."
    r = api.patch(f"/records/{record_id}", json=changes)
    if r.status_code == 404:
        return f"There's no record with ID {record_id}."
    if r.status_code == 422:
        return f"Couldn't update the record: {r.json()['detail']}"
    r.raise_for_status()
    return "Updated " + describe_record(r.json())


record_tools = [create_record, list_records, update_record]