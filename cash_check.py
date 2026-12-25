"""CASH CHECK: a second, separate grader for RR2-CF. SIMULATED, paper only.

Why: the original grader sells at the last shown price without asking whether the pool held any
money. On Dec 24 it scored a rug pull (pool $20,995 -> $7.06) as a $95,505 win.

What it does: takes the exact trades the original grader takes (same coins, entries, exits, fill luck)
and limits every sale to what the pool could pay at that moment. It changes nothing in rr2/ or grade.py.

Rules fixed 2026-12-24, after seeing week 1 and before any week 2 result was viewed:
  1. Cash in the pool = half the reported liquidity. Payout = g*c/(g+c), g = original payout, c = that cash.
  2. Trades whose exit has no reported liquidity can't be checked. They are counted, not scored.
  3. ALL = every checkable trade. TRADABLE = only coins showing $1,000+ liquidity at the buy.
  4. Verdict uses TRADABLE, exit X1: under 50 trades = NOT ENOUGH TRADES. REAL PROFIT needs a 95% range
     above zero AND a profit without the best 3 trades. Anything else = NO PROOF OF PROFIT.
Week 1 is where the flaw was found, so its numbers are a diagnosis. Week 2 is the test.

    python cash_check.py evaluation | validation
"""
import json, os, statistics, sys
from datetime import datetime, timezone

from rr2 import evaluate as E

RR1 = "https://rr1-collector.micahsashington1.workers.dev"
RR2 = "https://rr2-collector.micahsashington1.workers.dev"
READY = {"evaluation": "2026-12-24T01:05:00+00:00", "validation": "2026-12-31T01:05:00+00:00"}
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
ARMS = ["CONTROL", "AVOID_ONLY", "OPPORTUNITY_ONLY", "COMBINED"]
EXIT, MIN_N, MIN_ENTRY_LIQ = "X1_quick", 50, 1000.0


def payout(gross, liq):
    """Most a sale can bring in from a pool showing `liq` dollars of liquidity."""
    c = max(0.0, liq) / 2
    return gross * c / (gross + c) if gross > 0 and c > 0 else 0.0


def check(tok, p):
    """One trade -> (original net, cashable net or None if unknown, liquidity at buy, liquidity at sale)."""
    raw = p["proceeds"] - p["cost"]
    entry = next((o for o in tok["obs"] if o["price"]), {})
    if p["status"] != "closed":
        return raw, raw, entry.get("liq"), None
    # The sale happens at the last priced look at or before the exit time in checkpoint order.
    at = next((o for o in tok["obs"] if o["t_ms"] == p["exit_ms"]), {})
    if not at.get("price"):
        at = next((o for o in reversed(tok["obs"]) if o["price"]), {})
    liq = at.get("liq")
    if p["proceeds"] > 0 and liq is None:
        return raw, None, entry.get("liq"), None
    return raw, payout(p["proceeds"], liq or 0.0) - p["cost"], entry.get("liq"), liq


def stats(rows):
    """rows: (entry_ms, net, closed)"""
    nets = [r[1] for r in rows]
    if not nets:
        return {"trades": 0, "verdict": "NOT ENOUGH TRADES"}
    n = sum(1 for r in rows if r[2])
    ci = E.block_boot([(t, v) for t, v, _ in rows], statistics.fmean)
    wo3 = sum(sorted(nets, reverse=True)[3:])
    v = "NOT ENOUGH TRADES" if n < MIN_N else "REAL PROFIT" if ci and ci[0] > 0 and wo3 > 0 else "NO PROOF OF PROFIT"
    return {"trades": n, "failed_buys": len(nets) - n, "win_rate": round(sum(x > 0 for x in nets) / len(nets), 3),
            "total_usd": round(sum(nets), 2), "per_trade_usd": round(statistics.fmean(nets), 3),
            "range95_per_trade": ci, "total_without_best3": round(wo3, 2), "verdict": v}


def grade(rr1, rr2, period):
    P = E.params()
    toks, _ = E.build_tokens(rr1, rr2, period)
    el = [t for t in toks if t["eligible"]]
    out = {}
    for a in ARMS:
        c = [(t, E.trade_path(t["mint"], t["obs"], EXIT, P)) for t in el if E.arms_for(t)[a]]
        taken, _ = E.run_bankroll([(t, p) for t, p in c if p])
        every, tradable, unknown, drained, raw = [], [], 0, 0, 0.0
        for t, p in taken:
            r, net, l0, l1 = check(t, p)
            raw += r
            closed = p["status"] == "closed"
            if net is None:
                unknown += 1; continue
            row = (p["entry_ms"], net, closed)
            every.append(row)
            if l0 is not None and l0 >= MIN_ENTRY_LIQ:
                tradable.append(row)
                drained += bool(closed and (l1 or 0) < 0.1 * l0)
        out[a] = {"original_total_usd": round(raw, 2), "ALL": stats(every), "TRADABLE": stats(tradable),
                  "pools_drained_before_sale": drained, "could_not_check": unknown}
    return out


def main(period):
    if datetime.now(timezone.utc) < datetime.fromisoformat(READY[period]):
        print(f"{period}: not time yet"); return
    path = os.path.join(OUT, f"cash_check_{period}.json")
    if os.path.exists(path):
        print(f"{period}: already graded, results are final"); return
    r = {"period": period, "label": "SIMULATED / paper only", "note": "Diagnosis only: the flaw was found on this week" if period == "evaluation" else "The test week",
         "graded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "arms": grade(E.fetch(RR1, "rr1"), E.fetch(RR2, "rr2"), period)}
    json.dump(r, open(path, "w"), indent=1)
    print(json.dumps(r, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
