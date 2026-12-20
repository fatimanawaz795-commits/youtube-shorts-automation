"""Optimization task record.

Each SEO issue becomes a task with a stable ID. A task is closed in one of three
ways, and all are recorded with a date:
  * you mark it done after applying the change in YouTube Studio (`tasks done`),
  * you dismiss it (`tasks dismiss`), or
  * the tool notices the problem no longer exists on the next run (`detected`).
The tool never applies changes itself.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

ACTIONABLE = {"high", "medium"}


def task_id(video_id: str, code: str) -> str:
    return hashlib.sha1(f"{video_id}|{code}".encode()).hexdigest()[:8]


def sync_tasks(state: dict[str, Any], seo: dict[str, Any], today: date) -> dict[str, list[dict[str, Any]]]:
    """Create tasks for new issues; close tasks whose issue has disappeared. Returns what changed."""
    tasks = state["tasks"]
    created: list[dict[str, Any]] = []
    auto_closed: list[dict[str, Any]] = []
    seen: set[str] = set()

    for video in seo["videos"]:
        for issue in video["issues"]:
            if issue["severity"] not in ACTIONABLE:
                continue
            tid = task_id(video["video_id"], issue["code"])
            seen.add(tid)
            existing = tasks.get(tid)
            if existing is None:
                tasks[tid] = {
                    "id": tid,
                    "video_id": video["video_id"],
                    "video_title": video["title"],
                    "code": issue["code"],
                    "severity": issue["severity"],
                    "problem": issue["message"],
                    "fix": issue["fix"],
                    "status": "open",
                    "created": today.isoformat(),
                    "closed": None,
                    "closed_by": None,
                    "note": "",
                }
                created.append(tasks[tid])
            elif existing["status"] == "done" and existing.get("closed_by") == "detected":
                # The problem came back after we saw it fixed.
                existing.update(status="open", closed=None, closed_by=None, problem=issue["message"])
                created.append(existing)
            else:
                existing["problem"] = issue["message"]
                existing["video_title"] = video["title"]

    video_ids = {v["video_id"] for v in seo["videos"]}
    for tid, task in tasks.items():
        if task["status"] == "open" and tid not in seen and task["video_id"] in video_ids:
            task.update(status="done", closed=today.isoformat(), closed_by="detected")
            auto_closed.append(task)
    return {"created": created, "auto_closed": auto_closed}


def close_task(state: dict[str, Any], tid: str, status: str, today: date, note: str = "") -> dict[str, Any]:
    if status not in {"done", "dismissed"}:
        raise ValueError("status must be 'done' or 'dismissed'")
    task = state["tasks"].get(tid)
    if task is None:
        raise KeyError(f"No task with id {tid!r}. Run `python -m channel_manager tasks list`.")
    task.update(status=status, closed=today.isoformat(), closed_by="owner", note=note)
    return task


def open_tasks(state: dict[str, Any]) -> list[dict[str, Any]]:
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(
        (t for t in state["tasks"].values() if t["status"] == "open"),
        key=lambda t: (order.get(t["severity"], 3), t["created"]),
    )


def completed_tasks(state: dict[str, Any], since: date | None = None) -> list[dict[str, Any]]:
    done = [t for t in state["tasks"].values() if t["status"] in {"done", "dismissed"} and t.get("closed")]
    if since:
        done = [t for t in done if t["closed"] >= since.isoformat()]
    return sorted(done, key=lambda t: t["closed"], reverse=True)
