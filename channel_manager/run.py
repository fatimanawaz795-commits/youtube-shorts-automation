"""One analysis pass: snapshot + saved state in, analysis (and updated state) out."""

from __future__ import annotations

from datetime import date
from typing import Any

from . import growth, monetization, tasks as task_mod
from .config import Settings
from .seo import analyze_channel
from .trends import analyze_trends


def analyze(snapshot: dict[str, Any], state: dict[str, Any], settings: Settings, today: date) -> dict[str, Any]:
    baseline = not state["videos"]
    day = today.isoformat()
    channel = snapshot["channel"]

    previous_days = sorted(d for d in state["channel_history"] if d < day)
    previous = state["channel_history"][previous_days[-1]] if previous_days else None

    # On the very first run every video is "unseen"; record them as the baseline instead of calling them new.
    new_videos = [] if baseline else [v for v in snapshot["videos"] if v["id"] not in state["videos"]]
    for video in snapshot["videos"]:
        entry = state["videos"].setdefault(video["id"], {"first_seen": day, "history": {}})
        entry["history"][day] = {
            "views": video["views"],
            "likes": video["likes"],
            "comments": video["comments"],
            "privacy": video["privacy"],
        }
    state["channel_history"][day] = {
        "subscribers": channel["subscribers"],
        "views": channel["views"],
        "video_count": channel["video_count"],
    }
    for item in snapshot["channel_search_terms"]:
        state["keywords"].setdefault(item["term"], {})[day] = item["views"]

    seo = analyze_channel(snapshot, settings, today)
    changes = task_mod.sync_tasks(state, seo, today)
    ypp = monetization.evaluate(snapshot, settings, today)
    week = growth.period_compare(snapshot["daily"], today, 7)
    month = growth.period_compare(snapshot["daily"], today, 30)
    policy = monetization.policy_findings(snapshot["videos"])
    trends = analyze_trends(snapshot)

    analysis = {
        "today": day,
        "baseline_run": baseline,
        "demo": snapshot.get("demo", False),
        "channel": channel,
        "channel_change": _channel_change(channel, previous),
        "new_videos": [
            {"id": v["id"], "title": v["title"], "is_short": v["is_short"], "published_at": v["published_at"], "privacy": v["privacy"]}
            for v in new_videos
        ],
        "seo": seo,
        "tasks": {
            "created": changes["created"],
            "auto_closed": changes["auto_closed"],
            "open": task_mod.open_tasks(state),
            "completed_recent": task_mod.completed_tasks(state),
        },
        "monetization": ypp,
        "monetization_notes": monetization.recommendations(ypp, snapshot),
        "policy": policy,
        "growth": {
            "week": week,
            "month": month,
            "subscriber_series": growth.subscriber_series(snapshot["daily"], channel["subscribers"]),
            "daily": snapshot["daily"],
            "best": _slim_best(growth.best_videos(snapshot["videos"])),
            "publish_times": growth.best_publish_times(snapshot["videos"], settings.timezone),
        },
        "content_types": snapshot["content_types"],
        "trends": trends,
        "tracked_keywords": _keyword_trends(state, day),
    }
    analysis["alerts"] = build_alerts(analysis, state, settings, baseline)
    state["runs"].append(
        {
            "date": day,
            "subscribers": channel["subscribers"],
            "new_videos": len(new_videos),
            "open_tasks": len(analysis["tasks"]["open"]),
            "average_seo_score": seo["average_score"],
        }
    )
    return analysis


def _channel_change(channel: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any] | None:
    if not previous:
        return None
    return {
        "subscribers": channel["subscribers"] - previous["subscribers"],
        "views": channel["views"] - previous["views"],
        "videos": channel["video_count"] - previous["video_count"],
    }


def _slim_best(best: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    def slim(video: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": video["id"],
            "title": video["title"],
            "published_at": video["published_at"][:10],
            "is_short": video["is_short"],
            "views": video["views"],
            "views_28d": video["perf28"].get("views", 0),
            "retention_pct": video["perf_life"].get("avg_view_percentage"),
            "subs_gained": video["perf_life"].get("subs_gained", 0),
        }

    return {key: [slim(v) for v in value] for key, value in best.items()}


def _keyword_trends(state: dict[str, Any], day: str) -> list[dict[str, Any]]:
    rows = []
    for term, series in state["keywords"].items():
        dates = sorted(series)
        if not dates:
            continue
        current = series[dates[-1]]
        earlier = [d for d in dates if d <= _days_before(day, 7)]
        previous = series[earlier[-1]] if earlier else None
        rows.append({"term": term, "views_28d": current, "week_ago": previous, "delta": None if previous is None else current - previous})
    rows.sort(key=lambda r: -r["views_28d"])
    return rows[:20]


def _days_before(day: str, days: int) -> str:
    from datetime import timedelta

    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()


def build_alerts(analysis: dict[str, Any], state: dict[str, Any], settings: Settings, baseline: bool) -> list[dict[str, str]]:
    sent = state["alerts_sent"]
    today = analysis["today"]
    candidates: list[tuple[str, str, str, bool]] = []  # key, title, body, suppress_on_baseline

    for video in analysis["new_videos"]:
        kind = "Short" if video["is_short"] else "video"
        candidates.append((
            f"new_video:{video['id']}",
            f"New {kind} detected: {video['title']}",
            f"Found a new {kind} on your channel: **{video['title']}** (https://youtu.be/{video['id']}, {video['privacy']}).\n"
            "Its SEO review will appear in the next report.",
            True,
        ))

    subs = analysis["channel"]["subscribers"]
    reached = [m for m in settings.subscriber_milestones if m <= subs]
    if reached:
        milestone = reached[-1]
        candidates.append((f"milestone:{milestone}", f"Milestone: {milestone:,} subscribers",
                           f"Your channel reached {milestone:,} subscribers ({subs:,} now).", True))
        for older in reached[:-1]:
            sent.setdefault(f"milestone:{older}", today)

    week = analysis["growth"]["week"]
    change = week["change_pct"]["views"]
    if week["complete"] and change is not None and change <= -30 and week["previous"]["views"] >= 200:
        candidates.append((
            f"views_drop:{week['ends']}",
            f"Views down {abs(change):.0f}% week over week",
            f"Views for the 7 days to {week['ends']}: {week['current']['views']:,} versus {week['previous']['views']:,} the week before. "
            "Check whether a few videos drove the earlier week, and review the weekly report for details.",
            False,
        ))

    rejected = {f["video_id"] for f in analysis["policy"] if f["code"].startswith("upload_")}
    for finding in analysis["policy"]:
        if finding["code"] == "copyright" and finding["video_id"] in rejected:
            continue  # already covered by the "upload rejected" alert for the same video
        if finding["severity"] in {"high", "medium"}:
            candidates.append((
                f"policy:{finding['video_id']}:{finding['code']}",
                f"Check needed: {finding['title']}",
                f"{finding['message']}\nVideo: https://youtu.be/{finding['video_id']}",
                False,
            ))

    for tier_name, tier in analysis["monetization"]["tiers"].items():
        for key, req in tier["requirements"].items():
            if req["met"] and req["target"] > 0:
                label = "earlier-access" if tier_name == "early" else "full"
                candidates.append((
                    f"ypp:{tier_name}:{key}",
                    f"Partner Program progress: {req['label']} reached for the {label} tier",
                    f"{req['label']}: {req['value']:,} of {req['target']:,}. This is an estimate; confirm and apply in YouTube Studio > Earn. "
                    "Approval is decided by YouTube.",
                    True,
                ))
        if tier["all_measurable_met"]:
            candidates.append((
                f"ypp:{tier_name}:all",
                f"All measurable {tier_name} tier requirements look met",
                "The numbers this tool can see meet the thresholds. Open YouTube Studio > Earn to check the other requirements and apply. "
                "Approval is never guaranteed.",
                True,
            ))

    alerts = []
    for key, title, body, suppress in candidates:
        if key in sent:
            continue
        sent[key] = today
        if baseline and suppress:
            continue
        alerts.append({"key": key, "title": title, "body": body})
    return alerts
