"""Gather everything the analysis needs into one JSON-serializable snapshot."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .config import Settings
from .errors import ApiError, QuotaError

log = logging.getLogger("channel_manager")

SEARCH_TERM_VIDEOS = 12  # per-video search-term lookups per run (Analytics API quota is separate and generous)


def collect_snapshot(source: Any, settings: Settings, today: date, *, with_trends: bool = True) -> dict[str, Any]:
    channel = source.channel()
    videos = source.videos(channel["uploads_playlist"])
    start_life = date.fromisoformat(channel["created"])

    daily = source.analytics_daily(max(start_life, today - timedelta(days=130)), today)
    content_types = {
        "28d": source.analytics_by_content_type(today - timedelta(days=28), today),
        "90d": source.analytics_by_content_type(today - timedelta(days=90), today),
        "365d": source.analytics_by_content_type(max(start_life, today - timedelta(days=365)), today),
    }
    perf28 = source.video_analytics(today - timedelta(days=28), today)
    perf_life = source.video_analytics(start_life, today)
    channel_terms = source.search_terms(today - timedelta(days=28), today)

    by_views = sorted(videos, key=lambda v: perf28.get(v["id"], {}).get("views", 0), reverse=True)
    terms_by_video: dict[str, list[dict[str, Any]]] = {}
    for video in by_views[:SEARCH_TERM_VIDEOS]:
        try:
            terms_by_video[video["id"]] = source.search_terms(
                max(start_life, today - timedelta(days=90)), today, video["id"]
            )
        except ApiError as exc:  # one missing report should not abort the whole run
            log.warning("Search terms unavailable for %s: %s", video["id"], exc)

    enriched = []
    for video in videos:
        enriched.append(
            {
                **video,
                "perf28": perf28.get(video["id"], {}),
                "perf_life": perf_life.get(video["id"], {}),
                "search_terms": terms_by_video.get(video["id"], []),
            }
        )

    trends: list[dict[str, Any]] = []
    trend_error = ""
    if with_trends:
        keywords = trend_keywords(settings, enriched, channel_terms)
        if keywords:
            try:
                trends = source.trending(keywords, settings.trend_lookback_days)
            except QuotaError as exc:
                trend_error = str(exc)
                log.warning("Trend lookup skipped: %s", exc)
            except ApiError as exc:
                trend_error = str(exc)
                log.warning("Trend lookup failed: %s", exc)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "channel": channel,
        "videos": enriched,
        "daily": daily,
        "content_types": content_types,
        "channel_search_terms": channel_terms,
        "trends": trends,
        "trend_error": trend_error,
        "demo": bool(getattr(source, "is_demo", False)),
    }


def trend_keywords(settings: Settings, videos: list[dict[str, Any]], channel_terms: list[dict[str, Any]]) -> list[str]:
    """Niche keywords from config, else the channel's own best search terms."""
    chosen: list[str] = list(settings.niche_keywords)
    for item in channel_terms:
        if item["term"] not in chosen:
            chosen.append(item["term"])
    if not chosen:
        from .seo import top_keywords

        chosen = [k for k, _ in top_keywords(videos, limit=settings.trend_keywords_max)]
    return chosen[: settings.trend_keywords_max]
