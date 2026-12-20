"""YouTube Partner Program (YPP) progress tracking.

Important limits (shown to the user in every report):
* YouTube Studio -> Earn is the only authoritative eligibility check. The API
  cannot read your Partner Program status.
* "Valid public Shorts views" are computed by YouTube and may differ from the
  Analytics API `views` number used here, so progress is an estimate.
* Watch hours for the 4,000 / 3,000-hour paths exclude Shorts-feed watch time,
  so only long-form and live watch time is counted for that path.
* Nothing here predicts or guarantees approval.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .config import Settings

DISCLAIMER = (
    "Estimate from YouTube Analytics. Your official status is in YouTube Studio > Earn. "
    "Approval is decided by YouTube after review and is never guaranteed."
)

MANUAL_CHECKS = (
    "2-Step Verification is turned on for your Google account",
    "No active Community Guidelines strikes (Studio > Content > Channel status)",
    "You live in a country/region where the Partner Program is available",
    "Your content follows the channel monetization policies (original, non-reused content)",
    "A linked AdSense account (only when you apply for ad revenue)",
)


def _progress(value: float, target: float) -> float:
    if target <= 0:
        return 100.0
    return max(0.0, min(100.0, value / target * 100))


def _eta_days(remaining: float, per_day: float) -> int | None:
    if remaining <= 0:
        return 0
    if per_day <= 0:
        return None
    return int(-(-remaining // per_day))  # ceiling


def public_uploads_90d(videos: list[dict[str, Any]], today: date) -> int:
    cutoff = (today - timedelta(days=90)).isoformat()
    return sum(1 for v in videos if v.get("privacy") == "public" and v.get("published_at", "")[:10] >= cutoff)


def evaluate(snapshot: dict[str, Any], settings: Settings, today: date) -> dict[str, Any]:
    from .growth import period_compare

    channel = snapshot["channel"]
    ct = snapshot["content_types"]
    shorts_views_90d = int(ct["90d"].get("SHORTS", {}).get("views", 0))
    long_minutes_365 = sum(
        ct["365d"].get(kind, {}).get("minutes", 0.0) for kind in ("VIDEO_ON_DEMAND", "LIVE_STREAM")
    )
    watch_hours_365 = long_minutes_365 / 60
    subscribers = int(channel["subscribers"])
    uploads_90d = public_uploads_90d(snapshot["videos"], today)

    month = period_compare(snapshot["daily"], today, 28)
    subs_per_day = max(0.0, month["current"]["subs_net"] / 28)
    shorts_28 = int(ct["28d"].get("SHORTS", {}).get("views", 0))
    shorts_per_day = shorts_28 / 28
    long_hours_28 = (
        sum(ct["28d"].get(kind, {}).get("minutes", 0.0) for kind in ("VIDEO_ON_DEMAND", "LIVE_STREAM")) / 60
    )
    hours_per_day = long_hours_28 / 28

    tiers: dict[str, Any] = {}
    for name in ("early", "full"):
        rule = settings.ypp[name]
        subs_ok = subscribers >= rule["subscribers"]
        uploads_ok = uploads_90d >= rule["public_uploads_90d"]
        hours_ok = watch_hours_365 >= rule["watch_hours_365d"]
        shorts_ok = shorts_views_90d >= rule["shorts_views_90d"]
        hours_pct = _progress(watch_hours_365, rule["watch_hours_365d"])
        shorts_pct = _progress(shorts_views_90d, rule["shorts_views_90d"])
        best_path = "shorts_views" if shorts_pct >= hours_pct else "watch_hours"
        # Shorts views are a rolling 90-day window, so the useful question is the sustained daily pace.
        needed_daily_shorts = rule["shorts_views_90d"] / 90
        tiers[name] = {
            "requirements": {
                "subscribers": {
                    "label": "Subscribers",
                    "value": subscribers,
                    "target": rule["subscribers"],
                    "pct": _progress(subscribers, rule["subscribers"]),
                    "met": subs_ok,
                    "eta_days": _eta_days(rule["subscribers"] - subscribers, subs_per_day),
                },
                "public_uploads": {
                    "label": "Public uploads in the last 90 days",
                    "value": uploads_90d,
                    "target": rule["public_uploads_90d"],
                    "pct": _progress(uploads_90d, rule["public_uploads_90d"]),
                    "met": uploads_ok,
                    "eta_days": None,
                },
                "watch_hours": {
                    "label": "Public watch hours, last 12 months (long-form and live only)",
                    "value": round(watch_hours_365, 1),
                    "target": rule["watch_hours_365d"],
                    "pct": hours_pct,
                    "met": hours_ok,
                    "eta_days": _eta_days(rule["watch_hours_365d"] - watch_hours_365, hours_per_day),
                },
                "shorts_views": {
                    "label": "Public Shorts views, last 90 days",
                    "value": shorts_views_90d,
                    "target": rule["shorts_views_90d"],
                    "pct": shorts_pct,
                    "met": shorts_ok,
                    "needed_daily": round(needed_daily_shorts),
                    "current_daily": round(shorts_per_day),
                },
            },
            "best_path": best_path,
            "viewing_requirement_met": hours_ok or shorts_ok,
            "all_measurable_met": subs_ok and uploads_ok and (hours_ok or shorts_ok),
        }

    return {
        "tiers": tiers,
        "paces": {
            "subscribers_per_day": round(subs_per_day, 2),
            "shorts_views_per_day": round(shorts_per_day),
            "long_form_watch_hours_per_day": round(hours_per_day, 2),
        },
        "manual_checks": list(MANUAL_CHECKS),
        "disclaimer": DISCLAIMER,
        "thresholds_verified_on": settings.ypp.get("verified_on", "unknown"),
        "thresholds_sources": settings.ypp.get("sources", []),
        "subscribers_hidden": bool(channel.get("subscribers_hidden")),
    }


def recommendations(status: dict[str, Any], snapshot: dict[str, Any]) -> list[str]:
    """Plain, data-based suggestions. No tactic here involves artificial views, subscribers or engagement."""
    notes: list[str] = []
    full = status["tiers"]["full"]["requirements"]
    early = status["tiers"]["early"]["requirements"]
    paces = status["paces"]

    if status["subscribers_hidden"]:
        notes.append("Your subscriber count is hidden publicly; the number used here may be approximate.")

    if not full["subscribers"]["met"]:
        gap = full["subscribers"]["target"] - full["subscribers"]["value"]
        eta = full["subscribers"]["eta_days"]
        line = f"You need {gap:,} more subscribers for the full tier."
        if eta is not None:
            line += f" At your last-28-day pace ({paces['subscribers_per_day']}/day) that is roughly {eta} days; it can change quickly either way."
        else:
            line += " Your net subscriber growth over the last 28 days was zero or negative, so no estimate is possible."
        notes.append(line)

    # Which of your videos convert viewers into subscribers (data from your own channel).
    shorts = [v for v in snapshot["videos"] if v.get("is_short") and v["perf_life"].get("views", 0) >= 200]
    if shorts:
        ranked = sorted(shorts, key=lambda v: v["perf_life"]["subs_gained"] / v["perf_life"]["views"], reverse=True)
        best = ranked[0]
        rate = best["perf_life"]["subs_gained"] / best["perf_life"]["views"] * 1000
        notes.append(
            f"Your best subscriber converter is \"{best['title']}\" ({rate:.1f} subscribers per 1,000 views). "
            "Study what that video does differently (topic, hook, ending) and apply it to future uploads."
        )

    shorts_req = full["shorts_views"]
    hours_req = full["watch_hours"]
    if not (shorts_req["met"] or hours_req["met"]):
        if shorts_req["pct"] >= hours_req["pct"]:
            notes.append(
                f"Shorts views are your closest viewing path: {shorts_req['value']:,} of {shorts_req['target']:,} "
                f"in 90 days. You would need about {shorts_req['needed_daily']:,} public Shorts views per day sustained; "
                f"you are at about {shorts_req['current_daily']:,}."
            )
        else:
            notes.append(
                f"Long-form watch hours are your closest viewing path: {hours_req['value']:,} of {hours_req['target']:,} hours. "
                "Shorts-feed watch time does not count toward this path."
            )

    uploads = early["public_uploads"]
    if not uploads["met"]:
        notes.append(
            f"Earlier-access tier needs {uploads['target']} public uploads in 90 days; you have {uploads['value']}. "
            "Keep a consistent upload rhythm you can sustain."
        )

    notes.append(
        "Check the manual items in Studio > Earn: 2-Step Verification, no active strikes, a supported country, "
        "and original (non-reused) content."
    )
    notes.append(
        "Only organic growth counts. Bought views, subscribers or engagement, view bots and "
        "sub-for-sub schemes break YouTube's policies, are filtered out of eligibility and can get the channel terminated."
    )
    return notes


def policy_findings(videos: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Issues visible through the API. Copyright claims and strikes are NOT exposed by YouTube's API."""
    found: list[dict[str, str]] = []
    for video in videos:
        base = {"video_id": video["id"], "title": video["title"]}
        if video.get("upload_status") in {"rejected", "failed"}:
            reason = video.get("rejection_reason") or video.get("failure_reason") or "unspecified"
            found.append({**base, "severity": "high", "code": f"upload_{video['upload_status']}",
                          "message": f"YouTube marked this upload {video['upload_status']} (reason: {reason}). Review it in Studio > Content."})
        if video.get("rejection_reason") in {"copyright", "claim"}:
            found.append({**base, "severity": "high", "code": "copyright",
                          "message": "YouTube reports a copyright-related rejection. Open Studio > Content > Copyright for details."})
        if video.get("region_blocked"):
            found.append({**base, "severity": "medium", "code": "region_blocked",
                          "message": f"Blocked in {len(video['region_blocked'])} region(s): {', '.join(video['region_blocked'][:8])}. This can limit views."})
        if video.get("region_allowed"):
            found.append({**base, "severity": "medium", "code": "region_limited",
                          "message": f"Only viewable in {len(video['region_allowed'])} region(s). This limits reach."})
        if video.get("made_for_kids"):
            found.append({**base, "severity": "info", "code": "made_for_kids",
                          "message": "Marked 'made for kids': comments and some features are off and ad personalization is limited. Confirm this is intended."})
        if video.get("upload_status") == "uploaded" and video.get("privacy") == "public" and video.get("duration_seconds", 0) == 0:
            found.append({**base, "severity": "medium", "code": "still_processing",
                          "message": "Still processing or has no duration. Check it plays correctly in Studio."})
    return found
