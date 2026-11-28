"""The tools the tasks, records and photos agents can call, ported from notebooks/utils/tools.py.

The notebook reaches tasks and records through the API over HTTP. Here we are the API, so the
tools use the same repositories as the routers.
"""

import datetime as dt
import json
import uuid
from typing import Any

from langchain_core.tools import tool

from site_api import rag
from site_api.config import get_settings
from site_api.db.models import Record, RecordType, Task
from site_api.db.repositories import RecordRepository, TaskRepository
from site_api.db.session import make_engine, make_session_factory

# Tools run inside the graph, not inside a request, so they can't use the request's database
# session. Each tool call opens its own: `sessions.begin()` commits when its block ends.
sessions = make_session_factory(make_engine(get_settings().database_url))


### Tasks


def describe_task(task: Task) -> str:
    status = "done" if task.completed else "open"
    due = f", due {task.due_at.isoformat()}" if task.due_at else ""
    return f"Task {task.id} ({status}{due}): {task.description}"


@tool(parse_docstring=True)
async def create_task(description: str, due_at: dt.datetime | None = None) -> str:
    """Add a task to the to-do list. Returns the new task, including the ID needed to complete it.

    Args:
        description: What needs doing, in plain English, e.g. "Order rebar for the level 3 slab".
        due_at: When it's due, as an ISO 8601 date and time with timezone, e.g.
            "2026-12-01T09:00:00Z". Leave it out if no deadline was given.
    """
    async with sessions.begin() as session:
        task = await TaskRepository(session).create(description, due_at)
        return "Created " + describe_task(task)


@tool(parse_docstring=True)
async def complete_task(task_id: uuid.UUID) -> str:
    """Mark a task as done.

    Args:
        task_id: The task's ID, as returned by create_task or list_tasks.
    """
    async with sessions.begin() as session:
        task = await TaskRepository(session).update(task_id, {"completed": True})
        if task is None:
            return f"There's no task with ID {task_id}."
        return "Completed " + describe_task(task)


@tool
async def list_tasks() -> str:
    """List all tasks: open ones first, soonest due first."""
    async with sessions.begin() as session:
        tasks = await TaskRepository(session).list_all()
        return "\n".join(describe_task(task) for task in tasks) or "No tasks found."


task_tools = [create_task, complete_task, list_tasks]


### Records


def describe_record(record: Record) -> str:
    text = f"Record {record.id} ({record.date}, {record.type}): {record.short_description}"
    if record.description:
        text += f"\n  Details: {record.description}"
    if record.meta_data:
        text += f"\n  Data: {json.dumps(record.meta_data)}"
    if record.photo_ids:
        text += f"\n  Photos: {', '.join(str(photo_id) for photo_id in record.photo_ids)}"
    return text


@tool(parse_docstring=True)
async def create_record(
    type: RecordType,
    short_description: str,
    description: str | None = None,
    date: dt.date | None = None,
    meta_data: dict[str, Any] | None = None,
    photo_ids: list[int] | None = None,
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
        photo_ids: The IDs of the photos the user attached as evidence for this entry, e.g.
            [431, 432]. Leave it out if they attached none.
    """
    async with sessions.begin() as session:
        record = await RecordRepository(session).create(
            date=date or dt.date.today(),
            type=type,
            short_description=short_description,
            description=description,
            meta_data=meta_data,
            photo_ids=photo_ids or (),
        )
        return "Created " + describe_record(record)


@tool
async def list_records() -> str:
    """List every site record, newest first."""
    async with sessions.begin() as session:
        records = await RecordRepository(session).list_all()
        return "\n".join(describe_record(record) for record in records) or "No records found."


@tool(parse_docstring=True)
async def update_record(
    record_id: uuid.UUID,
    type: RecordType | None = None,
    short_description: str | None = None,
    description: str | None = None,
    date: dt.date | None = None,
    meta_data: dict[str, Any] | None = None,
    photo_ids: list[int] | None = None,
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
        photo_ids: The new list of evidence photo IDs. This replaces the old list entirely,
            so include any existing photos you want to keep.
    """
    fields = {
        "type": type,
        "short_description": short_description,
        "description": description,
        "date": date,
        "meta_data": meta_data,
        "photo_ids": photo_ids,
    }
    changes: dict[str, Any] = {name: value for name, value in fields.items() if value is not None}
    if changes.get("description") == "":
        changes["description"] = None  # an empty string means "remove the details"
    if not changes:
        return "Nothing to change: pass at least one field to update."
    async with sessions.begin() as session:
        record = await RecordRepository(session).update(record_id, changes)
        if record is None:
            return f"There's no record with ID {record_id}."
        return "Updated " + describe_record(record)


record_tools = [create_record, list_records, update_record]


### Photos


@tool
def search_photos(query: str) -> str:
    """Search the site photo library for photos matching a plain-English description, e.g.
    'orange drainage pipe laid on sand'. Returns up to 5 photos, best first, each with its ID,
    a relevance score from 0 to 1 and a written description of what it shows."""
    photos = rag.search_photos(query)
    lines = [f"- Photo {p['id']} (relevance {p['relevance']}): {p['description']}" for p in photos]
    return "\n".join(lines) or "No photos matched."


photo_tools = [search_photos]
