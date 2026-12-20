"""Small JSON state file: history, keyword tracking, task record, alert dedupe.

The file holds private channel analytics. It is git-ignored and, in GitHub
Actions, persisted through the Actions cache rather than committed.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import ChannelManagerError

STATE_VERSION = 1
MAX_RUN_LOG = 90
HISTORY_DAYS = 400


def empty_state() -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "channel_history": {},  # date -> {subscribers, views, video_count}
        "videos": {},  # video_id -> {first_seen, history: {date: {...}}}
        "keywords": {},  # term -> {date: views}
        "tasks": {},  # task_id -> task dict (see tasks.py)
        "alerts_sent": {},  # alert key -> date
        "runs": [],  # recent run summaries
    }


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return empty_state()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        # Keep the unreadable file for inspection instead of silently overwriting history.
        backup = path.with_suffix(path.suffix + ".corrupt")
        os.replace(path, backup)
        raise ChannelManagerError(
            f"State file {path} was not valid JSON and was moved to {backup}. "
            "Restore a previous copy or delete it to start fresh."
        ) from exc
    if not isinstance(state, dict) or state.get("version") != STATE_VERSION:
        raise ChannelManagerError(
            f"State file {path} has an unsupported format (version {state.get('version')!r})."
        )
    base = empty_state()
    base.update(state)
    return base


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _trim(state)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, indent=1, sort_keys=True)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _trim(state: dict[str, Any]) -> None:
    for key in ("channel_history",):
        days = sorted(state[key])
        for stale in days[:-HISTORY_DAYS]:
            del state[key][stale]
    for video in state["videos"].values():
        days = sorted(video.get("history", {}))
        for stale in days[:-HISTORY_DAYS]:
            del video["history"][stale]
    for term, series in state["keywords"].items():
        for stale in sorted(series)[:-HISTORY_DAYS]:
            del series[stale]
    state["runs"] = state["runs"][-MAX_RUN_LOG:]
