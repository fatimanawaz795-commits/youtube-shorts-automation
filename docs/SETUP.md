# One-time setup (about 20 minutes, all free)

You will: make the repo private, create a free Google Cloud project, sign in once with **read-only** access, and store the result as a GitHub secret.

Google changes its console labels now and then. If a menu name differs slightly, search the console for the quoted term.

## 1. Make the repository private

GitHub: repository **Settings > General > Danger Zone > Change visibility > Make private**.
Reason: reports, logs and notification Issues contain your private analytics. The workflow refuses to run on a public repo (override with the variable `ALLOW_PUBLIC_REPO=true` only if you accept that).

## 2. Create a Google Cloud project and enable two APIs

1. Open https://console.cloud.google.com and sign in with the Google account that **owns your YouTube channel**.
2. Create a project (any name, e.g. `channel-manager`). No billing is needed.
3. **APIs & Services > Library**: enable **YouTube Data API v3**, then enable **YouTube Analytics API**.

## 3. Configure the OAuth consent screen

1. **APIs & Services > OAuth consent screen** (also called *Google Auth Platform*).
2. User type **External**. App name `Channel Manager`, your email for support and developer contact.
3. **Scopes**: add exactly these two (both read-only):
   - `.../auth/youtube.readonly`
   - `.../auth/yt-analytics.readonly`
4. **Test users**: add your own Google account.
5. **Publishing status: click "Publish app" so it is "In production".**
   If you leave it in *Testing*, Google expires the token after **7 days** and the workflow will fail every week.
   For personal use you do not need to complete Google's verification; you will see an "unverified app" screen during sign-in, which is expected because you are the developer. Click *Advanced > Go to Channel Manager*.

## 4. Create the OAuth client

**APIs & Services > Credentials > Create credentials > OAuth client ID > Application type: Desktop app.**
Download the JSON and save it as `client_secret.json` in the repository folder on your computer. It is git-ignored; never commit or share it.

## 5. Sign in once, locally

```sh
git clone https://github.com/<you>/youtube-shorts-automation && cd youtube-shorts-automation
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m channel_manager authorize
```

A browser opens. Choose the account (and, if asked, the **channel**) you manage, and approve the two read-only permissions. This writes `token.json` (git-ignored).

Test it:

```sh
python -m channel_manager check
```

Expected: your channel name and subscriber count, then "YouTube Analytics API OK". The command prints no secrets.

> If you used the earlier upload pipeline, its token cannot be reused: it had different permissions. `authorize` replaces it.

## 6. Store the token as a GitHub secret

1. Open `token.json` in a text editor and copy **all** of it.
2. GitHub: **Settings > Secrets and variables > Actions > New repository secret**.
3. Name: `YOUTUBE_TOKEN_JSON`, value: the pasted contents. Save.
4. Delete `token.json` from shared or synced folders if you do not need it locally. Never paste it into chats, Issues or commits.

## 7. Optional settings (repository *Variables*, not secrets)

**Settings > Secrets and variables > Actions > Variables tab**

| Variable | Example | Purpose |
|---|---|---|
| `CM_NICHE_KEYWORDS` | `cooking, meal prep, budget recipes` | Your niche; drives trend searches and SEO suggestions. Empty = use your own best search terms |
| `CM_TIMEZONE` | `Asia/Karachi` | For upload-timing insights |
| `CM_REGION` | `US` | Country for trend searches (use your main audience) |
| `CM_LANGUAGE` | `en` | Language for trend searches |
| `NOTIFY_ISSUES` | `false` | Set to `false` to turn off Issue notifications |

Longer-term settings (thresholds, analysis rules) live in `channel_manager.toml`.

## 8. First run

1. GitHub **Actions** tab > **Channel Manager** > **Run workflow** > mode **check**. Green = credentials and both APIs work.
2. Run again with mode **weekly**. The first run records a baseline (no "new video" alerts), builds your first reports and opens a weekly-report Issue.
3. Open the finished run, download the artifact **channel-manager-reports**, unzip, and open `dashboard/index.html`.

From then on it runs by itself: daily at 03:17 UTC (Tue-Sun) and a weekly report Monday 03:47 UTC.

## Notifications

Alerts and the weekly report arrive as GitHub **Issues** labelled `channel-manager`. GitHub emails you for them automatically if your notification settings allow it (**Settings > Notifications**, "Watching" the repo helps).

## If something fails

See the troubleshooting table in [OPERATIONS.md](OPERATIONS.md).
