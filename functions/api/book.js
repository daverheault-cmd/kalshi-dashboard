// GET /api/book?a=TICKER&b=TICKER — order-book depth + recent trades, server-side.
// Public Kalshi endpoints only, no auth. Edge-cached ~4s so 5s client polls
// for the selected game are shared across viewers.
const KALSHI = "https://api.elections.kalshi.com/trade-api/v2";
async function getJSON(url) {
  const r = await fetch(url, { headers: { "User-Agent": "kalshi-dashboard/1.0", Accept: "application/json" },
    cf: { cacheTtl: 4, cacheEverything: true } });
  if (r.status === 429) { const e = new Error("rate-limited"); e.status = 429; throw e; }
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}
const levels = (arr) => (arr || []).map(([p, q]) => [parseFloat(p), parseFloat(q)])
  .filter(([p, q]) => Number.isFinite(p) && Number.isFinite(q) && q > 0)
  .sort((x, y) => x[0] - y[0]);
async function one(ticker) {
  const [book, trades] = await Promise.all([
    getJSON(`${KALSHI}/markets/${encodeURIComponent(ticker)}/orderbook?depth=100`),
    getJSON(`${KALSHI}/markets/trades?ticker=${encodeURIComponent(ticker)}&limit=1000`),
  ]);
  const ob = book.orderbook_fp || {};
  return {
    ticker,
    yesBids: levels(ob.yes_dollars),           // bids to buy Yes
    noBids: levels(ob.no_dollars),             // bids to buy No (= asks on Yes at 1-p)
    trades: (trades.trades || []).map((t) => ({
      id: t.trade_id || null,
      t: t.created_time, yes: parseFloat(t.yes_price_dollars),
      no: t.no_price_dollars != null ? parseFloat(t.no_price_dollars) : null,
      count: parseFloat(t.count_fp), taker: t.taker_side || null,
      dollars: parseFloat(t.yes_price_dollars) * parseFloat(t.count_fp),
    })).filter((t) => Number.isFinite(t.yes) && Number.isFinite(t.count)),
  };
}
export async function onRequestGet({ request }) {
  const q = new URL(request.url).searchParams;
  const a = q.get("a"), b = q.get("b");
  if (!a || !b) return Response.json({ error: "a, b required" }, { status: 400 });
  const out = { fetchedAt: new Date().toISOString(), a: null, b: null, errors: {} };
  let rateLimited = false;
  await Promise.all([["a", a], ["b", b]].map(async ([k, ticker]) => {
    try { out[k] = await one(ticker); }
    catch (e) { out.errors[k] = String(e.message || e); if (e.status === 429) rateLimited = true; }
  }));
  return Response.json(out, { status: rateLimited && !out.a && !out.b ? 429 : 200,
    headers: { "Cache-Control": "public, max-age=0, s-maxage=4, stale-while-revalidate=10" } });
}
