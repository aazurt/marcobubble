# marcobubble-cron (Cloudflare Worker)

Triggers `workflow_dispatch` for the two data workflows on the original
schedule, because GitHub's own `schedule:` events silently stopped firing
(zero schedule runs despite valid config) after the 2026-12-02 GitHub
Actions incident — a widely reported platform-side degradation.

The cron entries in `.github/workflows/*.yml` are intentionally **kept** as
a free backup: if GitHub ever fixes its scheduler, occasional double-runs
are harmless (both workflows are idempotent; the news engine is cached).

## Architecture

- Cloudflare cron triggers (see `wrangler.toml`) fire inside Cloudflare's
  network — the user's PC does not need to be on, or even able to reach
  workers.dev (it is DNS-poisoned/blocked in some networks; that does not
  affect cron execution).
- The worker POSTs to
  `repos/aazurt/marcobubble/actions/workflows/<workflow>/dispatches`
  with `ref: dev`.
- Manual trigger / health check:
  `GET /fire?workflow=news|data&key=<FIRE_KEY>`

## Secrets (set in Cloudflare dashboard or `wrangler secret put`)

- `GITHUB_TOKEN` — fine-grained PAT scoped to `aazurt/marcobubble` only,
  permission **Actions: Read and write**, nothing else. Expires 90 days
  after creation (created 2026-12-15, renew by ~2026-03-15): create a new
  one at https://github.com/settings/personal-access-tokens/new and update
  the secret.
- `FIRE_KEY` — random string guarding the `/fire` endpoint.

## Redeploying

```
cd infra/cron-worker   # or any copy of this folder
npm install wrangler   # once
npx wrangler login     # browser OAuth, once per machine
npx wrangler deploy
```

The live worker is `marcobubble-cron` on the `marcobubble.workers.dev`
subdomain (account belongs to the repo owner). Cron schedules in
`wrangler.toml` must stay in sync with the `NEWS_CRONS`/`DATA_CRONS`
sets in `src/worker.js`.
