"""Markdown reports: daily summary and weekly growth + monetization report."""

from __future__ import annotations

from typing import Any


def bar(pct: float, width: int = 20) -> str:
    filled = round(max(0.0, min(100.0, pct)) / 100 * width)
    return "█" * filled + "░" * (width - filled)


def _signed(value: float | int | None, suffix: str = "") -> str:
    if value is None:
        return "n/a"
    return f"{value:+,.0f}{suffix}" if suffix != "%" else f"{value:+.0f}%"


def _banner(a: dict[str, Any]) -> list[str]:
    return ["> **DEMO DATA** - synthetic numbers, not your channel.", ""] if a["demo"] else []


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def daily_report(a: dict[str, Any]) -> str:
    ch = a["channel"]
    lines = [f"# Daily channel report - {a['today']}", "", *_banner(a), f"**{ch['title']}**", ""]
    change = a["channel_change"]
    lines.append(
        f"- Subscribers: **{ch['subscribers']:,}**" + (f" ({_signed(change['subscribers'])} since last run)" if change else "")
    )
    lines.append(f"- Lifetime views: {ch['views']:,}" + (f" ({_signed(change['views'])})" if change else ""))
    week = a["growth"]["week"]
    lines.append(
        f"- Last 7 days: {week['current']['views']:,.0f} views, {week['current']['watch_hours']:.1f} watch hours, "
        f"{week['current']['subs_net']:+,.0f} subscribers (views {_signed(week['change_pct']['views'], '%')} vs previous week)"
    )
    if a["baseline_run"]:
        lines += ["", "_First run: this establishes the baseline. New-video alerts begin from the next run._"]

    lines += ["", "## New uploads"]
    if a["new_videos"]:
        for v in a["new_videos"]:
            lines.append(f"- {'Short' if v['is_short'] else 'Video'}: [{_md(v['title'])}](https://youtu.be/{v['id']}) ({v['privacy']})")
    else:
        lines.append("- None since the last run.")

    seo = a["seo"]
    lines += ["", "## SEO health", f"Average Shorts score: **{seo['average_score'] if seo['average_score'] is not None else 'n/a'}** / 100"]
    new_ids = {v["id"] for v in a["new_videos"]}
    for result in [r for r in seo["videos"] if r["video_id"] in new_ids and r["suggestions"]][:5]:
        lines += ["", f"### Suggested improvements for \"{_md(result['title'])}\" (score {result['score']})"]
        lines += _suggestion_block(result)

    tasks = a["tasks"]
    lines += ["", "## Optimization tasks", f"Open: **{len(tasks['open'])}** · created today: {len(tasks['created'])} · auto-closed today: {len(tasks['auto_closed'])}"]
    for t in tasks["open"][:5]:
        lines.append(f"- `{t['id']}` [{t['severity']}] \"{_md(t['video_title'])}\": {t['problem']} → {t['fix']}")
    if len(tasks["open"]) > 5:
        lines.append(f"- …and {len(tasks['open']) - 5} more (see the dashboard or `tasks list`).")

    if a["policy"]:
        lines += ["", "## Policy and availability checks"]
        lines += [f"- [{p['severity']}] \"{_md(p['title'])}\": {p['message']}" for p in a["policy"] if p["severity"] != "info"] or ["- Nothing needs attention."]
    lines += ["", "_Recommendations are drafts. Nothing on YouTube is changed by this tool; you apply changes in YouTube Studio._"]
    return "\n".join(lines) + "\n"


def _suggestion_block(result: dict[str, Any]) -> list[str]:
    s = result["suggestions"]
    out = [f"- **{i['severity']}**: {i['message']} {i['fix']}" for i in result["issues"]]
    if s["titles"]:
        out += ["", "Title ideas:"] + [f"  - {_md(t)}" for t in s["titles"]]
    out += ["", "Description draft:", "```text", s["description"], "```", f"Hashtags: {' '.join(s['hashtags'])}", f"Tags: {', '.join(s['tags'])}"]
    return out


def weekly_report(a: dict[str, Any]) -> str:
    ch = a["channel"]
    g = a["growth"]
    lines = [f"# Weekly report - week ending {g['week']['ends']}", "", *_banner(a), f"**{ch['title']}**", ""]

    lines += ["## Growth", "", "| Period | Views | Watch hours | Net subscribers |", "|---|---:|---:|---:|"]
    for label, p in (("Last 7 days", g["week"]), ("Previous 7 days", None), ("Last 30 days", g["month"]), ("Previous 30 days", None)):
        if p is not None:
            cur = p["current"]
            lines.append(f"| {label} | {cur['views']:,.0f} ({_signed(p['change_pct']['views'], '%')}) | {cur['watch_hours']:.1f} ({_signed(p['change_pct']['watch_hours'], '%')}) | {cur['subs_net']:+,.0f} |")
        else:
            src = g["week"] if "7" in label else g["month"]
            prev = src["previous"]
            lines.append(f"| {label} | {prev['views']:,.0f} | {prev['watch_hours']:.1f} | {prev['subs_net']:+,.0f} |")
    if not g["week"]["complete"]:
        lines.append("\n_Some days are missing from the Analytics data (it lags about two days), so percentages are approximate._")

    lines += ["", "## Monetization progress (Partner Program estimate)"]
    ypp = a["monetization"]
    for name, title in (("early", "Earlier-access tier (fan funding and Shopping)"), ("full", "Full tier (ad revenue sharing)")):
        tier = ypp["tiers"][name]["requirements"]
        lines += ["", f"### {title}", "```text"]
        for key in ("subscribers", "public_uploads", "watch_hours", "shorts_views"):
            r = tier[key]
            if r["target"] == 0:
                continue
            mark = "MET" if r["met"] else f"{r['pct']:.0f}%"
            lines.append(f"{r['label'][:48]:<48} {bar(r['pct'])} {r['value']:>11,} / {r['target']:,}  {mark}")
        lines.append("```")
        lines.append("You need either the watch-hours path or the Shorts-views path (not both).")
    lines += ["", "**Pace now:** " + f"{ypp['paces']['subscribers_per_day']} net subscribers/day · {ypp['paces']['shorts_views_per_day']:,} Shorts views/day · {ypp['paces']['long_form_watch_hours_per_day']} long-form watch hours/day"]
    lines += ["", "**Check yourself in Studio > Earn:**"] + [f"- [ ] {m}" for m in ypp["manual_checks"]]
    lines += ["", "**Recommendations:**"] + [f"- {n}" for n in a["monetization_notes"]]
    lines += ["", f"_{ypp['disclaimer']} Thresholds last verified {ypp['thresholds_verified_on']}._"]

    lines += ["", "## Best performing videos (last 28 days)", "", "| Video | Views (28d) | Lifetime views | Retention | Subs gained |", "|---|---:|---:|---:|---:|"]
    for v in g["best"]["by_views_28d"][:5]:
        ret = f"{v['retention_pct']:.0f}%" if v["retention_pct"] is not None else "n/a"
        lines.append(f"| [{_md(v['title'])}](https://youtu.be/{v['id']}) | {v['views_28d']:,} | {v['views']:,} | {ret} | {v['subs_gained']:,} |")

    lines += ["", "## SEO opportunities", ""]
    worst = [r for r in a["seo"]["videos"] if r["issues"]][:5]
    if not worst:
        lines.append("No significant SEO issues found.")
    for r in worst:
        lines += [f"### \"{_md(r['title'])}\" - score {r['score']}/100"] + _suggestion_block(r) + [""]

    lines += ["## Search keywords (last 28 days)", ""]
    if a["tracked_keywords"]:
        lines += ["| Search term | Views | Change vs ~7 days ago |", "|---|---:|---:|"]
        lines += [f"| {_md(k['term'])} | {k['views_28d']:,} | {_signed(k['delta'])} |" for k in a["tracked_keywords"][:10]]
    else:
        lines.append("No search-term data yet (small channels often have none).")

    lines += ["", "## Trending in your niche", ""]
    trends = a["trends"]
    if trends["topics"]:
        for t in trends["topics"][:8]:
            tag = "already covered" if t["covered_by_you"] else "not covered yet"
            lines.append(f"- **{_md(t['phrase'])}** in {t['videos']} recent popular Shorts ({tag}); top example: \"{_md(t['top_example']['title'])}\" ({t['top_example']['views']:,} views)")
        lines += ["", f"_{trends['note']}_"]
    else:
        lines.append(trends["error"] or "No recurring topics found for your keywords this week.")

    done = [t for t in a["tasks"]["completed_recent"] if t["closed"] >= _week_start(g["week"]["ends"])]
    lines += ["", "## Optimization record", f"Open tasks: {len(a['tasks']['open'])} · closed this week: {len(done)}"]
    lines += [f"- {t['closed']} `{t['id']}` {t['status']} ({t['closed_by']}): \"{_md(t['video_title'])}\" - {t['problem']}" for t in done[:15]]

    if g["publish_times"]:
        pt = g["publish_times"]
        lines += ["", "## Upload timing in your top Shorts", f"Top {pt['sample_size']} Shorts were most often published on {', '.join(d for d, _ in pt['weekdays'])} around {', '.join(f'{h}:00' for h, _ in pt['hours'])} ({pt['note']})"]
    return "\n".join(lines) + "\n"


def _week_start(ends: str) -> str:
    from datetime import date, timedelta

    return (date.fromisoformat(ends) - timedelta(days=6)).isoformat()
