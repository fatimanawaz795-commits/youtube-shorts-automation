"""Synthetic data source for previewing the dashboard and for tests.

Everything it returns is fake and labelled as demo data. It implements the same
read methods as api.YouTubeSource, so the rest of the code cannot tell the
difference.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone
from typing import Any

TOPICS = [
    "budget meal prep", "5 minute dinner", "cheap lunch ideas", "air fryer recipes", "healthy snacks",
    "one pan pasta", "easy breakfast", "grocery savings", "high protein meals", "student cooking",
]


class DemoSource:
    is_demo = True

    def __init__(self, today: date | None = None, seed: int = 7, extra_videos: int = 0) -> None:
        self.today = today or date.today()
        self.rng = random.Random(seed)
        self._videos = self._build_videos(42 + extra_videos)
        self._subs = 612

    # ---- construction ----------------------------------------------------------------------

    def _build_videos(self, count: int) -> list[dict[str, Any]]:
        videos = []
        for i in range(count):
            age = (count - i) * 3 + self.rng.randint(0, 2)
            topic = TOPICS[i % len(TOPICS)]
            published = datetime.combine(self.today - timedelta(days=age), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=13 + i % 5)
            views = int(max(40, self.rng.lognormvariate(6.4, 1.0) * (1.4 if age < 40 else 1)))
            video = {
                "id": f"demo{i:07d}",
                "title": f"{topic.title()}: Tip {i + 1} That Saves Time",
                "description": f"Easy {topic} you can make this week without overspending. Save this for your next grocery run and follow for more.\n#{topic.split()[0]} #cooking #shorts #food",
                "tags": [topic, "cooking", "shorts"],
                "published_at": published.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "category_id": "26",
                "duration_seconds": self.rng.randint(22, 58),
                "is_short": True,
                "privacy": "public",
                "upload_status": "processed",
                "rejection_reason": "",
                "failure_reason": "",
                "made_for_kids": False,
                "region_blocked": [],
                "region_allowed": [],
                "views": views,
                "likes": int(views * self.rng.uniform(0.02, 0.08)),
                "comments": int(views * self.rng.uniform(0.001, 0.01)),
            }
            videos.append(video)
        # Deliberate weaknesses so SEO checks and policy checks have something to find.
        videos[3].update(title="food", description="", tags=[])
        videos[8].update(title="THIS IS THE BEST RECIPE EVER!!!!!", description="#a #b #c #d #e #f #g #h #i #j #k #l #m #n #o #p #q")
        videos[11]["title"] = videos[12]["title"] = "Easy Breakfast Tip That Saves Money"
        videos[15].update(region_blocked=["DE", "FR"])
        videos[20].update(upload_status="rejected", rejection_reason="copyright", privacy="private")
        videos[25]["privacy"] = "unlisted"
        videos[30]["views"] = 12
        videos[33].update(description="Short.", title="Quick tip", tags=["tip"])
        videos.append({**videos[0], "id": "demolong0001", "title": "Full Meal Prep Walkthrough (long form)", "duration_seconds": 640,
                       "is_short": False, "views": 1800, "likes": 90, "comments": 12,
                       "published_at": (datetime.now(timezone.utc) - timedelta(days=50)).strftime("%Y-%m-%dT%H:%M:%SZ")})
        return list(reversed(videos))  # newest first, like the uploads playlist

    # ---- source interface ------------------------------------------------------------------

    def channel(self) -> dict[str, Any]:
        return {
            "id": "UCdemo000000000000000000",
            "title": "Demo Kitchen Shorts",
            "created": (self.today - timedelta(days=200)).isoformat(),
            "uploads_playlist": "UUdemo000000000000000000",
            "subscribers": self._subs,
            "subscribers_hidden": False,
            "views": sum(v["views"] for v in self._videos),
            "video_count": len(self._videos),
        }

    def videos(self, uploads_playlist: str, limit: int | None = None) -> list[dict[str, Any]]:
        items = [dict(v) for v in self._videos]
        return items[:limit] if limit else items

    def analytics_daily(self, start: date, end: date) -> list[dict[str, Any]]:
        rng = random.Random(11)
        rows = []
        day = start
        span = max(1, (end - start).days)
        while day <= end - timedelta(days=2):  # Analytics data lags about two days
            progress = (day - start).days / span
            views = int(max(0, rng.gauss(900 + 1400 * progress, 220)))
            gained = int(views * rng.uniform(0.003, 0.008))
            rows.append({
                "date": day.isoformat(),
                "views": views,
                "minutes": round(views * rng.uniform(0.18, 0.3), 1),
                "subs_gained": gained,
                "subs_lost": int(gained * rng.uniform(0.1, 0.35)),
                "avg_view_duration": round(rng.uniform(14, 22), 1),
            })
            day += timedelta(days=1)
        return rows

    def analytics_by_content_type(self, start: date, end: date) -> dict[str, dict[str, float]]:
        days = max(1, (end - start).days)
        shorts_views = int(days * 1500)
        return {
            "SHORTS": {"views": shorts_views, "minutes": shorts_views * 0.2, "subs_gained": int(days * 4), "subs_lost": int(days)},
            "VIDEO_ON_DEMAND": {"views": int(days * 20), "minutes": days * 55.0, "subs_gained": int(days * 0.2), "subs_lost": 0},
        }

    def video_analytics(self, start: date, end: date) -> dict[str, dict[str, float]]:
        window = (end - start).days
        out: dict[str, dict[str, float]] = {}
        rng = random.Random(window)
        for video in self._videos:
            published = date.fromisoformat(video["published_at"][:10])
            age = (end - published).days
            share = 1.0 if window >= age else max(0.02, window / max(age, 1))
            views = int(video["views"] * share)
            retention = rng.uniform(35, 95) if video["is_short"] else rng.uniform(25, 45)
            out[video["id"]] = {
                "views": views,
                "minutes": views * video["duration_seconds"] * retention / 100 / 60,
                "avg_view_duration": video["duration_seconds"] * retention / 100,
                "avg_view_percentage": round(retention, 1),
                "likes": int(video["likes"] * share),
                "comments": int(video["comments"] * share),
                "shares": int(views * 0.004),
                "subs_gained": int(views * rng.uniform(0.001, 0.012)),
            }
        return out

    def search_terms(self, start: date, end: date, video_id: str | None = None) -> list[dict[str, Any]]:
        if video_id:
            index = int(video_id[4:]) if video_id.startswith("demo") and video_id[4:].isdigit() else 0
            topic = TOPICS[index % len(TOPICS)]
            return [{"term": topic, "views": 40 + index}, {"term": f"{topic} ideas", "views": 12}]
        return [{"term": t, "views": 300 - i * 25} for i, t in enumerate(TOPICS[:8])]

    def trending(self, keywords: list[str], days: int, per_keyword: int = 10) -> list[dict[str, Any]]:
        out = []
        for keyword in keywords:
            videos = [
                {
                    "id": f"trend{keyword[:3]}{i}",
                    "title": f"{keyword.title()} Hack {['Viral', 'Under $5', 'In 10 Minutes'][i % 3]}",
                    "channel": f"Other Creator {i}",
                    "published_at": (datetime.now(timezone.utc) - timedelta(days=i % days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "views": 200_000 - i * 17_000,
                }
                for i in range(per_keyword)
            ]
            out.append({"keyword": keyword, "videos": videos})
        return out
