"""Rule-based SEO analysis and draft suggestions for YouTube Shorts.

Everything here is deterministic and free: no paid API and no AI service. The
suggestions are DRAFTS written from your own titles, tags, search terms and
niche keywords. The tool cannot watch your video, so descriptions contain
clearly marked placeholders you complete yourself before applying anything.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from datetime import date
from typing import Any

from .config import Settings

STOPWORDS = frozenset(
    "a an and are as at be but by for from has have he her his how i if in into is it its just me my no not of on "
    "or our she so that the their them then there they this to too up us was we were what when where which who why "
    "will with you your shorts short youtube video videos new part".split()
)

TITLE_MIN, TITLE_VERY_SHORT, TITLE_IDEAL_MAX, TITLE_MAX = 20, 15, 70, 100
DESC_MIN, DESC_VERY_SHORT = 100, 40
HASHTAGS_MIN, HASHTAGS_MAX, HASHTAGS_IGNORED_ABOVE = 3, 5, 15
TAGS_MAX_CHARS = 500

_HASHTAG = re.compile(r"#\w+", re.UNICODE)
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)

SEVERITY_POINTS = {"high": 18, "medium": 9, "low": 4}


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text or "")]


def keywords_in(text: str) -> list[str]:
    return [w for w in tokenize(text) if w not in STOPWORDS and len(w) > 2 and not w.isdigit()]


def top_keywords(videos: list[dict[str, Any]], limit: int = 10) -> list[tuple[str, int]]:
    """Most common meaningful words and two-word phrases across titles and tags."""
    counts: Counter[str] = Counter()
    for video in videos:
        words = keywords_in(video.get("title", ""))
        counts.update(words)
        counts.update(f"{a} {b}" for a, b in zip(words, words[1:]))
        for tag in video.get("tags", []):
            counts.update([tag.lower().strip()])
    ranked = [(k, c) for k, c in counts.most_common() if c >= 2 or " " not in k]
    phrases = [(k, c) for k, c in ranked if " " in k and c >= 2]
    singles = [(k, c) for k, c in ranked if " " not in k]
    return (phrases + singles)[:limit]


def _issue(code: str, severity: str, message: str, fix: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message, "fix": fix}


def _core_phrase(title: str) -> str:
    """Title without hashtags and surrounding punctuation."""
    cleaned = _HASHTAG.sub("", title or "")
    return re.sub(r"\s+", " ", cleaned).strip(" -|:·•")


def _primary_keyword(video: dict[str, Any], ctx: dict[str, Any]) -> str:
    """The best keyword to build around: a real search term for this video first, then niche, then tags/title."""
    title_l = video.get("title", "").lower()
    for term in video.get("search_terms", []):
        if term["views"] >= 1 and len(term["term"]) > 2:
            return term["term"]
    for term in ctx["niche"]:
        if term.lower() in title_l or term.lower() in video.get("description", "").lower():
            return term.lower()
    if ctx["niche"]:
        return ctx["niche"][0].lower()
    for tag in video.get("tags", []):
        if tag.strip():
            return tag.lower().strip()
    words = keywords_in(video.get("title", ""))
    return " ".join(words[:2]) if words else ""


def build_context(videos: list[dict[str, Any]], settings: Settings, channel_terms: list[dict[str, Any]], today: date) -> dict[str, Any]:
    public_shorts = [v for v in videos if v.get("is_short") and v.get("privacy") == "public"]
    views = [v["perf_life"].get("views", v.get("views", 0)) for v in public_shorts]
    titles = Counter(_core_phrase(v["title"]).lower() for v in public_shorts)
    return {
        "niche": list(settings.niche_keywords),
        "channel_terms": [t["term"] for t in channel_terms],
        "title_counts": titles,
        "median_views": statistics.median(views) if views else 0,
        "today": today,
        "settings": settings,
    }


def analyze_video(video: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    title, desc = video.get("title", ""), video.get("description", "")
    tags = video.get("tags", [])
    issues: list[dict[str, str]] = []
    primary = _primary_keyword(video, ctx)
    lookup_terms = {t["term"] for t in video.get("search_terms", [])[:5]} | set(ctx["niche"]) | set(ctx["channel_terms"][:5])
    lookup_terms = {t.lower() for t in lookup_terms if t}

    # ---- Title -----------------------------------------------------------------------------
    core = _core_phrase(title)
    if len(core) < TITLE_MIN:
        issues.append(_issue("title_short", "medium" if len(core) < TITLE_VERY_SHORT else "low", f"Title is only {len(core)} characters.",
                             "Say what the Short is about in 30-60 characters and lead with the topic keyword."))
    if len(title) > TITLE_IDEAL_MAX:
        issues.append(_issue("title_long", "low", f"Title is {len(title)} characters and may be cut off in feeds.",
                             f"Aim for {TITLE_IDEAL_MAX} characters or fewer, with the important words first."))
    first_40 = core[:40].lower()
    if primary and primary not in first_40 and not any(t in first_40 for t in lookup_terms):
        issues.append(_issue("title_keyword_late", "medium", "No target keyword in the first 40 characters of the title.",
                             f"Move or add the keyword \"{primary}\" near the start."))
    letters = [c for c in core if c.isalpha()]
    if len(letters) > 8 and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        issues.append(_issue("title_caps", "low", "Title is mostly capital letters.", "Use normal sentence or title case; it reads as less spammy."))
    if len(re.findall(r"[!?]{2,}|[\U0001F300-\U0001FAFF]{3,}", title)) > 0:
        issues.append(_issue("title_noise", "low", "Repeated punctuation or emoji in the title.", "Keep at most one emoji or one ! or ?."))
    if ctx["title_counts"].get(core.lower(), 0) > 1:
        issues.append(_issue("title_duplicate", "medium", "Another Short has the same title.",
                             "Make each title distinct so the videos do not compete with each other in search."))

    # ---- Description -----------------------------------------------------------------------
    hashtags = _HASHTAG.findall(f"{title} {desc}")
    if not desc.strip():
        issues.append(_issue("desc_empty", "high", "The description is empty.",
                             "Write 2-3 sentences describing the Short with your main keyword in the first line."))
    elif len(desc.strip()) < DESC_MIN:
        issues.append(_issue("desc_short", "medium" if len(desc.strip()) < DESC_VERY_SHORT else "low", f"Description is only {len(desc.strip())} characters.",
                             "Add a sentence on what viewers get from this Short and a related keyword or two."))
    if desc.strip() and primary and primary not in desc.lower()[:150]:
        issues.append(_issue("desc_keyword_late", "medium", "Target keyword is missing from the first 150 characters of the description.",
                             f"Mention \"{primary}\" in the opening sentence."))
    if len(hashtags) < HASHTAGS_MIN:
        issues.append(_issue("hashtags_few", "medium", f"Only {len(hashtags)} hashtag(s).", "Use 3-5 relevant hashtags; the first three show above the title."))
    elif len(hashtags) > HASHTAGS_IGNORED_ABOVE:
        issues.append(_issue("hashtags_ignored", "high", f"{len(hashtags)} hashtags: YouTube ignores all hashtags above {HASHTAGS_IGNORED_ABOVE}.", "Cut to 3-5."))
    elif len(hashtags) > HASHTAGS_MAX + 3:
        issues.append(_issue("hashtags_many", "low", f"{len(hashtags)} hashtags looks spammy.", "Keep the 3-5 most relevant."))
    words = keywords_in(desc)
    if len(words) >= 20:
        word, count = Counter(words).most_common(1)[0]
        if count >= 6 and count / len(words) > 0.15:
            issues.append(_issue("desc_stuffing", "medium", f"\"{word}\" is repeated {count} times; this reads as keyword stuffing.",
                                 "Write natural sentences and use each keyword once or twice."))

    # ---- Tags (low weight in YouTube's ranking, but cheap to fix) --------------------------------------
    if not tags:
        issues.append(_issue("tags_none", "low", "No tags.", "Add 5-10 tags: the main keyword, common misspellings, and 2-3 related phrases."))
    elif sum(len(t) for t in tags) > TAGS_MAX_CHARS:
        issues.append(_issue("tags_too_long", "low", "Tags exceed YouTube's 500-character limit.", "Remove the least relevant tags."))
    elif primary and not any(primary in t.lower() for t in tags):
        issues.append(_issue("tags_missing_keyword", "low", f"The keyword \"{primary}\" is not in your tags.", "Add it as the first tag."))

    # ---- Search demand: do viewers find it with words the title does not use? -------------------
    searched = [t for t in video.get("search_terms", []) if t["views"] >= 3]
    if searched and _coverage(searched[0]["term"], title) < 0.5:
        issues.append(_issue("title_ignores_search_term", "medium",
                             f"Viewers find this Short by searching \"{searched[0]['term']}\" ({searched[0]['views']} views), but the title does not use it.",
                             "Work that phrase into the title and description."))

    # ---- Performance (only for Shorts old enough to judge) ------------------------------------------
    perf = _performance(video, ctx)
    if perf["status"] == "underperforming":
        issues.append(_issue("low_views", "high", perf["message"],
                             "Retitle with a clearer keyword and check the first 3 seconds; Shorts live or die on the hook."))
    if perf.get("retention_low"):
        issues.append(_issue("low_retention", "low", perf["retention_message"],
                             "This is about the content, not SEO: tighten the opening and cut dead time."))

    score = max(0, 100 - sum(SEVERITY_POINTS[i["severity"]] for i in issues))
    return {
        "video_id": video["id"],
        "title": title,
        "score": score,
        "issues": issues,
        "performance": perf,
        "primary_keyword": primary,
        # A drafted rewrite only helps for metadata problems, not for a retention-only finding.
        "suggestions": suggest(video, ctx, primary) if any(i["code"] != "low_retention" for i in issues) else None,
    }


def _coverage(term: str, text: str) -> float:
    """Share of the term's keywords that appear in the text (prefix match, so 'lunch' ~ 'lunches')."""
    wanted = keywords_in(term)
    if not wanted:
        return 1.0
    have = keywords_in(text)
    hits = sum(1 for w in wanted if any(h.startswith(w) or w.startswith(h) for h in have if min(len(h), len(w)) >= 4 or h == w))
    return hits / len(wanted)


def _performance(video: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    settings: Settings = ctx["settings"]
    published = video.get("published_at", "")[:10]
    age = (ctx["today"] - date.fromisoformat(published)).days if published else 0
    views = video["perf_life"].get("views", video.get("views", 0))
    out: dict[str, Any] = {"age_days": age, "views": views, "status": "too_new", "vs_median": None}
    if age < settings.min_video_age_days or video.get("privacy") != "public" or ctx["median_views"] <= 0:
        return out
    ratio = views / ctx["median_views"]
    out["vs_median"] = round(ratio, 2)
    if ratio < settings.underperform_ratio:
        out["status"] = "underperforming"
        out["message"] = f"{views:,} views after {age} days: {ratio:.0%} of your median Short ({int(ctx['median_views']):,})."
    elif ratio >= 1.5:
        out["status"] = "outperforming"
    else:
        out["status"] = "typical"
    retention = video["perf_life"].get("avg_view_percentage")
    if retention is not None and views >= 100 and retention < 50 and video.get("is_short"):
        out["retention_low"] = True
        out["retention_message"] = f"Average viewers watch {retention:.0f}% of this Short (under 50%)."
    return out


def suggest(video: dict[str, Any], ctx: dict[str, Any], primary: str) -> dict[str, Any]:
    core = _core_phrase(video.get("title", ""))
    pool = _keyword_pool(video, ctx, primary)

    titles: list[str] = []
    if primary and primary not in core.lower():
        cap = primary[:1].upper() + primary[1:]
        titles = [_fit(f"{cap}: {core}"), _fit(f"{core} ({primary})"), _fit(f"{cap} — {core}")] if core else [cap]
    # When the title already contains the keyword there is no keyword-based rewrite to offer.
    titles = [t for i, t in enumerate(titles) if t and t not in titles[:i] and t != video.get("title")][:3]

    hashtag_words = [re.sub(r"[^\w]", "", k.title().replace(" ", "")) for k in pool[:4]]
    hashtags = _dedupe(["#" + w for w in hashtag_words if w])[:4]
    if len(hashtags) < HASHTAGS_MIN - 1:  # keep room for #Shorts and still reach 3
        singles = [re.sub(r"[^\w]", "", w.title()) for k in pool for w in k.split() if len(w) >= 4 and w not in STOPWORDS]
        hashtags = _dedupe(hashtags + ["#" + w for w in singles if w])[: HASHTAGS_MIN - 1]
    hashtags = _dedupe(hashtags + ["#Shorts"])[:HASHTAGS_MAX]
    existing_tags = [t for t in video.get("tags", []) if t.strip()]
    tags: list[str] = []
    total = 0
    for tag in _dedupe([primary, *existing_tags, *pool]):
        if tag and total + len(tag) + 1 <= TAGS_MAX_CHARS and len(tags) < 12:
            tags.append(tag)
            total += len(tag) + 1

    opener = f"{core.rstrip('.!?:;, ')}." if core else ""
    if primary and primary not in opener.lower():
        opener = f"{opener} A quick {primary} Short.".strip()
    description = "\n".join(
        [
            opener,
            "[ADD: one sentence on what happens or what viewers will learn in this Short]",
            "",
            "[ADD: one short call to action, e.g. follow for more]",
            "",
            " ".join(hashtags),
        ]
    )
    return {
        "titles": titles,
        "description": description,
        "hashtags": hashtags,
        "tags": tags,
        "note": "Drafts only. Replace the [ADD: ...] lines with your own words and apply manually in YouTube Studio.",
    }


def _fit(text: str, limit: int = TITLE_IDEAL_MAX) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",:;-—") + "…"


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = item.lower().strip()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _keyword_pool(video: dict[str, Any], ctx: dict[str, Any], primary: str) -> list[str]:
    pool = [primary] if primary else []
    pool += [t["term"] for t in video.get("search_terms", [])[:5]]
    pool += list(ctx["niche"])
    pool += video.get("tags", [])[:5]
    pool += ctx["channel_terms"][:3]
    pool += keywords_in(video.get("title", ""))[:3]
    return [p for p in _dedupe([x.lower() for x in pool if x]) if len(p) <= 30]


def analyze_channel(snapshot: dict[str, Any], settings: Settings, today: date) -> dict[str, Any]:
    videos = snapshot["videos"]
    ctx = build_context(videos, settings, snapshot["channel_search_terms"], today)
    results = [analyze_video(v, ctx) for v in videos if v.get("privacy") == "public"]
    shorts_ids = {v["id"] for v in videos if v.get("is_short")}
    results = [r for r in results if r["video_id"] in shorts_ids]
    results.sort(key=lambda r: (r["score"], -r["performance"]["views"]))
    average = round(statistics.mean(r["score"] for r in results), 1) if results else None
    return {
        "videos": results,
        "average_score": average,
        "median_views": ctx["median_views"],
        "tracked_keywords": [{"term": t["term"], "views": t["views"]} for t in snapshot["channel_search_terms"][:15]],
        "patterns": title_patterns(videos),
    }


def title_patterns(videos: list[dict[str, Any]]) -> dict[str, Any] | None:
    shorts = [v for v in videos if v.get("is_short") and v.get("privacy") == "public"]
    if len(shorts) < 12:
        return None
    ranked = sorted(shorts, key=lambda v: v["perf_life"].get("views", v.get("views", 0)), reverse=True)
    cut = max(3, len(ranked) // 4)
    top, rest = ranked[:cut], ranked[cut:]

    def stats(group: list[dict[str, Any]]) -> dict[str, float]:
        n = len(group)
        return {
            "avg_title_length": round(sum(len(v["title"]) for v in group) / n, 1),
            "pct_with_number": round(100 * sum(bool(re.search(r"\d", v["title"])) for v in group) / n),
            "pct_question": round(100 * sum("?" in v["title"] for v in group) / n),
            "avg_hashtags": round(sum(len(_HASHTAG.findall(v["title"] + " " + v["description"])) for v in group) / n, 1),
        }

    return {"top_quartile": stats(top), "others": stats(rest), "note": "Patterns in your own data; correlation, not proof."}
