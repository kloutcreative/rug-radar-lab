"""RR1 scoreboard. Every number is SIMULATED (paper). python -m rugradar_eval.report --db rr1.sqlite [--json]"""
from __future__ import annotations

import argparse, json, random, sqlite3, statistics

from .sim import ARMS, STRATS, arm_passes

MIN_N = 50


def boot_ci(xs, n=2000, seed=1):
    if len(xs) < 2:
        return None
    r = random.Random(seed)
    means = sorted(statistics.fmean(r.choices(xs, k=len(xs))) for _ in range(n))
    return round(means[int(0.025 * n)], 3), round(means[int(0.975 * n)], 3)


def max_drawdown(pnls, start=50.0):
    eq, peak, dd = start, start, 0.0
    for p in pnls:
        eq += p; peak = max(peak, eq); dd = max(dd, (peak - eq) / peak if peak else 0)
    return round(100 * dd, 1)


def trade_stats(rows):
    nets = [p - c for c, p in rows]
    if not nets:
        return {"n": 0}
    wins = [x for x in nets if x > 0]; losses = [x for x in nets if x <= 0]
    streak = cur = 0
    for x in nets:
        cur = cur + 1 if x <= 0 else 0; streak = max(streak, cur)
    return {"n": len(nets), "win_rate": round(len(wins) / len(nets), 3), "mean_net": round(statistics.fmean(nets), 3),
            "median_net": round(statistics.median(nets), 3), "total_net": round(sum(nets), 2),
            "avg_win": round(statistics.fmean(wins), 3) if wins else None,
            "avg_loss": round(statistics.fmean(losses), 3) if losses else None,
            "profit_factor": round(sum(wins) / -sum(losses), 2) if losses and sum(losses) < 0 else None,
            "max_drawdown_pct": max_drawdown(nets), "longest_losing_streak": streak, "mean_ci95": boot_ci(nets),
            "top3_share_of_profit": round(sum(sorted(wins, reverse=True)[:3]) / sum(wins), 2) if wins else None,
            "label": "INSUFFICIENT DATA" if len(nets) < MIN_N else "PRELIMINARY"}


def build(db, run_id=None):
    c = sqlite3.connect(db)
    run_id = run_id or c.execute("SELECT run_id FROM runs ORDER BY started_ms DESC LIMIT 1").fetchone()[0]
    out = {"run_id": run_id, "label": "SIMULATED", "universe": {}, "arms": {}, "filters": {}}
    q = lambda s, *a: c.execute(s, a).fetchall()
    out["universe"] = {
        "tokens_seen": q("SELECT COUNT(*) FROM tokens WHERE run_id=?", run_id)[0][0],
        "skipped_capacity": q("SELECT COUNT(*) FROM tokens WHERE run_id=? AND status='skipped_capacity'", run_id)[0][0],
        "decided": q("SELECT COUNT(*) FROM decisions WHERE run_id=?", run_id)[0][0],
        "with_price": q("SELECT COUNT(*) FROM decisions WHERE run_id=? AND price IS NOT NULL", run_id)[0][0],
        "verdicts": dict(q("SELECT verdict, COUNT(*) FROM decisions WHERE run_id=? GROUP BY verdict", run_id)),
        "outcomes": dict(q("SELECT o.label, COUNT(*) FROM outcomes o JOIN decisions d USING(mint) WHERE d.run_id=? GROUP BY o.label", run_id)),
    }
    for arm in ARMS:
        for strat in STRATS:
            closed = q("SELECT cost_usd, proceeds_usd FROM trades WHERE run_id=? AND arm=? AND strat=? AND status='closed' ORDER BY exit_ms", run_id, arm, strat)
            st = trade_stats(closed)
            st["failed_tx"] = q("SELECT COUNT(*) FROM trades WHERE run_id=? AND arm=? AND strat=? AND status='failed_tx'", run_id, arm, strat)[0][0]
            st["open"] = q("SELECT COUNT(*) FROM trades WHERE run_id=? AND arm=? AND strat=? AND status IN ('open','pending')", run_id, arm, strat)[0][0]
            st["fees_lost_to_failed_tx"] = round(0.05 * st["failed_tx"], 2)
            out["arms"][f"{arm}|{strat}"] = st
    # Filter quality on labeled tokens: did the arm skip the collapses, and what runners did it miss?
    lab = q("SELECT d.score_json, o.label, o.max_mult FROM decisions d JOIN outcomes o USING(mint) WHERE d.run_id=? AND d.price IS NOT NULL", run_id)
    bad = [(json.loads(s), m) for s, l, m in lab if l in ("COLLAPSE_90", "VANISHED")]
    runners = [(json.loads(s), m) for s, l, m in lab if l == "ALIVE" and (m or 0) >= 2]
    for arm in ARMS:
        if arm == "A0_all":
            continue
        avoided = sum(1 for s, _ in bad if not arm_passes(arm, s))
        missed = sum(1 for s, _ in runners if not arm_passes(arm, s))
        out["filters"][arm] = {"collapses_seen": len(bad), "collapses_avoided_pct": round(100 * avoided / len(bad), 1) if bad else None,
                               "runners_seen": len(runners), "runners_rejected_pct": round(100 * missed / len(runners), 1) if runners else None,
                               "label": "INSUFFICIENT DATA" if len(bad) + len(runners) < MIN_N else "PRELIMINARY"}
    return out


def cli():
    ap = argparse.ArgumentParser(); ap.add_argument("--db", default="rr1.sqlite"); ap.add_argument("--run-id"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(); r = build(a.db, a.run_id)
    if a.json:
        print(json.dumps(r, indent=1)); return
    print(f"RR1 {r['run_id']}  (SIMULATED, paper only)\nUniverse: {r['universe']}")
    for k, v in r["arms"].items():
        print(f"  {k:42s} n={v['n']:<4} win={v.get('win_rate')} mean={v.get('mean_net')} CI={v.get('mean_ci95')} dd={v.get('max_drawdown_pct')}% "
              f"failed={v['failed_tx']} open={v['open']}  [{v.get('label', 'INSUFFICIENT DATA')}]")
    for k, v in r["filters"].items():
        print(f"  filter {k:28s} {v}")


if __name__ == "__main__":
    cli()
