#!/usr/bin/env python3
"""Automated daily NHL paper picks for David's Kalshi dashboard.

Variant v2-shrink070-gate (predeclared 2026-12-31, approved by both
Davids 2027-01-01; first scan 2027-01-02 12:03 ET; scan count 1):
model = 0.5 + (de-vigged estimate - 0.5) * 0.70, higher-model side,
logged only if modelProb >= 55% AND |modelProb - marketProb| >= 3pp
(marketProb = Kalshi mid, else last/ask/bid); otherwise recorded as a
NO EDGE skip (not a pick, not counted, retried on later scans).
NO ESTIMATE games are skipped, never invented, and retried later.
v1-shrink085 is KILLED (2026-12-31 verdict); no new v1 picks ever —
open v1 picks resolve as logged. Picks are logged for games starting
today through +2 days (ET) that have not started yet, deduped by game
id. Append-only log: public/picks.json; existing rows are never
rewritten except resolution fields and the one-time publication fill.
Resolution uses ESPN scoreboard final scores only; unverified stays
open. Paper-only: no orders, no login, no billing.

Kill criteria for v2 (verdict at 30 non-late resolved v2 picks, report
at 10/20, no tuning): kill if Brier worse than market on same picks,
log loss worse than flat 50% (0.693), or mean calibration error >10pp.
"""
import copy, json, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PICKS = ROOT / "public" / "picks.json"
BOARD = "https://kalshi-dashboard-f2g.pages.dev/api/board"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={}"
ET = ZoneInfo("America/New_York")
VARIANT = "v2-shrink070-gate"; SHRINK = 0.70
EDGE_MIN = 0.03; MODEL_MIN = 0.55; SCAN_COUNT = 1
FIRST_SCAN_DATE = date(2027, 1, 2)  # first v2 scan: 2027-01-02 12:03 ET

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kalshi-auto-picks/2.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def model(t):
    if t.get("estimate") is None: return None
    m = 0.5 + (t["estimate"] - 0.5) * SHRINK
    disagree = 0.03 if t.get("ask") is None else abs(t["estimate"] - t["ask"])
    u = min(0.15, 0.04 + disagree * 0.5)
    return m, u

def market_prob(t):
    if t.get("bid") is not None and t.get("ask") is not None:
        return (t["bid"] + t["ask"]) / 2
    return t.get("last") or t.get("ask") or t.get("bid")

def gate_passes(model_prob, market):
    """Predeclared v2 gate: model >=55% and |model-market| >=3pp."""
    return (market is not None and model_prob >= MODEL_MIN
            and abs(model_prob - market) >= EDGE_MIN)

def record_publication(sha):
    """Append a publication event anchoring picks to a public commit.
    pickedAt is self-reported; the public commit is the anchor (Finch
    ruling 2026-12-26). Picks already named in a publication event are
    already published — their rows are left exactly as logged (the
    2027-01-01 v1 picks were published pre-game via an event with rows
    unchanged; filling them now would falsely mark them late)."""
    log = json.loads(PICKS.read_text()); picks = log.setdefault("picks", [])
    already = {gid for ev in log.get("publications", [])
               for gid in ev.get("gameIds", [])}
    now = datetime.now(timezone.utc); newly = []
    for pk in picks:
        if pk.get("publishedAt") or pk["gameId"] in already: continue
        start = datetime.fromisoformat(pk["start"].replace("Z", "+00:00"))
        pk["publishedAt"] = now.isoformat(); pk["commitSha"] = sha
        pk["latePublished"] = now >= start
        newly.append(pk["gameId"])
    if not newly:
        print(json.dumps({"recordedPublication": None, "newlyPublished": 0,
                          "note": "no unpublished picks; no event appended"}))
        return 0
    log.setdefault("publications", []).append(
        {"publishedAt": now.isoformat(), "commitSha": sha, "gameIds": newly})
    log["updatedAt"] = now.isoformat()
    PICKS.write_text(json.dumps(log, indent=1) + "\n")
    print(json.dumps({"recordedPublication": sha, "newlyPublished": len(newly)}))
    return 0

def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--record-publication":
        return record_publication(sys.argv[2])
    dry = "--dry-run" in sys.argv[1:]
    log = json.loads(PICKS.read_text()) if PICKS.exists() else {"variant": VARIANT, "picks": []}
    if dry: log = copy.deepcopy(log)
    picks = log.setdefault("picks", [])
    known = {p["gameId"] for p in picks}
    now = datetime.now(timezone.utc); today_et = now.astimezone(ET).date()
    resolution_only = today_et < FIRST_SCAN_DATE
    board = get(BOARD)
    added, skipped, no_edge = [], [], []
    if not resolution_only:
        for g in board["sports"]["nhl"]["games"]:
            if g["id"] in known or not g.get("start"): continue
            start = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
            d = start.astimezone(ET).date()
            if not (today_et <= d <= today_et + timedelta(days=2)): continue
            if start <= now or (g.get("live") or {}).get("state") not in (None, "pre"): continue
            scored = [(model(t), t) for t in g["teams"]]
            if any(s[0] is None for s in scored):
                skipped.append({"gameId": g["id"], "game": " @ ".join(t["code"] for t in g["teams"]),
                                "start": g["start"], "reason": "NO ESTIMATE"}); continue
            (m, u), t = max(scored, key=lambda s: s[0][0])
            market = market_prob(t)
            if not gate_passes(m, market):
                no_edge.append({"gameId": g["id"], "game": " @ ".join(x["code"] for x in g["teams"]),
                                "start": g["start"], "reason": "NO EDGE",
                                "pickSide": t["code"], "modelProb": round(m, 4),
                                "marketProb": None if market is None else round(market, 4),
                                "edge": None if market is None else round(m - market, 4)})
                continue
            pick = {"gameId": g["id"], "espnId": g.get("espnId"), "date": str(d), "start": g["start"],
                    "game": " @ ".join(x["code"] for x in g["teams"]),
                    "teams": [x["code"] for x in g["teams"]], "pick": t["code"], "ticker": t["ticker"],
                    "modelProb": round(m, 4), "uncertainty": round(u, 4),
                    "estimate": round(t["estimate"], 4), "price": market,
                    "marketProb": round(market, 4), "edge": round(m - market, 4),
                    "ask": t.get("ask"),
                    "variant": VARIANT, "pickedAt": now.isoformat(), "status": "open",
                    "outcome": None, "resolvedAt": None, "finalScore": None,
                    "publishedAt": None, "commitSha": None, "latePublished": None}
            picks.append(pick); added.append(pick)
    # Resolution: ESPN finals for open picks whose start has passed.
    # Applies to open v1 picks exactly as logged; never guesses.
    resolved = []
    open_past = [p for p in picks if p["status"] == "open"
                 and datetime.fromisoformat(p["start"].replace("Z", "+00:00")) < now - timedelta(hours=3)]
    for date_str in sorted({p["date"].replace("-", "") for p in open_past}):
        try: events = get(ESPN.format(date_str)).get("events", [])
        except Exception as e: print(f"ESPN {date_str} failed: {e}", file=sys.stderr); continue
        for p in [x for x in open_past if x["date"].replace("-", "") == date_str]:
            ev = next((e for e in events if str(e.get("id")) == str(p.get("espnId"))), None)
            if not ev: continue
            comp = (ev.get("competitions") or [{}])[0]
            if not (ev.get("status") or {}).get("type", {}).get("completed"): continue
            scores = {c["team"]["abbreviation"]: int(c["score"]) for c in comp.get("competitors", [])}
            if p["pick"] not in scores or len(scores) != 2: continue
            opp = [c for c in scores if c != p["pick"]][0]
            if scores[p["pick"]] == scores[opp]: continue  # never guess
            p["outcome"] = "win" if scores[p["pick"]] > scores[opp] else "loss"
            p["status"] = "resolved"; p["resolvedAt"] = now.isoformat()
            p["finalScore"] = " · ".join(f"{c} {s}" for c, s in scores.items())
            resolved.append(p)
    # Record skips append-only (deduped per game+reason+scan date ET);
    # skipped games stay unknown to `known`, so later scans retry them.
    scan_date = str(today_et)
    skip_log = log.setdefault("skips", [])
    seen_skips = {(s.get("gameId"), s.get("reason"), s.get("scanDate")) for s in skip_log}
    new_skips = 0
    for s in skipped + no_edge:
        key = (s["gameId"], s["reason"], scan_date)
        if key in seen_skips: continue
        skip_log.append({**s, "variant": VARIANT, "scanDate": scan_date,
                         "scannedAt": now.isoformat()})
        seen_skips.add(key); new_skips += 1
    log["variant"] = VARIANT
    log["activeVariant"] = {"id": VARIANT, "shrink": SHRINK, "edgeMin": EDGE_MIN,
                            "modelMin": MODEL_MIN, "scanCount": SCAN_COUNT,
                            "predeclared": "2026-12-31", "approved": "2027-01-01 (both Davids)",
                            "firstScan": "2027-01-02T12:03 America/New_York",
                            "verdictAt": 30,
                            "killCriteria": ["Brier worse than market on same picks",
                                             "log loss worse than flat 50% (0.693)",
                                             "mean calibration error >10pp"]}
    log["updatedAt"] = now.isoformat()
    log["lastRunSkippedNoEstimate"] = skipped
    log["lastRunSkippedNoEdge"] = no_edge
    if not dry:
        PICKS.write_text(json.dumps(log, indent=1) + "\n")
    print(json.dumps({"dryRun": dry, "variant": VARIANT, "scanCount": SCAN_COUNT,
                      "resolutionOnly": resolution_only,
                      "added": len(added), "resolved": len(resolved),
                      "skippedNoEstimate": len(skipped), "skippedNoEdge": len(no_edge),
                      "newSkipsRecorded": new_skips, "totalPicks": len(picks),
                      "newPicks": [f"{p['date']} {p['game']} -> {p['pick']} {p['modelProb']:.1%}" for p in added],
                      "skipped": [s["game"] for s in skipped],
                      "noEdge": [s["game"] for s in no_edge]}, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
