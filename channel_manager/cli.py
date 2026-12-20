"""Command line entry point: python -m channel_manager <command>."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import tasks as task_mod
from .collect import collect_snapshot
from .config import Settings
from .dashboard import render_dashboard
from .errors import AuthError, ChannelManagerError, ConfigError
from .reports import daily_report, weekly_report
from .run import analyze
from .store import load_state, save_state

log = logging.getLogger("channel_manager")
MAX_ISSUE_BODY = 60_000  # GitHub issue bodies are limited to 65,536 characters


def _today(value: str | None) -> date:
    return date.fromisoformat(value) if value else datetime.now(timezone.utc).date()


def _make_source(settings: Settings, demo: bool, today: date) -> Any:
    if demo or os.environ.get("CM_SOURCE", "").lower() == "demo":
        from .demo import DemoSource

        return DemoSource(today=today)
    from .api import YouTubeSource

    return YouTubeSource(settings)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "alert"


def write_outputs(analysis: dict[str, Any], settings: Settings, *, weekly: bool) -> list[Path]:
    out = settings.out_dir
    day = analysis["today"]
    written = [
        _write(out / "reports" / f"daily-{day}.md", daily_report(analysis)),
        _write(out / "dashboard" / "index.html", render_dashboard(analysis)),
        _write(out / "analysis.json", json.dumps(analysis, indent=1, default=str)),
    ]
    notifications = out / "notifications"
    for stale in notifications.glob("*.md") if notifications.exists() else []:
        stale.unlink()
    for index, alert in enumerate(analysis["alerts"], 1):
        written.append(_write(notifications / f"{index:02d}-{_slug(alert['key'])}.md", f"# {alert['title']}\n\n{alert['body']}\n"))
    if weekly:
        report = weekly_report(analysis)
        written.append(_write(out / "reports" / f"weekly-{day}.md", report))
        body = report if len(report) <= MAX_ISSUE_BODY else report[:MAX_ISSUE_BODY] + "\n\n_(truncated; full report is in the workflow artifact)_\n"
        written.append(_write(notifications / "99-weekly-report.md", f"# Weekly channel report - {day}\n\n{body}"))
    return written


def cmd_run(args: argparse.Namespace, *, weekly: bool) -> int:
    settings = Settings.load(args.config)
    today = _today(args.today)
    source = _make_source(settings, args.demo, today)
    state = load_state(settings.state_path)
    snapshot = collect_snapshot(source, settings, today, with_trends=not args.no_trends)
    analysis = analyze(snapshot, state, settings, today)
    paths = write_outputs(analysis, settings, weekly=weekly)
    if not args.demo and not analysis["demo"]:
        save_state(settings.state_path, state)  # only after everything succeeded
    print(f"{'Weekly' if weekly else 'Daily'} run complete for {analysis['today']}"
          f"{' (DEMO DATA, state not saved)' if analysis['demo'] else ''}.")
    print(f"  subscribers: {analysis['channel']['subscribers']:,} · new videos: {len(analysis['new_videos'])} · "
          f"open tasks: {len(analysis['tasks']['open'])} · alerts: {len(analysis['alerts'])}")
    for path in paths:
        print(f"  wrote {path}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    settings = Settings.load(args.config)
    source_file = settings.out_dir / "analysis.json"
    if not source_file.exists():
        raise ChannelManagerError(f"{source_file} not found. Run `daily` (or `demo`) first.")
    analysis = json.loads(source_file.read_text(encoding="utf-8"))
    print(f"Wrote {_write(settings.out_dir / 'dashboard' / 'index.html', render_dashboard(analysis))}")
    return 0


def cmd_tasks(args: argparse.Namespace) -> int:
    settings = Settings.load(args.config)
    state = load_state(settings.state_path)
    if args.tasks_command == "list":
        open_ = task_mod.open_tasks(state)
        if not open_:
            print("No open optimization tasks.")
        for t in open_:
            print(f"{t['id']}  [{t['severity']:<6}] {t['video_title'][:40]:<40}  {t['problem']}")
            print(f"          fix: {t['fix']}")
        return 0
    status = "done" if args.tasks_command == "done" else "dismissed"
    try:
        task = task_mod.close_task(state, args.id, status, _today(args.today), args.note or "")
    except KeyError as exc:
        raise ChannelManagerError(str(exc.args[0])) from exc
    save_state(settings.state_path, state)
    print(f"Task {task['id']} marked {status}: {task['video_title']} - {task['problem']}")
    analysis_file = settings.out_dir / "analysis.json"
    if analysis_file.exists():
        analysis = json.loads(analysis_file.read_text(encoding="utf-8"))
        analysis["tasks"]["open"] = task_mod.open_tasks(state)
        analysis["tasks"]["completed_recent"] = task_mod.completed_tasks(state)
        _write(analysis_file, json.dumps(analysis, indent=1, default=str))
        _write(settings.out_dir / "dashboard" / "index.html", render_dashboard(analysis))
    return 0


def cmd_authorize(args: argparse.Namespace) -> int:
    from .auth import authorize_locally

    path = authorize_locally()
    print(f"Saved read-only credentials to {path} (git-ignored).")
    print("To use them in GitHub Actions, copy the ENTIRE contents of that file into the repository secret YOUTUBE_TOKEN_JSON.")
    print("Never paste it into chat, issues or commits.")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """Verify configuration and credentials without printing any secret."""
    settings = Settings.load(args.config)
    print(f"Config OK: timezone={settings.timezone}, region={settings.region_code}, niche keywords={len(settings.niche_keywords)}")
    from .api import YouTubeSource

    source = YouTubeSource(settings)
    channel = source.channel()
    print(f"YouTube Data API OK: channel \"{channel['title']}\" ({channel['subscribers']:,} subscribers)")
    today = _today(args.today)
    rows = source.analytics_daily(today.replace(day=1), today)
    print(f"YouTube Analytics API OK ({len(rows)} day(s) of data this month)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="channel_manager", description="Read-only YouTube channel SEO, analytics and monetization manager.")
    parser.add_argument("--config", help="path to channel_manager.toml")
    parser.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("daily", "daily check, SEO analysis, dashboard"), ("weekly", "daily run plus the weekly growth and monetization report")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--demo", action="store_true", help="use synthetic demo data (does not touch your state)")
        p.add_argument("--no-trends", action="store_true", help="skip trend search (saves API quota)")
    demo = sub.add_parser("demo", help="build a sample dashboard and reports from synthetic data")
    demo.add_argument("--no-trends", action="store_true")
    sub.add_parser("dashboard", help="re-render the dashboard from the last analysis")
    sub.add_parser("check", help="test configuration and API access (prints no secrets)")
    sub.add_parser("authorize", help="one-time local OAuth sign-in with read-only scopes")
    tasks = sub.add_parser("tasks", help="optimization task record")
    tsub = tasks.add_subparsers(dest="tasks_command", required=True)
    tsub.add_parser("list", help="show open tasks")
    for name in ("done", "dismiss"):
        t = tsub.add_parser(name, help=f"mark a task {name}")
        t.add_argument("id")
        t.add_argument("--note", help="optional note for the record")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    try:
        if args.command in {"daily", "weekly"}:
            return cmd_run(args, weekly=args.command == "weekly")
        if args.command == "demo":
            args.demo = True
            return cmd_run(args, weekly=True)
        return {"dashboard": cmd_dashboard, "tasks": cmd_tasks, "authorize": cmd_authorize, "check": cmd_check}[args.command](args)
    except (ConfigError, AuthError) as exc:
        _fail(str(exc))
        return 2
    except ChannelManagerError as exc:
        _fail(str(exc))
        return 1


def _fail(message: str) -> None:
    prefix = "::error::" if os.environ.get("GITHUB_ACTIONS") == "true" else "ERROR: "
    print(f"{prefix}{message}", file=sys.stderr)
