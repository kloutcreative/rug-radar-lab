# RR2-CF pre-registration: FROZEN 2026-12-16T23:25:35Z

- `rr2_experiment_config.json` sha256 `bfef4ccdb69824d9507f6cfa0b5139bdd047360a6ecef02bf0616fbd3859a396`
- `signals.py` (rr2-signals-1) sha256 `df8beb3c8613ecd262e5bf5549bfe658f7d28d766cfcd84952e783fb9f79f2ae`
- Registered **before any outcome data was viewed**. At this moment RR1-CF had been collecting for about 40 minutes. No outcome had been labeled, and no RR1 performance was read (only row counts and collector health).
- Version control: TradingLab's git can't commit from Claude's side yet (the Mac folder blocks the file deletes git needs). The UTC stamp and hashes above are the tamper-evidence instead. If either file changes, its hash changes and it's a new experiment.

## The question
With the primary exit X1, does **COMBINED** (rug filter AND opportunity rule) beat **AVOID_ONLY** (rug filter alone) on net P/L per eligible opportunity, after costs, paired by token?

## Signals (full formulas and rationale in the config)
| Signal | Formula (window S_a → D) | Strong | Moderate | Min data | Evidence |
|---|---|---|---|---|---|
| EFF: curve progress per trade | (mcap_D − mcap_a) / (dB + dS) | ≥ $75/trade | ≥ $30/trade | ≥ 5 trades | Backed for graduation (arXiv 2602.14860), not for profit |
| PRES: net buy pressure | dB / (dB + dS) | 0.65–0.92 | 0.55–0.65 | ≥ 8 trades | Sound but untested; > 0.92 = weak (bot / honeypot pattern) |
| BREADTH: holders per buy | totalHolders_D / buys_h1_D | ≥ 0.60 | ≥ 0.35 | ≥ 10 buys | Sound but untested; a labeled proxy for non-bot share |

Score = 100 × mean(points), with strong = 1, moderate = 0.5, weak = 0. It **passes at ≥ 66.6 with no signal missing.** Any missing signal makes the opportunity UNVERIFIED, which can never be a candidate.

Combined: SKETCHY → **AVOID**; UNVERIFIED data → **UNVERIFIED**; filter passes and opportunity passes → **CANDIDATE**; filter passes, opportunity doesn't → **WATCH**.

## Arms
CONTROL, AVOID_ONLY, MOMENTUM_ONLY (RR1 A3), EFF_ONLY, PRES_ONLY, BREADTH_ONLY, OPPORTUNITY_ONLY, COMBINED. Diagnostic: AVOID+each signal, COMBINED−each signal.

All arms use the same complete-data universe. Each arm × exit gets its own $50 bankroll, $5 positions and at most 5 open at once. Fill luck (failed transactions) is seeded per token, so every arm gets the same luck on the same coin. Primary exit X1, secondary X2. Stress test: 2× slippage.

## Outcomes
CONFIRMED_RUG (RugCheck `rugged` on the +60 min re-check), COLLAPSE_90, VANISHED, ALIVE, UNRESOLVED. RUNNER = max price ≥ 2× the entry fill within 60 min.

## Schedule
- Evaluation: 2026-12-17 → 12-24 UTC.
- Validation: 12-24 → 12-31 UTC, untouched until then.
- Daily checkpoints show health only. One evaluation read on 12-24, one validation read on 12-31.
- No early stopping for success.
- Labels: INSUFFICIENT DATA (< 50) / INCONCLUSIVE / PROMISING / VALIDATED IN SIMULATION / NO DEMONSTRATED EDGE.
