"""Exercise the real YouTubeSource against a fake Google service.

The responses mirror the documented shapes of the YouTube Data API v3 and the
YouTube Analytics API v2. This proves our parsing and request parameters; it is
NOT a test against live YouTube.
"""

import unittest
from datetime import date
from unittest import mock

from channel_manager.api import YouTubeSource
from channel_manager.collect import collect_snapshot
from channel_manager.config import Settings
from channel_manager.run import analyze
from channel_manager.store import empty_state

TODAY = date(2026, 12, 20)


class Req:
    def __init__(self, response, log, name, params):
        self.response, self.log = response, log
        self.log.append((name, params))

    def execute(self):
        return self.response() if callable(self.response) else self.response


class Resource:
    """Minimal stand-in for a Google API resource: res.method(**params).execute()."""

    def __init__(self, name, handlers, log):
        self.name, self.handlers, self.log = name, handlers, log

    def __getattr__(self, method):
        def call(**params):
            handler = self.handlers[f"{self.name}.{method}"]
            return Req(lambda: handler(**params), self.log, f"{self.name}.{method}", params)

        return call


class FakeService:
    def __init__(self, handlers, log):
        self.handlers, self.log = handlers, log

    def __getattr__(self, name):
        return lambda: Resource(name, self.handlers, self.log)


def item(vid, title, duration, **extra):
    return {
        "id": vid,
        "snippet": {"title": title, "description": f"{title} description text.", "tags": ["cooking"],
                    "publishedAt": "2026-11-20T10:00:00Z", "categoryId": "26"},
        "contentDetails": {"duration": duration, **extra.get("contentDetails", {})},
        "statistics": {"viewCount": "1500", "likeCount": "90", "commentCount": "7"},
        "status": {"privacyStatus": extra.get("privacy", "public"), "uploadStatus": extra.get("upload", "processed"),
                   "madeForKids": False, **extra.get("status", {})},
    }


def make_handlers():
    videos = {
        "s1": item("s1", "Budget Meal Prep Tip", "PT42S"),
        "s2": item("s2", "Rejected clip", "PT30S", upload="rejected", privacy="private", status={"rejectionReason": "copyright"}),
        "l1": item("l1", "Long walkthrough", "PT10M20S"),
    }

    def playlist_items(**p):
        assert p["playlistId"] == "UPLOADS" and p["maxResults"] == 50
        if p.get("pageToken") is None:
            return {"items": [{"contentDetails": {"videoId": "s1"}}, {"contentDetails": {"videoId": "s2"}}], "nextPageToken": "p2"}
        return {"items": [{"contentDetails": {"videoId": "l1"}}]}

    def videos_list(**p):
        assert "id" in p, "videos().list must use id= for lookups"
        return {"items": [videos[i] for i in p["id"].split(",") if i in videos]}

    def analytics(**p):
        dims = p.get("dimensions")
        assert p["ids"] == "channel==MINE"
        if dims == "day":
            return {"rows": [["2026-12-18", 500, 120.5, 3, 1, 14.2], ["2026-12-17", 450, 100.0, 2, 0, 13.0]]}
        if dims == "creatorContentType":
            return {"rows": [["SHORTS", 9000, 1800.0, 40, 5], ["VIDEO_ON_DEMAND", 300, 900.0, 2, 0]]}
        if dims == "video":
            assert p["sort"] == "-views" and p["maxResults"] == 200
            return {"rows": [["s1", 1200, 300.0, 18.0, 61.5, 80, 6, 11, 9]]}
        if dims == "insightTrafficSourceDetail":
            assert "insightTrafficSourceType==YT_SEARCH" in p["filters"]
            return {"rows": [["Budget Meal Prep", 25], ["easy dinner", 10]]}
        raise AssertionError(f"unexpected analytics query {p}")

    def search(**p):
        assert p["type"] == "video" and p["videoDuration"] == "short" and p["order"] == "viewCount"
        return {"items": [{"id": {"videoId": "t1"}, "snippet": {"title": "Trending Meal Prep Hack", "channelTitle": "Other", "publishedAt": "2026-12-18T00:00:00Z"}},
                          {"id": {"videoId": "t2"}, "snippet": {"title": "Meal Prep Hack Two", "channelTitle": "Other2", "publishedAt": "2026-12-19T00:00:00Z"}}]}

    def trend_videos(**p):
        return {"items": [{"id": "t1", "statistics": {"viewCount": "50000"}}, {"id": "t2", "statistics": {"viewCount": "7000"}}]}

    def videos_dispatch(**p):
        return trend_videos(**p) if p.get("part") == "statistics" else videos_list(**p)

    return {
        "channels.list": lambda **p: {"items": [{"id": "UCx", "snippet": {"title": "My Channel", "publishedAt": "2026-06-01T00:00:00Z"},
                                                 "contentDetails": {"relatedPlaylists": {"uploads": "UPLOADS"}},
                                                 "statistics": {"subscriberCount": "640", "viewCount": "20000", "videoCount": "3", "hiddenSubscriberCount": False}}]},
        "playlistItems.list": playlist_items,
        "videos.list": videos_dispatch,
        "search.list": search,
        "reports.query": analytics,
    }


def build_source(log):
    handlers = make_handlers()

    def fake_build(api, version, **kwargs):
        assert kwargs.get("cache_discovery") is False
        return FakeService(handlers, log)

    with mock.patch("googleapiclient.discovery.build", side_effect=fake_build):
        return YouTubeSource(Settings(niche_keywords=("meal prep",)), credentials=object())


class LiveClientTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.source = build_source(self.log)

    def test_channel_and_videos_are_parsed(self):
        channel = self.source.channel()
        self.assertEqual((channel["title"], channel["subscribers"], channel["created"]), ("My Channel", 640, "2026-06-01"))
        videos = {v["id"]: v for v in self.source.videos(channel["uploads_playlist"])}
        self.assertEqual(set(videos), {"s1", "s2", "l1"})  # pagination followed
        self.assertTrue(videos["s1"]["is_short"] and not videos["l1"]["is_short"])
        self.assertEqual(videos["l1"]["duration_seconds"], 620)
        self.assertEqual((videos["s2"]["upload_status"], videos["s2"]["rejection_reason"]), ("rejected", "copyright"))

    def test_analytics_parsing(self):
        daily = self.source.analytics_daily(date(2026, 12, 1), TODAY)
        self.assertEqual(daily[0], {"date": "2026-12-18", "views": 500, "minutes": 120.5, "subs_gained": 3, "subs_lost": 1, "avg_view_duration": 14.2})
        types = self.source.analytics_by_content_type(date(2026, 9, 1), TODAY)
        self.assertEqual(types["SHORTS"]["views"], 9000)
        perf = self.source.video_analytics(date(2026, 6, 1), TODAY)
        self.assertEqual(perf["s1"]["avg_view_percentage"], 61.5)
        terms = self.source.search_terms(date(2026, 11, 1), TODAY)
        self.assertEqual(terms[0], {"term": "budget meal prep", "views": 25})

    def test_per_video_search_terms_filter(self):
        self.source.search_terms(date(2026, 11, 1), TODAY, "s1")
        params = [p for name, p in self.log if name == "reports.query"][-1]
        self.assertEqual(params["filters"], "insightTrafficSourceType==YT_SEARCH;video==s1")

    def test_full_pipeline_on_live_shaped_data(self):
        settings = Settings(niche_keywords=("meal prep",))
        snapshot = collect_snapshot(self.source, settings, TODAY)
        analysis = analyze(snapshot, empty_state(), settings, TODAY)
        self.assertEqual(analysis["channel"]["subscribers"], 640)
        self.assertFalse(analysis["demo"])
        self.assertTrue(analysis["trends"]["topics"])
        policy = {p["code"] for p in analysis["policy"]}
        self.assertIn("upload_rejected", policy)
        full = analysis["monetization"]["tiers"]["full"]["requirements"]
        self.assertEqual(full["shorts_views"]["value"], 9000)
        self.assertEqual(full["watch_hours"]["value"], 15.0)  # 900 min of long-form only

    def test_only_read_endpoints_are_ever_called(self):
        collect_snapshot(self.source, Settings(niche_keywords=("meal prep",)), TODAY)
        called = {name for name, _ in self.log}
        allowed = {"channels.list", "playlistItems.list", "videos.list", "search.list", "reports.query"}
        self.assertTrue(called <= allowed, called - allowed)
        self.assertTrue(all(name.endswith((".list", ".query")) for name in called))

    def test_trend_quota_is_bounded(self):
        collect_snapshot(self.source, Settings(niche_keywords=("a", "b", "c", "d", "e", "f"), trend_keywords_max=2), TODAY)
        searches = [1 for name, _ in self.log if name == "search.list"]
        self.assertEqual(len(searches), 2)  # 100 quota units each, capped by trend_keywords_max


if __name__ == "__main__":
    unittest.main()
