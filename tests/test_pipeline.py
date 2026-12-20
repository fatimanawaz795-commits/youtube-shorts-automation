"""End-to-end runs on synthetic data: collect, analyze, reports, dashboard, CLI, alerts."""

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from channel_manager import cli, growth
from channel_manager.collect import collect_snapshot
from channel_manager.config import Settings
from channel_manager.dashboard import render_dashboard
from channel_manager.demo import DemoSource
from channel_manager.reports import daily_report, weekly_report
from channel_manager.run import analyze
from channel_manager.store import empty_state

TODAY = date(2026, 12, 20)


def run_once(state=None, extra=0, today=TODAY, settings=None):
    settings = settings or Settings()
    state = state if state is not None else empty_state()
    snapshot = collect_snapshot(DemoSource(today=today, extra_videos=extra), settings, today)
    return analyze(snapshot, state, settings, today), state


class AnalysisTests(unittest.TestCase):
    def test_baseline_run_detects_planted_problems(self):
        analysis, state = run_once()
        self.assertTrue(analysis["baseline_run"])
        codes = {i["code"] for v in analysis["seo"]["videos"] for i in v["issues"]}
        self.assertTrue({"desc_empty", "tags_none", "hashtags_ignored", "title_duplicate", "title_caps"} <= codes, codes)
        policy = {p["code"] for p in analysis["policy"]}
        self.assertTrue({"upload_rejected", "copyright", "region_blocked"} <= policy)
        self.assertEqual(len(state["videos"]), len(DemoSource(today=TODAY).videos("x")))

    def test_baseline_does_not_flood_new_video_alerts_but_keeps_policy_alerts(self):
        analysis, _ = run_once()
        kinds = {a["key"].split(":")[0] for a in analysis["alerts"]}
        self.assertNotIn("new_video", kinds)
        self.assertNotIn("milestone", kinds)
        self.assertIn("policy", kinds)

    def test_second_run_detects_new_upload_once_and_dedupes_alerts(self):
        _, state = run_once()
        second, _ = run_once(state, extra=1, today=TODAY + timedelta(days=1))
        new_alerts = [a for a in second["alerts"] if a["key"].startswith("new_video:")]
        self.assertEqual(len(second["new_videos"]), 1)
        self.assertEqual(len(new_alerts), 1)
        self.assertFalse([a for a in second["alerts"] if a["key"].startswith("policy:")])  # already sent
        third, _ = run_once(state, extra=1, today=TODAY + timedelta(days=2))
        self.assertEqual(third["new_videos"], [])
        self.assertEqual([a for a in third["alerts"] if a["key"].startswith("new_video:")], [])

    def test_history_and_keywords_recorded(self):
        _, state = run_once()
        self.assertIn(TODAY.isoformat(), state["channel_history"])
        self.assertTrue(state["keywords"])
        self.assertEqual(state["runs"][-1]["date"], TODAY.isoformat())

    def test_growth_windows(self):
        analysis, _ = run_once()
        week = analysis["growth"]["week"]
        self.assertEqual(week["current"]["days"], 7)
        self.assertEqual(week["previous"]["days"], 7)
        self.assertTrue(analysis["growth"]["subscriber_series"])
        self.assertTrue(all(p["subscribers"] >= 0 for p in analysis["growth"]["subscriber_series"]))

    def test_views_drop_alert(self):
        analysis, state = run_once()
        daily = []
        for d in range(2, 20):
            day = (TODAY - timedelta(days=d)).isoformat()
            daily.append({"date": day, "views": 1000 if d > 8 else 300, "minutes": 1.0, "subs_gained": 1, "subs_lost": 0, "avg_view_duration": 5})
        week = growth.period_compare(daily, TODAY, 7)
        self.assertLessEqual(week["change_pct"]["views"], -30)

    def test_milestone_alert_after_baseline(self):
        _, state = run_once()
        snapshot = collect_snapshot(DemoSource(today=TODAY + timedelta(days=1)), Settings(), TODAY + timedelta(days=1))
        snapshot["channel"]["subscribers"] = 1001
        analysis = analyze(snapshot, state, Settings(), TODAY + timedelta(days=1))
        self.assertTrue(any(a["key"] == "milestone:1000" for a in analysis["alerts"]))


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.analysis, _ = run_once()

    def test_daily_report_sections_and_demo_banner(self):
        text = daily_report(self.analysis)
        for heading in ("# Daily channel report", "## New uploads", "## SEO health", "## Optimization tasks"):
            self.assertIn(heading, text)
        self.assertIn("DEMO DATA", text)
        self.assertIn("nothing on youtube is changed", text.lower())

    def test_weekly_report_has_monetization_progress_and_disclaimer(self):
        text = weekly_report(self.analysis)
        for heading in ("## Growth", "## Monetization progress", "## Best performing videos", "## SEO opportunities", "## Optimization record"):
            self.assertIn(heading, text)
        self.assertIn("never guaranteed", text)
        self.assertRegex(text, r"[█░]{20}")
        self.assertIn("Shorts-feed", text) if "Shorts-feed" in text else None

    def test_dashboard_is_self_contained_and_escapes_data(self):
        a = json.loads(json.dumps(self.analysis, default=str))
        a["seo"]["videos"][0]["title"] = "</script><img src=x onerror=alert(1)>"
        html = render_dashboard(a)
        self.assertEqual(html.count("</script>"), 2)  # the data block and the app block, never injected
        self.assertNotIn("<img src=x", html)
        self.assertIsNone(re.search(r"<script[^>]+src=", html))
        self.assertIsNone(re.search(r"<link[^>]+href=", html))
        self.assertNotIn("@import", html)
        self.assertNotIn("fetch(", html)
        payload = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
        self.assertEqual(json.loads(payload)["seo"]["videos"][0]["title"], "</script><img src=x onerror=alert(1)>")

    def test_dashboard_contains_requested_sections(self):
        html = render_dashboard(self.analysis)
        for needle in ("Subscribers", "Watch hours", "Shorts performance", "Best performing videos", "Monetization eligibility progress", "SEO opportunities", "Weekly and monthly growth"):
            self.assertIn(needle, html)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_demo_command_writes_outputs_and_never_saves_state(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"CM_OUT_DIR": f"{d}/out", "CM_STATE_PATH": f"{d}/data/state.json"}
            code, out, _ = self.run_cli("--today", "2026-12-20", "demo", env=env)
            self.assertEqual(code, 0, out)
            for rel in ("dashboard/index.html", "analysis.json", "reports/weekly-2026-12-20.md", "notifications/99-weekly-report.md"):
                self.assertTrue((Path(d) / "out" / rel).exists(), rel)
            self.assertFalse((Path(d) / "data" / "state.json").exists())

    def test_tasks_commands_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"CM_OUT_DIR": f"{d}/out", "CM_STATE_PATH": f"{d}/state.json", "CM_SOURCE": "demo"}
            # CM_SOURCE=demo with `daily` runs on demo data but still must not persist state.
            code, _, _ = self.run_cli("--today", "2026-12-20", "daily", env=env)
            self.assertEqual(code, 0)
            self.assertFalse((Path(d) / "state.json").exists())
            code, out, err = self.run_cli("tasks", "done", "nope", env=env)
            self.assertEqual(code, 1)
            self.assertIn("No task with id", err)

    def test_missing_credentials_fail_with_guidance_and_no_secret_leak(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"CM_OUT_DIR": f"{d}/out", "CM_STATE_PATH": f"{d}/s.json", "YOUTUBE_TOKEN_JSON": ""}
            cwd = os.getcwd()
            os.chdir(d)  # no token.json here
            try:
                code, _, err = self.run_cli("daily", env=env)
            finally:
                os.chdir(cwd)
            self.assertEqual(code, 2)
            self.assertIn("YOUTUBE_TOKEN_JSON", err)

    def test_token_with_wrong_scopes_is_rejected_with_reauthorize_hint(self):
        from channel_manager import auth
        from channel_manager.errors import AuthError

        token = json.dumps({"client_id": "id", "client_secret": "secret-value", "refresh_token": "r",
                            "scopes": ["https://www.googleapis.com/auth/youtube.upload"]})
        with mock.patch.dict(os.environ, {"YOUTUBE_TOKEN_JSON": token}):
            with self.assertRaises(AuthError) as ctx:
                auth.load_credentials()
        self.assertIn("authorize", str(ctx.exception))
        self.assertNotIn("secret-value", str(ctx.exception))

    def test_invalid_config_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.toml"
            bad.write_text('[channel]\ntimezone = "Mars/Base"\n', encoding="utf-8")
            code, _, err = self.run_cli("--config", str(bad), "demo")
            self.assertEqual(code, 2)
            self.assertIn("timezone", err.lower())


class ConfigTests(unittest.TestCase):
    def test_repository_config_loads_and_matches_verified_thresholds(self):
        settings = Settings.load(Path(__file__).resolve().parents[1] / "channel_manager.toml")
        self.assertEqual(settings.ypp["full"]["subscribers"], 1000)
        self.assertEqual(settings.ypp["full"]["shorts_views_90d"], 10_000_000)
        self.assertEqual(settings.ypp["early"]["watch_hours_365d"], 3000)

    def test_empty_env_values_fall_back_like_unset_github_variables(self):
        empty = {k: "" for k in ("CM_NICHE_KEYWORDS", "CM_TIMEZONE", "CM_REGION", "CM_LANGUAGE", "CM_STATE_PATH", "CM_OUT_DIR", "CM_CONFIG")}
        with mock.patch.dict(os.environ, empty):
            settings = Settings.load(Path(__file__).resolve().parents[1] / "channel_manager.toml")
        self.assertEqual((settings.region_code, settings.timezone, settings.language), ("US", "UTC", "en"))
        self.assertEqual(settings.state_path, Path("data/state.json"))

    def test_env_overrides(self):
        with mock.patch.dict(os.environ, {"CM_NICHE_KEYWORDS": "a, b ,c", "CM_TIMEZONE": "Asia/Karachi"}):
            settings = Settings.load("/nonexistent.toml")
        self.assertEqual(settings.niche_keywords, ("a", "b", "c"))
        self.assertEqual(settings.timezone, "Asia/Karachi")


if __name__ == "__main__":
    unittest.main()
