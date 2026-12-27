#!/usr/bin/env python3
"""Automated daily NHL paper picks for David's Kalshi dashboard.

Rule (predeclared 2026-12-24): every NHL game gets exactly one paper pick —
the team with the higher model probability under variant v1-shrink085
(model = 0.5 + (de-vigged estimate - 0.5) * 0.85). Games with no estimate
are skipped (NO ESTIMATE, never invented) and retried on later runs.
Picks are logged for games starting today through +2 days (ET) that have
not started yet, deduped by game id. Append-only log: public/picks.json.
Resolution uses ESPN scoreboard final scores only; unverified stays open.
Paper-only: no orders, no login, no billing.
"""
import json, sys, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
PICKS = ROOT / "public" / "picks.json"
BOARD = "https://kalshi-dashboard-f2g.pages.dev/api/board"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={}"
ET = ZoneInfo("America/New_York")
VARIANT = "v1-shrink085"; SHRINK = 0.85

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kalshi-auto-picks/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def model(t):
    if t.get("estimate") is None: return None
    m = 0.5 + (t["estimate"] - 0.5) * SHRINK
    disagree = 0.03 if t.get("ask") is None else abs(t["estimate"] - t["ask"])
    u = min(0.15, 0.04 + disagree * 0.5)
    return m, u

def record_publication(sha):
    """Append a publication event anchoring picks to a public commit.
    pickedAt is self-reported; the public commit is the anchor (Finch ruling
    2026-12-26). Existing pick rows are never rewritten except to fill
    publishedAt/commitSha/latePublished once, when first published."""
    log = json.loads(PICKS.read_text()); picks = log.setdefault("picks", [])
    now = datetime.now(timezone.utc); newly = []
    for pk in picks:
        if pk.get("publishedAt"): continue
        start = datetime.fromisoformat(pk["start"].replace("Z", "+00:00"))
        pk["publishedAt"] = now.isoformat(); pk["commitSha"] = sha
        pk["latePublished"] = now >= start
        newly.append(pk["gameId"])
    log.setdefault("publications", []).append(
        {"publishedAt": now.isoformat(), "commitSha": sha, "gameIds": newly})
    log["updatedAt"] = now.isoformat()
    PICKS.write_text(json.dumps(log, indent=1) + "\n")
    print(json.dumps({"recordedPublication": sha, "newlyPublished": len(newly)}))
    return 0

def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--record-publication":
        return record_publication(sys.argv[2])
    log = json.loads(PICKS.read_text()) if PICKS.exists() else {"variant": VARIANT, "picks": []}
    picks = log.setdefault("picks", [])
    known = {p["gameId"] for p in picks}
    now = datetime.now(timezone.utc); today_et = now.astimezone(ET).date()
    board = get(BOARD)
    added, skipped = [], []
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
        price = (t["bid"] + t["ask"]) / 2 if t.get("bid") is not None and t.get("ask") is not None else (t.get("last") or t.get("ask") or t.get("bid"))
        pick = {"gameId": g["id"], "espnId": g.get("espnId"), "date": str(d), "start": g["start"],
                "game": " @ ".join(x["code"] for x in g["teams"]),
                "teams": [x["code"] for x in g["teams"]], "pick": t["code"], "ticker": t["ticker"],
                "modelProb": round(m, 4), "uncertainty": round(u, 4),
                "estimate": round(t["estimate"], 4), "price": price, "ask": t.get("ask"),
                "variant": VARIANT, "pickedAt": now.isoformat(), "status": "open",
                "outcome": None, "resolvedAt": None, "finalScore": None,
                "publishedAt": None, "commitSha": None, "latePublished": None}
        picks.append(pick); added.append(pick)
    # Resolution: ESPN finals for open picks whose start has passed.
    resolved = []
    open_past = [p for p in picks if p["status"] == "open"
                 and datetime.fromisoformat(p["start"].replace("Z", "+00:00")) < now - timedelta(hours=3)]
    for date in sorted({p["date"].replace("-", "") for p in open_past}):
        try: events = get(ESPN.format(date)).get("events", [])
        except Exception as e: print(f"ESPN {date} failed: {e}", file=sys.stderr); continue
        for p in [x for x in open_past if x["date"].replace("-", "") == date]:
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
    log["updatedAt"] = now.isoformat(); log["lastRunSkippedNoEstimate"] = skipped
    PICKS.write_text(json.dumps(log, indent=1) + "\n")
    print(json.dumps({"added": len(added), "resolved": len(resolved),
                      "skippedNoEstimate": len(skipped), "totalPicks": len(picks),
                      "newPicks": [f"{p['date']} {p['game']} -> {p['pick']} {p['modelProb']:.1%}" for p in added],
                      "skipped": [s["game"] for s in skipped]}, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
