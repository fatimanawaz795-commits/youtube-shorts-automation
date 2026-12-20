import unittest
from datetime import date

from channel_manager.config import Settings
from channel_manager.seo import TAGS_MAX_CHARS, analyze_video, build_context, suggest, top_keywords

TODAY = date(2026, 12, 20)


def video(**overrides):
    base = {
        "id": "v1",
        "title": "Budget Meal Prep: 5 Lunches Under $20",
        "description": "Budget meal prep for the whole week without overspending. Save this and follow for more.\n#budget #mealprep #cooking",
        "tags": ["budget meal prep", "cooking"],
        "published_at": "2026-11-01T10:00:00Z",
        "is_short": True,
        "privacy": "public",
        "views": 1000,
        "perf_life": {"views": 1000, "avg_view_percentage": 80.0, "subs_gained": 5},
        "perf28": {},
        "search_terms": [],
    }
    base.update(overrides)
    return base


def ctx_for(videos, niche=("budget meal prep",)):
    settings = Settings(niche_keywords=tuple(niche))
    return build_context(videos, settings, [], TODAY)


def codes(result):
    return {i["code"] for i in result["issues"]}


class SeoRuleTests(unittest.TestCase):
    def test_well_optimized_video_scores_high_with_no_suggestions(self):
        v = video()
        result = analyze_video(v, ctx_for([v]))
        self.assertGreaterEqual(result["score"], 90, result["issues"])
        self.assertIsNone(result["suggestions"])

    def test_empty_description_and_no_tags_are_flagged(self):
        v = video(description="", tags=[])
        result = analyze_video(v, ctx_for([v]))
        self.assertIn("desc_empty", codes(result))
        self.assertIn("tags_none", codes(result))
        self.assertIsNotNone(result["suggestions"])

    def test_hashtag_limits(self):
        many = " ".join(f"#t{i}" for i in range(17))
        self.assertIn("hashtags_ignored", codes(analyze_video(video(description=many), ctx_for([video()]))))
        self.assertIn("hashtags_few", codes(analyze_video(video(description="Budget meal prep ideas for a busy week, simple and cheap."), ctx_for([video()]))))

    def test_keyword_missing_from_title_start(self):
        v = video(title="You will not believe what happened with my lunch box today", tags=[])
        result = analyze_video(v, ctx_for([v]))
        self.assertIn("title_keyword_late", codes(result))

    def test_all_caps_and_noise(self):
        v = video(title="BEST MEAL PREP EVER!!!!!!")
        self.assertTrue({"title_caps", "title_noise"} <= codes(analyze_video(v, ctx_for([v]))))

    def test_duplicate_titles(self):
        a, b = video(id="a"), video(id="b")
        self.assertIn("title_duplicate", codes(analyze_video(a, ctx_for([a, b]))))

    def test_keyword_stuffing(self):
        stuffed = ("meal prep " * 12) + "tips for you and your family this week at home today"
        v = video(description=stuffed + " #a #b #c")
        self.assertIn("desc_stuffing", codes(analyze_video(v, ctx_for([v]))))

    def test_search_term_not_in_title(self):
        v = video(title="Weekly lunches done", search_terms=[{"term": "cheap lunch ideas", "views": 30}])
        self.assertIn("title_ignores_search_term", codes(analyze_video(v, ctx_for([v]))))

    def test_underperformance_needs_age_and_peers(self):
        weak = video(id="weak", perf_life={"views": 20, "avg_view_percentage": 80.0}, views=20)
        peers = [video(id=f"p{i}", title=f"Other title number {i} here", views=1000) for i in range(4)]
        result = analyze_video(weak, ctx_for([weak, *peers]))
        self.assertEqual(result["performance"]["status"], "underperforming")
        self.assertIn("low_views", codes(result))
        fresh = video(id="new", published_at="2026-12-18T10:00:00Z", perf_life={"views": 5}, views=5)
        self.assertEqual(analyze_video(fresh, ctx_for([fresh, *peers]))["performance"]["status"], "too_new")

    def test_private_videos_are_not_judged(self):
        v = video(privacy="private", perf_life={"views": 1}, views=1)
        self.assertEqual(analyze_video(v, ctx_for([v]))["performance"]["status"], "too_new")


class SuggestionTests(unittest.TestCase):
    def test_suggestions_respect_youtube_limits(self):
        v = video(title="x" * 95, description="", tags=["t" * 40] * 30)
        s = suggest(v, ctx_for([v]), "budget meal prep")
        self.assertTrue(all(len(t) <= 100 for t in s["titles"]))
        self.assertLessEqual(sum(len(t) + 1 for t in s["tags"]), TAGS_MAX_CHARS)
        self.assertTrue(3 <= len(s["hashtags"]) <= 5, s["hashtags"])
        self.assertTrue(all(h.startswith("#") and " " not in h for h in s["hashtags"]))

    def test_description_is_a_draft_with_placeholders_and_keeps_keyword_first(self):
        v = video(title="Lunch ideas", description="")
        s = suggest(v, ctx_for([v]), "budget meal prep")
        self.assertIn("[ADD:", s["description"])
        self.assertIn("budget meal prep", s["description"].splitlines()[0].lower())
        self.assertIn("manually", s["note"])

    def test_title_suggestions_lead_with_keyword_and_differ_from_current(self):
        v = video(title="Lunch ideas for a busy week")
        s = suggest(v, ctx_for([v]), "budget meal prep")
        self.assertTrue(s["titles"])
        self.assertNotIn(v["title"], s["titles"])
        self.assertTrue(s["titles"][0].lower().startswith("budget meal prep"))

    def test_top_keywords_prefers_repeated_phrases(self):
        vids = [video(id=str(i), title="Air fryer recipes tonight") for i in range(3)]
        self.assertEqual(top_keywords(vids, 1)[0][0], "air fryer")


if __name__ == "__main__":
    unittest.main()
