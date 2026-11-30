"""The Tasks page: the to-do list, worked by hand.

No AI here: the page reads and writes /tasks directly. Tasks the chat's agent creates or
completes are in the same table, so they show up here the next time the page is drawn.
"""

from __future__ import annotations

import datetime as dt

import streamlit as st

from site_ui.api_client import ApiClient, ApiError, Task

# The headings open tasks are listed under, in this order. Empty ones aren't drawn.
GROUPS = ["Overdue", "Today", "Upcoming", "No due date"]


def due_date(task: Task) -> dt.date | None:
    """The day a task is due, in local time. Only the day is shown, not the time."""
    return task.due_at.astimezone().date() if task.due_at else None


def group_of(task: Task, today: dt.date) -> str:
    """Which of GROUPS an open task belongs under."""
    due = due_date(task)
    if due is None:
        return "No due date"
    if due < today:
        return "Overdue"
    return "Today" if due == today else "Upcoming"


def _add_task(client: ApiClient) -> None:
    """Runs when the form is submitted. A callback, so it finishes before the page is drawn
    again and the sidebar's count already includes the new task."""
    description = st.session_state["new-task"].strip()
    due: dt.date | None = st.session_state["new-task-due"]
    if not description:
        st.toast("Type a task first")
        return
    # A due date is a whole day; the API stores a moment, so use the start of that day.
    due_at = dt.datetime.combine(due, dt.time.min).astimezone() if due else None
    try:
        client.create_task(description, due_at)
    except ApiError as exc:
        st.toast(f"Couldn't add the task: {exc}")


def _set_completed(client: ApiClient, task: Task) -> None:
    """Runs when a task's box is ticked or unticked."""
    try:
        client.set_task_completed(task.id, not task.completed)
    except ApiError as exc:
        st.toast(f"Couldn't update the task: {exc}")


def _render_add_form(client: ApiClient) -> None:
    with st.form("add-task", clear_on_submit=True, border=False):
        description, due, add = st.columns([10, 4, 3], vertical_alignment="bottom")
        description.text_input(
            "New task", key="new-task", placeholder="Chase the scaffold inspection"
        )
        due.date_input("Due date", value=None, key="new-task-due", format="DD/MM/YYYY")
        add.form_submit_button("Add", on_click=_add_task, args=(client,), width="stretch")


def _render_task(client: ApiClient, task: Task, today: dt.date) -> None:
    label = task.description
    due = due_date(task)
    if due is not None:
        colour = "red" if due < today and not task.completed else "gray"
        label += f" :{colour}[· due {due:%a} {due.day} {due:%b}]"
    st.checkbox(
        label,
        value=task.completed,
        # The key includes `completed` so a task changed elsewhere (by the chat's agent, say)
        # gets a fresh box, not this one's remembered state.
        key=f"task-{task.id}-{task.completed}",
        on_change=_set_completed,
        args=(client, task),
    )


def render_tasks_page(client: ApiClient) -> None:
    # The list keeps to the left of the page. The space beside it is for the selected task's
    # detail, when that arrives.
    page, _ = st.columns([3, 2])
    with page:
        st.title("Tasks")
        _render_add_form(client)

        try:
            tasks = client.list_tasks()
        except ApiError as exc:
            st.error(str(exc))
            return
        open_tasks = [task for task in tasks if not task.completed]
        done_tasks = [task for task in tasks if task.completed]

        if not open_tasks:
            st.caption("Nothing outstanding. Add a task above, or ask for one in a chat.")
        # The API lists tasks soonest due first, so each group is already in order.
        today = dt.date.today()
        for heading in GROUPS:
            group = [task for task in open_tasks if group_of(task, today) == heading]
            if group:
                st.subheader(heading, divider="red" if heading == "Overdue" else "gray")
                for task in group:
                    _render_task(client, task, today)

        if done_tasks:
            with st.expander(f"Done ({len(done_tasks)})"):
                for task in done_tasks:
                    _render_task(client, task, today)
