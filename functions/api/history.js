// GET /api/history?series=KXNHLGAME&a=TICKER&b=TICKER&range=7D&sport=nhl&espnId=123
// Both teams' Kalshi candlestick history (+ NFL ESPN Matchup Predictor), server-side.
const KALSHI = "https://api.elections.kalshi.com/trade-api/v2";
const RANGES = { "1H": [3600, 1], "6H": [21600, 1], "24H": [86400, 60], "7D": [604800, 60], "14D": [1209600, 60] };

async function getJSON(url, ttl = 60) {
  const r = await fetch(url, { headers: { "User-Agent": "kalshi-dashboard/1.0", Accept: "application/json" },
    cf: { cacheTtl: ttl, cacheEverything: true } });
  if (!r.ok) throw new Error(`HTTP ${r.status} from ${new URL(url).hostname}`);
  return r.json();
}
function point(c) {
  const mid = (c.yes_bid?.close_dollars != null && c.yes_ask?.close_dollars != null)
    ? (parseFloat(c.yes_bid.close_dollars) + parseFloat(c.yes_ask.close_dollars)) / 2 : null;
  const p = parseFloat(c.price?.close_dollars ?? c.price?.previous_dollars ?? NaN);
  const v = Number.isFinite(p) && p > 0 ? p : mid;
  return v == null || !Number.isFinite(v) ? null : { t: c.end_period_ts * 1000, p: v };
}
async function seriesHistory(series, ticker, range) {
  const [span, interval] = RANGES[range] || RANGES["7D"];
  const end = Math.floor(Date.now() / 1000), start = end - span;
  const d = await getJSON(`${KALSHI}/series/${series}/markets/${encodeURIComponent(ticker)}/candlesticks?start_ts=${start}&end_ts=${end}&period_interval=${interval}`, 45);
  return (d.candlesticks || []).map(point).filter(Boolean);
}

export async function onRequestGet({ request }) {
  const q = new URL(request.url).searchParams;
  const series = q.get("series"), a = q.get("a"), b = q.get("b");
  const range = RANGES[q.get("range")] ? q.get("range") : "7D";
  if (!series || !a || !b) return Response.json({ error: "series, a, b required" }, { status: 400 });
  const out = { range, interval: (RANGES[range]||RANGES["7D"])[1], fetchedAt: new Date().toISOString(), a: [], b: [], predictor: null, errors: {} };
  await Promise.all([
    seriesHistory(series, a, range).then((v) => out.a = v).catch((e) => out.errors.a = String(e.message || e)),
    seriesHistory(series, b, range).then((v) => out.b = v).catch((e) => out.errors.b = String(e.message || e)),
  ]);
  // ESPN Matchup Predictor exists for NFL only (verified Dec 2026); NHL has none.
  const espnId = q.get("espnId");
  if (q.get("sport") === "nfl" && espnId) {
    try {
      const s = await getJSON(`https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event=${encodeURIComponent(espnId)}`, 300);
      if (s.predictor) out.predictor = {
        home: parseFloat(s.predictor.homeTeam?.gameProjection) / 100 || null,
        away: parseFloat(s.predictor.awayTeam?.gameProjection) / 100 || null,
      };
    } catch { /* predictor is optional */ }
  }
  return Response.json(out, { headers: { "Cache-Control": "public, max-age=30" } });
}
