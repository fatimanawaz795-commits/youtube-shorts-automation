import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from channel_manager import tasks
from channel_manager.errors import ChannelManagerError
from channel_manager.store import empty_state, load_state, save_state

D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)


def seo(*issues, video_id="v1"):
    return {"videos": [{"video_id": video_id, "title": "T", "issues": [
        {"code": c, "severity": s, "message": f"problem {c}", "fix": f"fix {c}"} for c, s in issues]}]}


class StoreTests(unittest.TestCase):
    def test_round_trip_and_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "state.json"
            self.assertEqual(load_state(path), empty_state())
            state = empty_state()
            state["alerts_sent"]["x"] = "2026-12-01"
            save_state(path, state)
            self.assertEqual(load_state(path)["alerts_sent"], {"x": "2026-12-01"})
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_corrupt_state_is_preserved_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ChannelManagerError):
                load_state(path)
            self.assertTrue(path.with_suffix(".json.corrupt").exists())

    def test_wrong_version_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            path.write_text(json.dumps({"version": 99}), encoding="utf-8")
            with self.assertRaises(ChannelManagerError):
                load_state(path)

    def test_old_history_is_trimmed(self):
        with tempfile.TemporaryDirectory() as d:
            state = empty_state()
            for i in range(500):
                state["channel_history"][f"2025-{i:04d}"] = {}
            save_state(Path(d) / "s.json", state)
            self.assertEqual(len(load_state(Path(d) / "s.json")["channel_history"]), 400)


class TaskTests(unittest.TestCase):
    def test_creates_tasks_only_for_actionable_severity_and_is_idempotent(self):
        state = empty_state()
        first = tasks.sync_tasks(state, seo(("desc_empty", "high"), ("tags_none", "low")), D1)
        self.assertEqual([t["code"] for t in first["created"]], ["desc_empty"])
        again = tasks.sync_tasks(state, seo(("desc_empty", "high")), D2)
        self.assertEqual(again["created"], [])
        self.assertEqual(len(state["tasks"]), 1)

    def test_auto_close_when_issue_disappears_and_record_kept(self):
        state = empty_state()
        tasks.sync_tasks(state, seo(("desc_empty", "high")), D1)
        result = tasks.sync_tasks(state, seo(), D2)
        self.assertEqual(len(result["auto_closed"]), 1)
        task = next(iter(state["tasks"].values()))
        self.assertEqual((task["status"], task["closed_by"], task["closed"]), ("done", "detected", "2026-12-02"))
        self.assertEqual(tasks.open_tasks(state), [])
        self.assertEqual(len(tasks.completed_tasks(state)), 1)

    def test_regression_reopens_detected_fix(self):
        state = empty_state()
        tasks.sync_tasks(state, seo(("desc_empty", "high")), D1)
        tasks.sync_tasks(state, seo(), D2)
        result = tasks.sync_tasks(state, seo(("desc_empty", "high")), D3)
        self.assertEqual(len(result["created"]), 1)
        self.assertEqual(len(tasks.open_tasks(state)), 1)

    def test_owner_closed_task_is_not_reopened(self):
        state = empty_state()
        tasks.sync_tasks(state, seo(("desc_empty", "high")), D1)
        tid = next(iter(state["tasks"]))
        tasks.close_task(state, tid, "dismissed", D2, "intentional")
        result = tasks.sync_tasks(state, seo(("desc_empty", "high")), D3)
        self.assertEqual(result["created"], [])
        self.assertEqual(state["tasks"][tid]["status"], "dismissed")
        self.assertEqual(state["tasks"][tid]["note"], "intentional")

    def test_close_unknown_task_and_bad_status(self):
        state = empty_state()
        with self.assertRaises(KeyError):
            tasks.close_task(state, "nope", "done", D1)
        tasks.sync_tasks(state, seo(("desc_empty", "high")), D1)
        with self.assertRaises(ValueError):
            tasks.close_task(state, next(iter(state["tasks"])), "deleted", D1)

    def test_tasks_for_videos_no_longer_listed_are_left_open(self):
        state = empty_state()
        tasks.sync_tasks(state, seo(("desc_empty", "high"), video_id="gone"), D1)
        result = tasks.sync_tasks(state, seo(video_id="other"), D2)
        self.assertEqual(result["auto_closed"], [])


if __name__ == "__main__":
    unittest.main()
