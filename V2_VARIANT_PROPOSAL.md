# Kalshi auto-picks v2 — PREDECLARED, approved, implemented

Status: PREDECLARED Dec 31, 2026; approved by both Davids Jan 1, 2027 (David approved as drafted Dec 31 pending Finchi's David; Finchi's David approved as drafted Jan 1). Implemented Jan 1, 2027 in `scripts/auto_picks.py` and the dashboard variant table. First v2 scan: Jan 2, 2027, 12:03 PM ET (daily midday scan, scan count 1); no v2 picks logged before that scan, and no new v1 picks ever. v1-shrink085 is KILLED (34 eligible, 18-16; Brier 0.2360 vs market 0.2334 fail; calibration 12pp vs 10pp limit fail; log loss 0.664 pass). No tuning v1; open v1 picks resolve as logged from ESPN finals only.

## Hypothesis
v1 shrank de-vigged book estimates toward 50% by 0.85 and picked every game. Failure mode was calibration/Brier, not direction: probabilities were systematically too confident relative to outcomes, and picking near-coin-flip games added noise where model had no edge. A stronger shrink plus an edge/uncertainty gate should improve calibration and Brier vs market, at cost of fewer picks.

## Change from v1 (exactly one variant, predeclared)
- Name: `v2-shrink070-gate`
- Probability: `0.5 + (estimate - 0.5) * 0.70` (vs 0.85)
- Gate: log a pick only if |modelProb - marketProb| >= 3pp AND modelProb >= 55% for picked side; otherwise record as NO EDGE skip (not a pick, not counted)
- Everything else unchanged: NHL only, higher model prob side, NO ESTIMATE skipped/retried, append-only log, publication events, resolve only ESPN finals, late-published excluded, paper-only

## Scan / window
- Daily midday ET scan as now, games that day + next day listed on board
- Trial window: starts first scan after both Davids approve — Jan 2, 2027, 12:03 PM ET; verdict at 30 non-late resolved v2 picks (report at 10/20, no verdict/tuning before 30)
- Scan count: 1 (one combination tried)

## Kill criteria (any one fails at 30 = kill v2)
1. Brier worse than market Brier on same picks
2. Log loss worse than flat 50% (0.693)
3. Mean calibration error > 10pp
Same three as v1, unchanged, so verdicts comparable.

## Guardrails
Future picks only; v1 rows never rewritten; variant field distinguishes; if gate yields <1 pick/day average over first 14 days, report sparsity — do not loosen gate mid-trial.
