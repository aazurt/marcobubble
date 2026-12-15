# marcobubble

Android app (Capacitor + React/Vite, `app/`) showing whether money is loose/tight, whether assets are cheap/expensive, and the day's market-moving news. Data is produced by GitHub Actions (`scripts/`) and served encrypted from GitHub Pages (`docs/`).

## Product rules (from tester feedback, v3.2)

The reader knows nothing about finance. Every screen must pass these checks:

- Lead with the conclusion in large type and few words. Numbers and jargon go behind a tap-to-expand.
- No meta information on main screens (version, update time, encryption, data sources). It lives in Settings.
- Plain words only. All wording for scores lives in `app/src/utils/plain.js` (太贵/偏贵/正常/偏便宜/便宜, 很松/偏松/偏紧/很紧); change wording there, not in components.
- A news item must show: conclusion (`takeaway`), hard numbers from the source (`facts`), and the reasoning chain (`logic`). A conclusion without data and reasoning is a bug.

## News engine (`scripts/fetch_news.py`)

- Two LLM stages: `select_picks` (titles + hints -> 12 ranked picks: 8 main + 4 editor-approved alternates) then `explain_picks` (article text -> `title_zh / what / facts / logic / takeaway / impact / affected_assets`). A fresh NY Fed RMP candidate is pinned and its amount conversion is generated deterministically; numeric non-duplicate backups are explained when initial picks are missing or fail validation.
- The model must only see and cite real article text. Facts whose numbers are not found in the source are dropped by `is_fact_grounded`; items with no verified facts, no reasoning chain, or a detected policy/asset direction reversal are dropped by `normalize_explained_item`. Do not weaken these checks to make more items appear.
- Groq free tier is 8K tokens/minute and 200K tokens/day per model. Request sizes (`*_CHARS`, `*_MAX_TOKENS`, `EXPLAIN_BATCH_SIZE`) are tuned to that; analyses are cached by item `key` in the previous `docs/news_data.enc`.
- Keep the legacy fields `summary_zh` / `ai_verdict` in the payload: app versions <= 3.1 read them.
- Selection receives the previous briefing's titles (`covered`) so the editor rotates in fresh stories; do not remove that memory. Token usage is metered into `llm_usage` in the payload per Beijing date; once the daily soft cap hits (`LLM_DAILY_TOKEN_CAP`, default 150K) fresh analyses are truncated and the backup loop is disabled. Check `llm_usage` tokens vs cap when tuning rotation aggressiveness. The payload also carries `headlines`: a tier-2 wire of up to 30 extra headlines batch-translated to plain Chinese (cached by key across runs, newest first, briefing items excluded, untranslated rows dropped when over the token cap). The app sorts both tiers by `ts` descending.
- newyorkfed.org and CNBC return 403 to non-browser user agents.

## Commands

- Frontend build: `cd app && npm ci && npm run build`
- Frontend dev with local data: set `VITE_DATA_URL` / `VITE_NEWS_URL` / `VITE_VERSION_URL` in `app/.env.local` to unencrypted envelopes (`{"encrypted": false, "data": {...}}`)
- News engine tests (offline): `cd scripts && python -m unittest test_fetch_news`
- Run the news engine: `LLM_API_KEY=... python scripts/fetch_news.py` (overwrites `docs/news_data.enc`; `NEWS_FORCE=1` ignores the cache)

## Scheduling (important)

GitHub `schedule:` events silently stopped firing on this repo after the
2026-12-02 GitHub Actions incident (zero schedule runs despite valid
config; platform-wide issue). The actual scheduler is now the Cloudflare
Worker in `infra/cron-worker/` (see its README), which calls
`workflow_dispatch` on the original timetable. The cron entries in the
workflow yml files are kept as a backup only. If data/news stops updating,
check the worker first (`gh run list` events should be `workflow_dispatch`
at the cron minutes), then the PAT expiry date in the README.

## Releasing

Pushing changes under `app/` builds and publishes the APK. Bump the version in all four places together: `app/package.json`, `app/src/config.js`, `app/android/app/build.gradle` (`versionCode` + `versionName`), `docs/version.json`.
