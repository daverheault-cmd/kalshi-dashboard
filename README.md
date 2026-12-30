# Kalshi Dashboard — Cloudflare Pages version

Standalone public version of the Muse Space. No login for viewers, live data,
free tier. Paper trades are browser-local (localStorage) only.

## Why this exists
Muse's public share link redirects viewers to login, and its public copy gets
HTTP 403 from Kalshi. Here, Cloudflare Pages Functions fetch Kalshi + ESPN
server-side (Kalshi blocks browser/CORS requests), so the public page loads live.

## Layout
- `public/index.html` — the whole UI (no build step, no CDN dependencies)
- `functions/api/board.js` — `GET /api/board`: both sports' open Kalshi game
  markets (KXNHLGAME/KXNFLGAME), ESPN DraftKings moneylines de-vigged into
  estimates, top-5 ESPN headlines per league
- `functions/api/history.js` — `GET /api/history`: both teams' Kalshi
  candlestick history (1H/6H/24H/7D/14D) + NFL ESPN Matchup Predictor
  (ESPN publishes no predictor for NHL)
- `wrangler.toml` — Pages config

## Deploy (pick one)

### A. Wrangler CLI (recommended)
```bash
cd kalshi-cloudflare
npx wrangler login          # opens browser, sign in to YOUR Cloudflare account
npx wrangler pages deploy public --project-name kalshi-dashboard
```
First deploy creates the project; Wrangler prints the `*.pages.dev` URL.
Functions in `functions/` are picked up automatically. Re-run the deploy
command to publish updates.

### B. Cloudflare dashboard direct upload
1. dash.cloudflare.com → Workers & Pages → Create → Pages → Upload assets
2. Name it `kalshi-dashboard`, upload the contents of this folder
   (must include `public/` and `functions/` — direct upload supports Functions
   when the `functions` folder is in the upload).
   Note: if the dashboard upload doesn't pick up `functions/`, use option A.

## Local test
```bash
cd kalshi-cloudflare
npx wrangler pages dev public   # serves UI + Functions locally
```

## Notes / limits
- Free tier: Pages Functions free plan allows 100k requests/day. The page
  polls the active sport's board + selected game's book every 5s (countdown
  bar matches); board/book responses carry a 4s shared edge cache and
  upstream Kalshi/ESPN fetches are edge-cached ~4s (future ESPN slates and
  headlines much longer), so concurrent viewers share rebuilds. Errors/429
  back off 15/30/60s with last-good data shown; hidden tabs don't poll.
  Headlines/picks/calibration/history refresh on slower cycles.
- Estimates appear only when DraftKings lines are posted on ESPN (usually
  closer to game day for NHL; NFL lines post earlier). No estimate = no signal
  row, shown plainly as "no estimate yet".
- Signals: edge = estimate − ask − estimated Kalshi taker fee (0.07·p·(1−p)).
  Informational only, not betting advice. No real orders are possible here.
- All times Eastern, labeled ET.

<!-- auto-deploy test 2026-12-23 -->

<!-- auto-deploy retry 2026-12-23 14:26 -->

<!-- auto-deploy pages command fix -->

<!-- new build token test -->

<!-- pages permission added -->

<!-- branch main deploy -->

<!-- native Pages git deploy -->
