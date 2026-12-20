"""Growth numbers derived from the snapshot's daily analytics."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def _window(daily: list[dict[str, Any]], end: date, days: int) -> list[dict[str, Any]]:
    start = end - timedelta(days=days - 1)
    return [d for d in daily if start.isoformat() <= d["date"] <= end.isoformat()]


def _sum(rows: list[dict[str, Any]]) -> dict[str, float]:
    return {
        "views": sum(r["views"] for r in rows),
        "watch_hours": sum(r["minutes"] for r in rows) / 60,
        "subs_net": sum(r["subs_gained"] - r["subs_lost"] for r in rows),
        "subs_gained": sum(r["subs_gained"] for r in rows),
        "days": len(rows),
    }


def pct_change(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return (current - previous) / previous * 100


def period_compare(daily: list[dict[str, Any]], end: date, days: int) -> dict[str, Any]:
    """Last `days` days versus the `days` before them."""
    # Analytics data lags by about two days; compare complete windows ending at the last day with data.
    latest = max((date.fromisoformat(d["date"]) for d in daily), default=end)
    anchor = min(end, latest)
    current = _sum(_window(daily, anchor, days))
    previous = _sum(_window(daily, anchor - timedelta(days=days), days))
    return {
        "days": days,
        "ends": anchor.isoformat(),
        "current": current,
        "previous": previous,
        "change_pct": {
            key: pct_change(current[key], previous[key]) for key in ("views", "watch_hours", "subs_net")
        },
        "complete": current["days"] == days and previous["days"] == days,
    }


def subscriber_series(daily: list[dict[str, Any]], current_subscribers: int) -> list[dict[str, Any]]:
    """Cumulative subscriber estimate: work backwards from today's public count using daily net changes."""
    rows = sorted(daily, key=lambda d: d["date"])
    total = current_subscribers
    series = []
    for row in reversed(rows):
        series.append({"date": row["date"], "subscribers": max(0, total), "net": row["subs_gained"] - row["subs_lost"]})
        total -= row["subs_gained"] - row["subs_lost"]
    series.reverse()
    return series


def best_videos(videos: list[dict[str, Any]], limit: int = 10) -> dict[str, list[dict[str, Any]]]:
    public = [v for v in videos if v.get("privacy") == "public"]

    def top(key: Any) -> list[dict[str, Any]]:
        return sorted(public, key=key, reverse=True)[:limit]

    return {
        "by_views_28d": top(lambda v: v["perf28"].get("views", 0)),
        "by_views_lifetime": top(lambda v: v.get("views", 0)),
        "by_subscribers": top(lambda v: v["perf_life"].get("subs_gained", 0)),
        "by_retention": top(lambda v: v["perf28"].get("avg_view_percentage", 0)),
    }


def best_publish_times(videos: list[dict[str, Any]], timezone_name: str) -> dict[str, Any] | None:
    """Which weekdays/hours the top quartile of Shorts were published at (needs 12+ videos)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    shorts = [v for v in videos if v.get("is_short") and v.get("privacy") == "public" and v.get("published_at")]
    if len(shorts) < 12:
        return None
    zone = ZoneInfo(timezone_name)
    ranked = sorted(shorts, key=lambda v: v["perf_life"].get("views", v.get("views", 0)), reverse=True)
    top = ranked[: max(3, len(ranked) // 4)]
    weekdays: dict[str, int] = {}
    hours: dict[int, int] = {}
    for video in top:
        stamp = datetime.fromisoformat(video["published_at"].replace("Z", "+00:00")).astimezone(zone)
        weekdays[stamp.strftime("%A")] = weekdays.get(stamp.strftime("%A"), 0) + 1
        hours[stamp.hour] = hours.get(stamp.hour, 0) + 1
    return {
        "sample_size": len(top),
        "weekdays": sorted(weekdays.items(), key=lambda kv: -kv[1])[:3],
        "hours": sorted(hours.items(), key=lambda kv: -kv[1])[:3],
        "note": "Correlation only, not proof that timing caused the results.",
    }
