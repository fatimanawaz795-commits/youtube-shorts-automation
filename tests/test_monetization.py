import unittest
from datetime import date, timedelta

from channel_manager import monetization
from channel_manager.config import Settings

TODAY = date(2026, 12, 20)


def snapshot(subs=600, shorts_90d=0, long_minutes_365=0.0, uploads=3, daily_net=1, **channel):
    videos = [
        {"id": f"v{i}", "title": f"t{i}", "privacy": "public", "is_short": True,
         "published_at": (TODAY - timedelta(days=10 * i)).isoformat() + "T00:00:00Z",
         "perf_life": {"views": 100, "subs_gained": 1}, "perf28": {}, "upload_status": "processed", "duration_seconds": 30}
        for i in range(uploads)
    ]
    daily = [
        {"date": (TODAY - timedelta(days=d)).isoformat(), "views": 100, "minutes": 10.0, "subs_gained": daily_net, "subs_lost": 0, "avg_view_duration": 10}
        for d in range(2, 130)
    ]
    return {
        "channel": {"subscribers": subs, "subscribers_hidden": False, **channel},
        "videos": videos,
        "daily": daily,
        "content_types": {
            "28d": {"SHORTS": {"views": shorts_90d // 3, "minutes": 0}, "VIDEO_ON_DEMAND": {"views": 0, "minutes": long_minutes_365 / 13}},
            "90d": {"SHORTS": {"views": shorts_90d, "minutes": 0}},
            "365d": {"SHORTS": {"views": 0, "minutes": 999999}, "VIDEO_ON_DEMAND": {"views": 0, "minutes": long_minutes_365}},
        },
    }


class EvaluateTests(unittest.TestCase):
    settings = Settings()

    def test_progress_percentages_and_met_flags(self):
        status = monetization.evaluate(snapshot(subs=600, shorts_90d=1_500_000), self.settings, TODAY)
        early, full = status["tiers"]["early"]["requirements"], status["tiers"]["full"]["requirements"]
        self.assertTrue(early["subscribers"]["met"])
        self.assertFalse(full["subscribers"]["met"])
        self.assertAlmostEqual(full["subscribers"]["pct"], 60.0)
        self.assertAlmostEqual(early["shorts_views"]["pct"], 50.0)
        self.assertAlmostEqual(full["shorts_views"]["pct"], 15.0)
        self.assertTrue(early["public_uploads"]["met"])

    def test_shorts_watch_time_is_excluded_from_watch_hours(self):
        # 365d SHORTS minutes are huge but must not count toward the 4,000/3,000-hour paths.
        status = monetization.evaluate(snapshot(long_minutes_365=60 * 1000), self.settings, TODAY)
        self.assertEqual(status["tiers"]["full"]["requirements"]["watch_hours"]["value"], 1000.0)

    def test_all_measurable_met_needs_one_viewing_path_not_both(self):
        met = monetization.evaluate(snapshot(subs=1200, shorts_90d=10_500_000), self.settings, TODAY)
        self.assertTrue(met["tiers"]["full"]["all_measurable_met"])
        short = monetization.evaluate(snapshot(subs=1200, shorts_90d=100), self.settings, TODAY)
        self.assertFalse(short["tiers"]["full"]["all_measurable_met"])

    def test_upload_requirement_counts_only_recent_public_videos(self):
        status = monetization.evaluate(snapshot(subs=600, uploads=2), self.settings, TODAY)
        self.assertFalse(status["tiers"]["early"]["requirements"]["public_uploads"]["met"])

    def test_eta_for_subscribers_uses_recent_pace(self):
        status = monetization.evaluate(snapshot(subs=900, daily_net=5), self.settings, TODAY)
        req = status["tiers"]["full"]["requirements"]["subscribers"]
        self.assertEqual(req["eta_days"], 20)  # 100 needed / 5 per day
        flat = monetization.evaluate(snapshot(subs=900, daily_net=0), self.settings, TODAY)
        self.assertIsNone(flat["tiers"]["full"]["requirements"]["subscribers"]["eta_days"])

    def test_disclaimer_and_manual_checks_always_present(self):
        status = monetization.evaluate(snapshot(), self.settings, TODAY)
        self.assertIn("never guaranteed", status["disclaimer"])
        self.assertTrue(any("2-Step" in c for c in status["manual_checks"]))
        self.assertEqual(status["thresholds_verified_on"], "2026-12-18")

    def test_recommendations_never_suggest_artificial_growth(self):
        notes = " ".join(monetization.recommendations(monetization.evaluate(snapshot(), self.settings, TODAY), snapshot())).lower()
        self.assertIn("bought views", notes)  # present only as a warning
        self.assertNotIn("guarantee", notes.replace("never guaranteed", ""))

    def test_thresholds_can_be_overridden(self):
        custom = Settings(ypp={**Settings().ypp, "full": {**Settings().ypp["full"], "subscribers": 100}})
        status = monetization.evaluate(snapshot(subs=150), custom, TODAY)
        self.assertTrue(status["tiers"]["full"]["requirements"]["subscribers"]["met"])


class PolicyTests(unittest.TestCase):
    def test_flags_rejected_region_blocked_and_kids(self):
        videos = [
            {"id": "a", "title": "A", "upload_status": "rejected", "rejection_reason": "copyright", "region_blocked": [], "region_allowed": [], "made_for_kids": False, "privacy": "private", "duration_seconds": 30},
            {"id": "b", "title": "B", "upload_status": "processed", "rejection_reason": "", "region_blocked": ["DE"], "region_allowed": [], "made_for_kids": True, "privacy": "public", "duration_seconds": 30},
            {"id": "c", "title": "C", "upload_status": "processed", "rejection_reason": "", "region_blocked": [], "region_allowed": [], "made_for_kids": False, "privacy": "public", "duration_seconds": 30},
        ]
        found = {(f["video_id"], f["code"]) for f in monetization.policy_findings(videos)}
        self.assertEqual(found, {("a", "upload_rejected"), ("a", "copyright"), ("b", "region_blocked"), ("b", "made_for_kids")})


if __name__ == "__main__":
    unittest.main()
