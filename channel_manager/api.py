"""Read-only client for the official YouTube Data API v3 and Analytics API v2.

Every method here only reads. Source files are scanned by tests/test_safety.py
to make sure no write endpoint (insert/update/delete/upload) is ever added.
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from .auth import load_credentials
from .config import Settings
from .errors import ApiError, AuthError, QuotaError

_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def parse_duration(value: str) -> int:
    """ISO-8601 duration (PT1M5S) to seconds."""
    match = _DURATION.match(value or "")
    if not match:
        return 0
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def classify_http_error(status: int, reason: str, detail: str = "") -> Exception:
    """Translate an HTTP failure into an actionable error (no secrets in messages)."""
    reason = (reason or "").lower()
    if reason in {"quotaexceeded", "dailylimitexceeded", "ratelimitexceeded"} and status == 403:
        return QuotaError(
            "The YouTube API quota is used up for today (it resets at midnight Pacific time). "
            "Reduce trend_keywords_max in channel_manager.toml or wait for the reset."
        )
    if status == 401 or reason in {"autherror", "invalid_grant", "unauthorized"}:
        return AuthError(
            "YouTube rejected the saved credentials (expired or revoked). If your Google Cloud OAuth app is "
            "still in 'Testing' mode, tokens expire after 7 days: publish the app to 'In production', then "
            "re-run `python -m channel_manager authorize` and update the YOUTUBE_TOKEN_JSON secret."
        )
    if status == 403 and reason in {"insufficientpermissions", "forbidden", "accessnotconfigured"}:
        return AuthError(
            "Access denied. Check that YouTube Data API v3 and YouTube Analytics API are both enabled in your "
            "Google Cloud project and that the token has the read-only YouTube and Analytics scopes."
        )
    return ApiError(f"YouTube API error {status} ({reason or 'unknown'}). {detail}".strip())


def _execute(request: Any, *, retries: int = 3, sleep: Callable[[float], None] = time.sleep) -> Any:
    from googleapiclient.errors import HttpError

    for attempt in range(retries + 1):
        try:
            return request.execute()
        except HttpError as exc:
            status = int(getattr(exc.resp, "status", 0) or 0)
            reason = _error_reason(exc)
            if status in {429, 500, 502, 503, 504} and attempt < retries and reason != "quotaExceeded":
                sleep(2**attempt)
                continue
            raise classify_http_error(status, reason) from None
        except OSError as exc:
            if attempt < retries:
                sleep(2**attempt)
                continue
            raise ApiError(f"Network error talking to YouTube: {type(exc).__name__}") from None
    raise ApiError("Unreachable retry state.")  # pragma: no cover


def _error_reason(exc: Any) -> str:
    """Pull the machine-readable reason (e.g. quotaExceeded) out of a Google API error body."""
    import json

    try:
        body = json.loads(exc.content.decode("utf-8") if isinstance(exc.content, bytes) else exc.content)
        error = body.get("error", {})
        for entry in error.get("errors", []) + error.get("details", []):
            if isinstance(entry, dict) and entry.get("reason"):
                return str(entry["reason"])
        return str(error.get("status", "")).lower() if isinstance(error, dict) else ""
    except (ValueError, AttributeError, TypeError):
        return ""


def _chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


class YouTubeSource:
    """Live data source. DemoSource (demo.py) implements the same methods."""

    is_demo = False

    def __init__(self, settings: Settings, credentials: Any | None = None) -> None:
        from googleapiclient.discovery import build

        self.settings = settings
        creds = credentials or load_credentials()
        self._yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        self._an = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    # ---- Data API -------------------------------------------------------------------------

    def channel(self) -> dict[str, Any]:
        response = _execute(self._yt.channels().list(part="snippet,statistics,contentDetails", mine=True))
        items = response.get("items") or []
        if not items:
            raise ApiError("No YouTube channel found for this Google account. Authorize with the channel owner's account.")
        item = items[0]
        stats = item.get("statistics", {})
        return {
            "id": item["id"],
            "title": item["snippet"]["title"],
            "created": item["snippet"]["publishedAt"][:10],
            "uploads_playlist": item["contentDetails"]["relatedPlaylists"]["uploads"],
            "subscribers": int(stats.get("subscriberCount", 0)),
            "subscribers_hidden": bool(stats.get("hiddenSubscriberCount", False)),
            "views": int(stats.get("viewCount", 0)),
            "video_count": int(stats.get("videoCount", 0)),
        }

    def videos(self, uploads_playlist: str, limit: int | None = None) -> list[dict[str, Any]]:
        ids: list[str] = []
        token = None
        while True:
            page = _execute(
                self._yt.playlistItems().list(
                    part="contentDetails", playlistId=uploads_playlist, maxResults=50, pageToken=token
                )
            )
            ids.extend(i["contentDetails"]["videoId"] for i in page.get("items", []))
            token = page.get("nextPageToken")
            if not token or (limit and len(ids) >= limit):
                break
        ids = ids[:limit] if limit else ids
        out: list[dict[str, Any]] = []
        for batch in _chunks(ids, 50):
            response = _execute(
                self._yt.videos().list(part="snippet,contentDetails,statistics,status", id=",".join(batch))
            )
            for item in response.get("items", []):
                out.append(self._video(item))
        return out

    def _video(self, item: dict[str, Any]) -> dict[str, Any]:
        snippet, status = item.get("snippet", {}), item.get("status", {})
        stats, details = item.get("statistics", {}), item.get("contentDetails", {})
        duration = parse_duration(details.get("duration", ""))
        text = f"{snippet.get('title', '')} {snippet.get('description', '')}".lower()
        return {
            "id": item["id"],
            "title": snippet.get("title", ""),
            "description": snippet.get("description", ""),
            "tags": list(snippet.get("tags", [])),
            "published_at": snippet.get("publishedAt", ""),
            "category_id": snippet.get("categoryId", ""),
            "duration_seconds": duration,
            "is_short": 0 < duration <= self.settings.shorts_max_seconds or "#shorts" in text,
            "privacy": status.get("privacyStatus", ""),
            "upload_status": status.get("uploadStatus", ""),
            "rejection_reason": status.get("rejectionReason", ""),
            "failure_reason": status.get("failureReason", ""),
            "made_for_kids": bool(status.get("madeForKids", False)),
            "region_blocked": list(details.get("regionRestriction", {}).get("blocked", [])),
            "region_allowed": list(details.get("regionRestriction", {}).get("allowed", [])),
            "views": int(stats.get("viewCount", 0)),
            "likes": int(stats.get("likeCount", 0)),
            "comments": int(stats.get("commentCount", 0)),
        }

    def trending(self, keywords: list[str], days: int, per_keyword: int = 10) -> list[dict[str, Any]]:
        """Recent popular short videos per keyword (search.list costs 100 quota units per keyword)."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        results: list[dict[str, Any]] = []
        for keyword in keywords:
            found = _execute(
                self._yt.search().list(
                    part="snippet",
                    q=keyword,
                    type="video",
                    videoDuration="short",
                    order="viewCount",
                    publishedAfter=since,
                    regionCode=self.settings.region_code,
                    relevanceLanguage=self.settings.language,
                    maxResults=per_keyword,
                )
            )
            ids = [i["id"]["videoId"] for i in found.get("items", []) if i.get("id", {}).get("videoId")]
            stats: dict[str, int] = {}
            if ids:
                detail = _execute(self._yt.videos().list(part="statistics", id=",".join(ids)))
                stats = {v["id"]: int(v.get("statistics", {}).get("viewCount", 0)) for v in detail.get("items", [])}
            results.append(
                {
                    "keyword": keyword,
                    "videos": [
                        {
                            "id": i["id"]["videoId"],
                            "title": i["snippet"]["title"],
                            "channel": i["snippet"]["channelTitle"],
                            "published_at": i["snippet"]["publishedAt"],
                            "views": stats.get(i["id"]["videoId"], 0),
                        }
                        for i in found.get("items", [])
                        if i.get("id", {}).get("videoId")
                    ],
                }
            )
        return results

    # ---- Analytics API --------------------------------------------------------------------

    def _report(self, **params: Any) -> list[list[Any]]:
        response = _execute(self._an.reports().query(ids="channel==MINE", **params))
        return response.get("rows") or []

    def analytics_daily(self, start: date, end: date) -> list[dict[str, Any]]:
        rows = self._report(
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            dimensions="day",
            metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost,averageViewDuration",
            sort="day",
        )
        return [
            {
                "date": r[0],
                "views": int(r[1]),
                "minutes": float(r[2]),
                "subs_gained": int(r[3]),
                "subs_lost": int(r[4]),
                "avg_view_duration": float(r[5]),
            }
            for r in rows
        ]

    def analytics_by_content_type(self, start: date, end: date) -> dict[str, dict[str, float]]:
        rows = self._report(
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            dimensions="creatorContentType",
            metrics="views,estimatedMinutesWatched,subscribersGained,subscribersLost",
        )
        return {
            r[0]: {"views": int(r[1]), "minutes": float(r[2]), "subs_gained": int(r[3]), "subs_lost": int(r[4])}
            for r in rows
        }

    def video_analytics(self, start: date, end: date) -> dict[str, dict[str, float]]:
        rows = self._report(
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            dimensions="video",
            metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained",
            sort="-views",
            maxResults=200,
        )
        return {
            r[0]: {
                "views": int(r[1]),
                "minutes": float(r[2]),
                "avg_view_duration": float(r[3]),
                "avg_view_percentage": float(r[4]),
                "likes": int(r[5]),
                "comments": int(r[6]),
                "shares": int(r[7]),
                "subs_gained": int(r[8]),
            }
            for r in rows
        }

    def search_terms(self, start: date, end: date, video_id: str | None = None) -> list[dict[str, Any]]:
        """YouTube-search terms that led viewers to the channel (or one video)."""
        filters = "insightTrafficSourceType==YT_SEARCH"
        if video_id:
            filters += f";video=={video_id}"
        rows = self._report(
            startDate=start.isoformat(),
            endDate=end.isoformat(),
            dimensions="insightTrafficSourceDetail",
            metrics="views",
            filters=filters,
            sort="-views",
            maxResults=25,
        )
        return [{"term": str(r[0]).lower(), "views": int(r[1])} for r in rows]
