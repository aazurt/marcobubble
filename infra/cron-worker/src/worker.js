// Cloudflare Worker that fires GitHub workflow_dispatch events on a schedule.
// Exists because GitHub's own scheduled workflows have been silently broken
// (zero schedule runs despite valid config) since the 2026-12-02 Actions incident.

const REPO = 'aazurt/marcobubble';
const REF = 'dev';

const NEWS_WORKFLOW = 'update_news.yml';
const DATA_WORKFLOW = 'update_data.yml';

// Must stay in sync with wrangler.toml [triggers] crons.
const NEWS_CRONS = new Set([
  '8,53 0-23/3 * * *',
  '38 1-23/3 * * *',
  '23 2-23/3 * * *'
]);
const DATA_CRONS = new Set([
  '0 23 * * 1-5',
  '30 8 * * 1-5'
]);

async function dispatchWorkflow(workflow, env) {
  const res = await fetch(
    `https://api.github.com/repos/${REPO}/actions/workflows/${workflow}/dispatches`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'marcobubble-cron-worker'
      },
      body: JSON.stringify({ ref: REF })
    }
    );
  const body = await res.text();
  return { workflow, status: res.status, body: body.slice(0, 200) };
}

export default {
  async scheduled(event, env, ctx) {
    const jobs = [];
    if (NEWS_CRONS.has(event.cron)) jobs.push(dispatchWorkflow(NEWS_WORKFLOW, env));
    if (DATA_CRONS.has(event.cron)) jobs.push(dispatchWorkflow(DATA_WORKFLOW, env));
    if (!jobs.length) return;
    ctx.waitUntil(
      Promise.all(jobs).then((results) => {
        for (const r of results) {
          console.log(`dispatch ${r.workflow}: HTTP ${r.status} ${r.body}`);
        }
      })
    );
  },

  // Manual health-check / manual trigger: GET /fire?workflow=news|data&key=<SECRET>
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== '/fire') {
      return new Response('marcobubble cron worker ok', { status: 200 });
    }
    if (!env.FIRE_KEY || url.searchParams.get('key') !== env.FIRE_KEY) {
      return new Response('forbidden', { status: 403 });
    }
    const which = url.searchParams.get('workflow');
    const workflow = which === 'news' ? NEWS_WORKFLOW : which === 'data' ? DATA_WORKFLOW : null;
    if (!workflow) return new Response('usage: /fire?workflow=news|data&key=...', { status: 400 });
    const r = await dispatchWorkflow(workflow, env);
    return new Response(JSON.stringify(r), {
      status: r.status === 204 ? 200 : 502,
      headers: { 'content-type': 'application/json' }
    });
  }
}
