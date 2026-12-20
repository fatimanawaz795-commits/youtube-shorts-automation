"""Trending-topic analysis from public search results (official Data API only)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .seo import keywords_in


def analyze_trends(snapshot: dict[str, Any], limit: int = 12) -> dict[str, Any]:
    """Find phrases that recur in recent high-view Shorts for your niche keywords, and flag the ones you have not covered."""
    own_text = " ".join(
        f"{v['title']} {' '.join(v.get('tags', []))}" for v in snapshot["videos"]
    ).lower()
    phrases: Counter[str] = Counter()
    best_view: dict[str, dict[str, Any]] = {}
    for block in snapshot.get("trends", []):
        for video in block["videos"]:
            words = keywords_in(video["title"])
            grams = set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}
            for gram in grams:
                phrases[gram] += 1
                if gram not in best_view or video["views"] > best_view[gram]["views"]:
                    best_view[gram] = video
    rising = []
    for phrase, count in phrases.most_common():
        if count < 2:
            continue
        rising.append(
            {
                "phrase": phrase,
                "videos": count,
                "top_example": {k: best_view[phrase][k] for k in ("title", "channel", "views")},
                "covered_by_you": phrase in own_text,
            }
        )
    rising.sort(key=lambda r: (r["covered_by_you"], -r["videos"], -r["top_example"]["views"]))
    return {
        "keywords_checked": [b["keyword"] for b in snapshot.get("trends", [])],
        "topics": rising[:limit],
        "error": snapshot.get("trend_error", ""),
        "note": (
            "Based on the most-viewed Shorts from the last week for your keywords. Use them for ideas in your own style; "
            "do not copy other creators' videos (reused content can be excluded from monetization)."
        ),
    }
