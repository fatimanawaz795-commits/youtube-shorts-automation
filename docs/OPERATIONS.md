# Operating the Channel Manager

## The routine (about 10 minutes a week)

1. **Monday**: a *Weekly channel report* Issue arrives. Read growth, monetization progress and the top SEO opportunities.
2. Pick 2-3 tasks. In **YouTube Studio > Content**, open the video and edit the title / description / tags yourself, using the drafts as a starting point (complete every `[ADD: ...]` line in your own words).
3. Record it: Actions > **Channel Manager** > Run workflow > mode **task-done**, enter the task ID (shown in reports and the dashboard). Or locally: `python -m channel_manager tasks done <id>`.
4. Daily alerts (new upload detected, milestone, views drop, policy flag) arrive as Issues. Nothing to do unless one needs a check.

Nothing changes on YouTube unless **you** change it. If you ignore a recommendation, use **task-dismiss**.

## Commands

```sh
python -m channel_manager check            # test credentials and both APIs, prints no secrets
python -m channel_manager daily            # collect, analyse, write reports + dashboard
python -m channel_manager weekly           # daily run + weekly report
python -m channel_manager demo             # synthetic sample data, never touches your state
python -m channel_manager dashboard        # re-render dashboard from the last analysis
python -m channel_manager tasks list       # open optimization tasks
python -m channel_manager tasks done <id> --note "changed title in Studio"
python -m channel_manager tasks dismiss <id> --note "intentional"
python -m channel_manager --today 2026-12-20 daily   # override the date (testing)
```

Outputs go to `out/` (git-ignored): `reports/daily-*.md`, `reports/weekly-*.md`, `dashboard/index.html`, `analysis.json`, `notifications/`.

## How the scoring and recommendations work

* **SEO score** starts at 100 and loses points per issue (high 18, medium 9, low 4). Rules include: title length and keyword placement, ALL CAPS and punctuation noise, duplicate titles, description length and keyword in the first 150 characters, hashtag count (3-5 is the target; YouTube ignores all hashtags if there are more than 15), tag limits, keyword stuffing, and viewers' search terms missing from the title.
* **Underperforming** means a public Short at least 7 days old with under 50% of your channel's median Short views. Both numbers are configurable. This compares you with yourself, not with other channels.
* **Retention** under 50% is reported as a content issue (hook and pacing), not an SEO task.
* **Tasks** are created for high and medium issues. They close when you mark them, or automatically if the next run no longer sees the problem (recorded as "detected").
* **Search terms** come from the Analytics API's YouTube-search traffic report. Small channels often have few or none.
* **Trending topics**: for each niche keyword, the tool looks at the most-viewed Shorts from the last week (Data API `search.list`, 100 quota units per keyword) and surfaces phrases that recur. Use them as ideas in your own style; reusing other creators' content can be excluded from monetization.

## Monetization tracking

Thresholds (verified against YouTube Help on 2026-12-18; edit `channel_manager.toml` if they change):

| | Earlier-access tier (fan funding, Shopping) | Full tier (ads) |
|---|---|---|
| Subscribers | 500 | 1,000 |
| Public uploads in last 90 days | 3 | none stated |
| Plus **one** of | 3,000 public watch hours in 12 months, **or** 3M public Shorts views in 90 days | 4,000 public watch hours in 12 months, **or** 10M public Shorts views in 90 days |

Also required, and **not visible to the API**: 2-Step Verification, no active Community Guidelines strikes, a supported country, policy-compliant (original) content, and a linked AdSense account for ad revenue. The weekly report prints this as a checklist.

Notes:

* Shorts watch time does not count toward watch hours; the tool counts long-form and live watch time only for that path.
* The 10M/3M Shorts figure is a rolling 90-day window. The report shows the daily pace you would need to sustain versus your current pace.
* Time-to-goal estimates use your last 28 days and are only rough projections.
* **YouTube Studio > Earn is the only authoritative status.** Approval is decided by YouTube after review. This tool cannot and does not promise it.
* Sources: https://support.google.com/youtube/answer/72851 and https://support.google.com/youtube/answer/13429240. YouTube Help also states that Partner Program updates take effect on **1 February 2027** and that creators should accept the updated terms in Studio by **31 January 2027** to keep fully monetizing. Do that in Studio yourself.

## Policy and copyright checks

The API shows: upload `rejected`/`failed` with a reason, region restrictions, "made for kids" flag and processing problems. The tool flags those. It **cannot** see Content ID claims, copyright strikes or Community Guidelines strikes. Check **Studio > Content > Copyright** and **Channel status** regularly.

## Free-tier budget

| Resource | Default use | Limit |
|---|---|---|
| Actions minutes | ~1-2 min/run, ~35 runs/month | 2,000 min/month (private repos, Free plan) |
| Data API quota | ~400-450 units/day (`search.list` = 100 per trend keyword) | 10,000 units/day |
| Analytics API | a few dozen requests/day | separate, generous |

Lower `trend_keywords_max` in `channel_manager.toml` (or set `CM_NICHE_KEYWORDS` to fewer keywords) to save quota.

## Data, privacy and backups

* State lives in `data/state.json` (git-ignored), persisted between runs in the **GitHub Actions cache**, and backed up after every run as the private artifact `channel-manager-state` (90 days).
* It holds history (subscriber/view snapshots, keyword trends), the task record and alert de-duplication. If the cache is lost, the next run rebuilds growth history from the Analytics API; only your task record and keyword history reset. Restore a backup locally by placing the artifact's `state.json` at `data/state.json`.
* Reports are stored as the artifact `channel-manager-reports` for 30 days.
* Credentials exist only as the secret `YOUTUBE_TOKEN_JSON`. They are never printed or logged. To revoke access: https://myaccount.google.com/permissions > remove *Channel Manager*, and delete the secret.

## Settings reference

Environment variables (set as repository **Variables**) override `channel_manager.toml`:

`CM_NICHE_KEYWORDS`, `CM_TIMEZONE`, `CM_REGION`, `CM_LANGUAGE`, `CM_STATE_PATH`, `CM_OUT_DIR`, `CM_CONFIG`; `CM_SOURCE=demo` forces synthetic data. `NOTIFY_ISSUES=false` disables Issues. `ALLOW_PUBLIC_REPO=true` lets the workflow run on a public repo.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "This repository is public" | Make the repo private (Setup step 1) |
| `invalid_grant` / "expired or revoked" every ~7 days | Consent screen still in *Testing*. Publish it to *In production*, run `authorize` again, update the secret |
| "does not include the required read-only scopes" | Token from the old upload pipeline. Run `authorize` again and update the secret |
| 403 `accessNotConfigured` / "Access denied" | Enable **both** YouTube Data API v3 and YouTube Analytics API in the same Cloud project as the OAuth client |
| "quota is used up" | Lower `trend_keywords_max`; the quota resets at midnight Pacific time |
| Many numbers are 0 or "n/a" | New or small channels have little Analytics data; it also lags about 2 days |
| Subscriber count looks rounded | YouTube rounds public counts; hidden counts are approximate. Net daily changes from Analytics are exact |
| Scheduled runs stopped | GitHub pauses scheduled workflows after 60 days without repository activity on public repos; for a private repo, check the Actions tab for disabled workflows and re-enable |
| No Issues arrive | `NOTIFY_ISSUES` is `false`, or there was nothing new (alerts are de-duplicated; the first run is a silent baseline) |
| Wrong Google account/channel | Re-run `authorize`, pick the correct account and channel in the account chooser |

## Safety guarantees you can verify

```sh
python -m unittest tests.test_safety -v
```

These tests fail if anyone adds a non-read-only scope, a write-style API call, upload or media code, or an active workflow that references the old pipeline.
