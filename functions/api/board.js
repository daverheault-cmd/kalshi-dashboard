// GET /api/board — live Kalshi + ESPN board, fetched server-side.
// Kalshi blocks browser requests (CORS/Origin 403), so this must run in a Function.
const KALSHI = "https://api.elections.kalshi.com/trade-api/v2";
const ESPN = "https://site.api.espn.com/apis/site/v2/sports";
const SPORTS = {
  nhl: { series: "KXNHLGAME", espn: "hockey/nhl", codeMap: {} },
  nfl: { series: "KXNFLGAME", espn: "football/nfl", codeMap: { JAC: "JAX", WAS: "WSH" } },
  // Kalshi -> ESPN codes, validated against the full open NBA slate Dec 29, 2026
  nba: { series: "KXNBAGAME", espn: "basketball/nba", codeMap: { GSW: "GS", NOP: "NO", NYK: "NY", SAS: "SA", UTA: "UTAH", WAS: "WSH" } },
  mlb: { series: "KXMLBGAME", espn: "baseball/mlb", codeMap: { AZ: "ARI", CWS: "CHW", KC: "KC", SD: "SD", SF: "SF", TB: "TB", WAS: "WSH" } },
};
const MONTHS = { JAN:0,FEB:1,MAR:2,APR:3,MAY:4,JUN:5,JUL:6,AUG:7,SEP:8,OCT:9,NOV:10,DEC:11 };

async function getJSON(url, ttl = 45) {
  const r = await fetch(url, {
    headers: { "User-Agent": "kalshi-dashboard/1.0", Accept: "application/json" },
    cf: { cacheTtl: ttl, cacheEverything: true },
  });
  if (!r.ok) throw new Error(`HTTP ${r.status} from ${new URL(url).hostname}`);
  return r.json();
}
const num = (v) => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };

async function kalshiMarkets(series) {
  const out = []; let cursor = "";
  for (let i = 0; i < 5; i++) {
    const u = `${KALSHI}/markets?series_ticker=${series}&status=open&limit=1000` + (cursor ? `&cursor=${encodeURIComponent(cursor)}` : "");
    const d = await getJSON(u, 30);
    out.push(...(d.markets || []));
    cursor = d.cursor || "";
    if (!cursor || !(d.markets || []).length) break;
  }
  return out;
}

// Event ticker: KXNHLGAME-26DEC29TORANA -> game date 2026-12-29 (ET slate date)
function tickerDate(eventTicker) {
  const m = eventTicker.match(/-(\d{2})([A-Z]{3})(\d{2})/);
  if (!m) return null;
  const d = new Date(Date.UTC(2000 + +m[1], MONTHS[m[2]], +m[3]));
  return d.toISOString().slice(0, 10).replaceAll("-", "");
}
function americanToProb(o) {
  o = parseFloat(String(o).replace("+", ""));
  if (!Number.isFinite(o) || o === 0) return null;
  return o < 0 ? -o / (-o + 100) : 100 / (o + 100);
}

async function espnEvents(espnPath, dates) {
  const byPair = new Map();
  await Promise.all(dates.map(async (dt) => {
    try {
      const d = await getJSON(`${ESPN}/${espnPath}/scoreboard?dates=${dt}`, 30);
      for (const e of d.events || []) {
        const comp = e.competitions?.[0]; if (!comp) continue;
        const teams = {};
        for (const c of comp.competitors || []) teams[c.team.abbreviation] = { homeAway: c.homeAway, name: c.team.displayName, score: c.score ?? null };
        const codes = Object.keys(teams).sort();
        if (codes.length !== 2) continue;
        const odds = (comp.odds || []).find((o) => o.moneyline) || null;
        let estimates = null;
        if (odds?.moneyline) {
          const raw = {};
          for (const side of ["home", "away"]) {
            const code = Object.keys(teams).find((k) => teams[k].homeAway === side);
            const p = americanToProb(odds.moneyline[side]?.close?.odds);
            if (code && p) raw[code] = p;
          }
          const sum = Object.values(raw).reduce((a, b) => a + b, 0);
          if (sum > 0 && Object.keys(raw).length === 2) {
            estimates = {}; for (const k in raw) estimates[k] = raw[k] / sum; // de-vigged
          }
        }
        const st = e.status || comp.status || {};
        byPair.set(codes.join("|")+"|"+dt, { espnId: e.id, start: e.date, teams, estimates,
          provider: odds?.provider?.displayName || null,
          live: { state: st.type?.state || null, detail: st.type?.shortDetail || st.type?.detail || null,
                  period: st.period ?? null, clock: st.displayClock || null, completed: !!st.type?.completed } });
      }
    } catch { /* one slate date failing shouldn't zero the board */ }
  }));
  return byPair;
}

async function headlines(espnPath) {
  try {
    const d = await getJSON(`${ESPN}/${espnPath}/news?limit=12`, 300);
    return (d.articles || [])
      .filter((a) => a.headline && a.links?.web?.href && !a.links.web.href.includes("/video/"))
      .slice(0, 5)
      .map((a) => ({ headline: a.headline, url: a.links.web.href, published: a.published || null,
                     byline: a.byline || null, description: a.description || "" }));
  } catch { return []; }
}

async function buildSport(key) {
  const cfg = SPORTS[key];
  const markets = await kalshiMarkets(cfg.series);
  const events = new Map();
  for (const m of markets) {
    if (!events.has(m.event_ticker)) events.set(m.event_ticker, []);
    events.get(m.event_ticker).push(m);
  }
  const dates = [...new Set([...events.keys()].map(tickerDate).filter(Boolean))];
  const [espn, news] = await Promise.all([espnEvents(cfg.espn, dates), headlines(cfg.espn)]);
  const games = [];
  for (const [eventTicker, rawMs] of events) {
    // Kalshi pagination/listings can repeat a market; one row per ticker.
    const ms = [...new Map(rawMs.map((m) => [m.ticker, m])).values()];
    if (ms.length !== 2) continue;
    const teams = ms.map((m) => {
      const rawCode = m.ticker.split("-").pop();
      const code = cfg.codeMap[rawCode] || rawCode;
      return { code, kalshiCode: rawCode, name: m.yes_sub_title || code, ticker: m.ticker,
        bid: num(m.yes_bid_dollars), ask: num(m.yes_ask_dollars), last: num(m.last_price_dollars),
        volume: num(m.volume_fp) || 0, volume24h: num(m.volume_24h_fp) || 0 };
    });
    const match = espn.get(teams.map((t) => t.code).sort().join("|") + "|" + tickerDate(eventTicker)) || null;
    for (const t of teams) {
      t.estimate = match?.estimates?.[t.code] ?? null;
      t.homeAway = match?.teams?.[t.code]?.homeAway || null;
      t.score = match?.teams?.[t.code]?.score ?? null;
      if (match?.teams?.[t.code]?.name) t.name = match.teams[t.code].name;
    }
    // Away first, home second when ESPN matched
    teams.sort((a, b) => (a.homeAway === "away" ? -1 : 1) - (b.homeAway === "away" ? -1 : 1));
    games.push({ id: eventTicker, sport: key, series: cfg.series, teams,
      start: match?.start || null, espnId: match?.espnId || null,
      estimateProvider: match?.provider || null, live: match?.live || null,
      volume: teams.reduce((a, t) => a + t.volume, 0), _date: tickerDate(eventTicker) });
  }
  // Dedupe duplicate listings of the same game (e.g. Kalshi listing the
  // same matchup under two event tickers, reversed team order included).
  // Same ESPN event, or same team pair + start, or (when ESPN didn't
  // match) same pair + slate date = one game. Keep the richer listing:
  // estimates first, then volume, then priced teams.
  const score = (g) => g.teams.filter((t) => t.estimate != null).length * 1e12
    + (g.volume || 0) + g.teams.filter((t) => t.bid != null && t.ask != null).length;
  const byKey = new Map();
  for (const g of games) {
    const pair = g.teams.map((t) => t.code).sort().join("|");
    const keys = [];
    if (g.espnId) keys.push("espn:" + g.espnId);
    if (g.start) keys.push("pair-start:" + pair + "|" + g.start);
    if (!g.start && g._date) keys.push("pair-date:" + pair + "|" + g._date);
    const hit = keys.find((k) => byKey.has(k));
    if (!hit) { for (const k of keys) byKey.set(k, g); continue; }
    const prev = byKey.get(hit);
    const keep = score(g) > score(prev) ? g : prev;
    for (const k of keys) byKey.set(k, keep);
    // repoint any other keys that referenced the loser
    for (const [k, v] of byKey) if (v !== keep && (v === prev || v === g)) byKey.set(k, keep);
  }
  const deduped = [...new Set(byKey.values())];
  for (const g of deduped) delete g._date;
  // Pregame prior for live NHL/NBA games (Phase 3 in-game model): last
  // Kalshi candle at/before start for the away team. Current mid already
  // includes the score, so it must never be the prior (double-counts).
  await Promise.all(deduped.map(async (g) => {
    g.pregamePrior = null;
    if (g.live?.state !== "in" || !g.start || !["nhl", "nba"].includes(key)) return;
    try {
      const startTs = Math.floor(new Date(g.start).getTime() / 1000);
      const u = `${KALSHI}/series/${cfg.series}/markets/${encodeURIComponent(g.teams[0].ticker)}/candlesticks?start_ts=${startTs - 7200}&end_ts=${startTs + 60}&period_interval=1`;
      const d = await getJSON(u, 300);
      for (const c of d.candlesticks || []) {
        if (c.end_period_ts > startTs + 60) continue;
        const mid = (c.yes_bid?.close_dollars != null && c.yes_ask?.close_dollars != null)
          ? (parseFloat(c.yes_bid.close_dollars) + parseFloat(c.yes_ask.close_dollars)) / 2 : null;
        const p = parseFloat(c.price?.close_dollars ?? c.price?.previous_dollars ?? NaN);
        const v = Number.isFinite(p) && p > 0 ? p : mid;
        if (v != null && Number.isFinite(v)) g.pregamePrior = v; // last one wins
      }
    } catch { /* prior falls back to neutral 50%, labelled in UI */ }
  }));
  deduped.sort((a, b) => String(a.start || "9999").localeCompare(String(b.start || "9999")));
  return { games: deduped, headlines: news };
}

export async function onRequestGet() {
  const out = { fetchedAt: new Date().toISOString(), sports: {}, errors: {} };
  await Promise.all(Object.keys(SPORTS).map(async (key) => {
    try { out.sports[key] = await buildSport(key); }
    catch (e) { out.sports[key] = { games: [], headlines: [] }; out.errors[key] = String(e.message || e); }
  }));
  return Response.json(out, { headers: { "Cache-Control": "public, max-age=20" } });
}
