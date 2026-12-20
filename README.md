# YouTube Channel Manager

A **read-only** assistant for your existing YouTube channel. You record and upload your own Shorts; this project watches the channel, analyses your videos, suggests better titles, descriptions, hashtags and tags, tracks your progress toward the YouTube Partner Program, and sends you reports. It runs for free on GitHub Actions.

## What it will never do

| Never | How that is enforced |
|---|---|
| Create, edit, render or upload videos | No media code exists in the package; a test fails if `ffmpeg`, `ollama`, upload calls or media classes appear |
| Change your existing videos | Only **read-only** OAuth scopes are requested (`youtube.readonly`, `yt-analytics.readonly`); a test fails if any other scope or a write-style API call is added |
| Create channels, buy ads or subscribers, fake views or engagement | Not implemented. Reports warn against these because they get channels terminated |
| Promise monetization | Every monetization number is labelled an estimate; approval is YouTube's decision |

Every recommendation is a **draft**. You apply it yourself in YouTube Studio, then record it with `tasks done`.

## What you get

| Area | Feature |
|---|---|
| **SEO** | Scores each Short (0-100) on title, description, hashtags, tags, duplicates and search demand. Flags weak videos, drafts better titles/descriptions/hashtags/tags, finds underperformers (vs. your own median), tracks the YouTube search terms people use to find you, and lists trending topics for your niche |
| **Monetization** | Progress bars for both Partner Program tiers (subscribers, public uploads, watch hours, Shorts views), pace-based estimates, a manual checklist for what the API cannot see, and policy/availability flags visible through the API |
| **Automation** | Daily check of new uploads, SEO review of each new Short, a weekly growth + monetization report, GitHub Issue notifications (GitHub emails you), and a permanent record of optimization tasks |
| **Dashboard** | One self-contained HTML file: subscribers, views, watch time, Shorts performance, growth charts, best videos, monetization progress, SEO opportunities, weekly and monthly growth |

## Try it in two minutes (no accounts needed)

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m channel_manager demo          # synthetic data, clearly labelled DEMO
open out/dashboard/index.html           # or double-click it
python -m unittest discover -s tests    # run the tests
```

## Connect your real channel

Follow **[docs/SETUP.md](docs/SETUP.md)** (about 20 minutes, one time). Day-to-day use is in **[docs/OPERATIONS.md](docs/OPERATIONS.md)**.

## Cost: free

- GitHub Actions: a run takes about 1-2 minutes, roughly 40-60 minutes a month, inside the free allowance for private repositories.
- YouTube Data API: free quota of 10,000 units/day; this uses about 400-450/day by default.
- YouTube Analytics API: free, separate quota.
- Python and open-source libraries only. No paid API, AI service or hosting.

## Important limits

- The YouTube API does **not** expose your Partner Program status, copyright claims, strikes, impressions or click-through rate. Check those in YouTube Studio; the reports tell you when to.
- "Valid public Shorts views" are computed by YouTube and may differ from the Analytics API's `views`, so Shorts-view progress is an estimate.
- Shorts watch time does **not** count toward the 4,000/3,000 public watch hours; only long-form and live time is counted for that path.
- SEO suggestions come from deterministic rules and your own data. The tool cannot watch your video, so description drafts contain `[ADD: ...]` placeholders for you to complete.
- Keep this repository **private**. Reports and logs contain your private analytics, and the workflow refuses to run on a public repository unless you explicitly allow it.

## Layout

```
channel_manager/     the package (api, collect, seo, monetization, trends, tasks, reports, dashboard, cli, demo)
channel_manager.toml settings you can edit (niche keywords, timezone, thresholds)
tests/               70 tests incl. read-only safety checks
.github/workflows/   channel-manager.yml (scheduled), ci.yml (tests)
docs/                SETUP.md, OPERATIONS.md
archive/             the old video pipeline, inactive and kept for reference
```
