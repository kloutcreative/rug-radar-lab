"""RR2-CF evaluation (SIMULATED, paper only). Rules are frozen in rr2_experiment_config.json.

    python -m rr2.evaluate --rr1 https://rr1-collector.micahsashington1.workers.dev \
                           --rr2 https://rr2-collector.micahsashington1.workers.dev --period evaluation [--json]
Periods: shakedown (before 2026-12-17), evaluation, validation, all.
"""
from __future__ import annotations

import argparse, hashlib, json, os, random, statistics
from datetime import datetime, timezone

from rugradar_eval import score as rr
from rugradar_eval.sim import Position, arm_passes, open_fill, sell_value, step_position
from . import signals as S

HERE = os.path.dirname(__file__)
CFG = json.load(open(os.path.join(HERE, "rr2_experiment_config.json")))
EX = CFG["execution"]
PRIMARY = CFG["arms"]["primary"]
DIAG = CFG["arms"]["diagnostic"]
ALL_ARMS = PRIMARY + DIAG
EXITS = ["X1_quick", "X2_house_money"]
WINDOW_MS = 62 * 60 * 1000


def ts(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


PERIODS = {"shakedown": (0, ts(CFG["schedule"]["evaluation_period_utc"][0])),
           "evaluation": tuple(ts(x) for x in CFG["schedule"]["evaluation_period_utc"]),
           "validation": tuple(ts(x) for x in CFG["schedule"]["validation_period_utc"]),
           "all": (0, 10**15)}


def params(stress=False):
    p = {"buy_slippage": EX["buy_slippage"], "sell_slippage": EX["sell_slippage"], "fee_rate": EX["fee_rate_each_side"],
         "network_fee_usd": EX["network_fee_usd"], "buy_fail_prob": EX["buy_fail_prob"], "max_missing_obs": EX["max_missing_obs_writeoff"]}
    if stress:
        p["buy_slippage"] *= 2; p["sell_slippage"] *= 2
    return p


def arms_for(t):
    """Arm membership for one eligible token row."""
    sig, v, s = t["sig"], t["verdict"], t["rr"]
    ok = lambda n: sig["signals"][n]["level"] in ("strong", "moderate")
    avoid = v in ("CAREFUL", "NO RED FLAGS")
    opp = sig["opp"] == "PASS"
    m = {"CONTROL": True, "AVOID_ONLY": avoid, "MOMENTUM_ONLY": arm_passes("A3_momentum", s),
         "EFF_ONLY": ok("EFF"), "PRES_ONLY": ok("PRES"), "BREADTH_ONLY": ok("BREADTH"),
         "OPPORTUNITY_ONLY": opp, "COMBINED": avoid and opp}
    for n in S.SIGNALS:
        m[f"AVOID+{n}"] = avoid and ok(n)
        m[f"COMBINED-{n}"] = avoid and S.opp_without(sig, n)
    return m


def trade_path(mint, obs, exit_name, P):
    """Deterministic per (token, exit): identical fill luck across arms so comparisons are paired."""
    seed = int(hashlib.sha256(f"{EX['seed']}|{mint}|{exit_name}".encode()).hexdigest()[:12], 16)
    rng = random.Random(seed)
    entry = next((o for o in obs if o["price"]), None)
    if entry is None:
        return None
    res = open_fill(entry["price"], EX["position_usd"], P, rng)
    if res["failed"]:
        return {"entry_ms": entry["t_ms"], "exit_ms": entry["t_ms"], "cost": P["network_fee_usd"], "proceeds": 0.0, "status": "failed_tx", "max_mult": None}
    pos = Position(entry_px=entry["price"], tokens=res["tokens"])
    proceeds, done, exit_ms = 0.0, False, None
    mx = max([o["price"] for o in obs if o["price"]] or [entry["price"]]) / entry["price"]
    for o in obs:
        if o["k"] <= entry["k"]:
            continue
        done, add, why = step_position(exit_name, pos, o["price"], (o["k"] - entry["k"]) * 60, P)
        proceeds += add
        if done:
            exit_ms = o["t_ms"]; break
    if not done:
        last = next((o["price"] for o in reversed(obs) if o["price"]), None)
        proceeds += sell_value(last, pos.tokens, P) if last else 0.0
        exit_ms = obs[-1]["t_ms"]
    return {"entry_ms": entry["t_ms"], "exit_ms": exit_ms, "cost": res["cost"], "proceeds": proceeds, "status": "closed", "max_mult": mx}


def run_bankroll(cands):
    """Chronological $50 bankroll with <= 5 concurrent positions. cands: list of (token, path)."""
    cash, open_, taken, skipped = float(EX["bankroll_usd"]), [], [], 0
    for tok, p in sorted(cands, key=lambda x: x[1]["entry_ms"]):
        still = []
        for q in open_:
            if q["exit_ms"] <= p["entry_ms"]:
                cash += q["proceeds"]
            else:
                still.append(q)
        open_ = still
        if len(open_) >= EX["max_concurrent_positions"] or cash < p["cost"]:
            skipped += 1; continue
        cash -= p["cost"]
        if p["status"] == "failed_tx":
            taken.append((tok, p)); continue
        open_.append(p); taken.append((tok, p))
    return taken, skipped


def block_boot(rows, stat, n=5000, seed=20261217):
    """rows: list of (time_ms, value). Resample 1-hour blocks with replacement."""
    if len(rows) < 2:
        return None
    blocks = {}
    for t, v in rows:
        blocks.setdefault(t // 3_600_000, []).append(v)
    keys = list(blocks)
    r = random.Random(seed)
    vals = []
    for _ in range(n):
        sample = [x for k in r.choices(keys, k=len(keys)) for x in blocks[k]]
        if sample:
            vals.append(stat(sample))
    vals.sort()
    return round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)


def label(n, mean, lo):
    if n < 50:
        return "INSUFFICIENT DATA"
    if lo is not None and lo > 0 and mean > 0:
        return "PROMISING"
    return "INCONCLUSIVE"


def metrics(taken, skipped, n_eligible):
    nets = [p["proceeds"] - p["cost"] for _, p in taken]
    closed = [p for _, p in taken if p["status"] == "closed"]
    if not nets:
        return {"n": 0, "eligible": n_eligible, "label": "INSUFFICIENT DATA"}
    wins, losses = [x for x in nets if x > 0], [x for x in nets if x <= 0]
    eq = peak = float(EX["bankroll_usd"]); dd = 0.0; streak = cur = 0
    for x in nets:
        eq += x; peak = max(peak, eq); dd = max(dd, (peak - eq) / peak)
        cur = cur + 1 if x <= 0 else 0; streak = max(streak, cur)
    srt = sorted(nets, reverse=True)
    ci = block_boot([(p["entry_ms"], p["proceeds"] - p["cost"]) for _, p in taken], statistics.fmean)
    return {"n": len(closed), "attempts": len(nets), "eligible": n_eligible, "acceptance_rate": round(len(nets) / n_eligible, 3) if n_eligible else None,
            "capacity_skips": skipped, "win_rate": round(len(wins) / len(nets), 3), "mean_net": round(statistics.fmean(nets), 3),
            "median_net": round(statistics.median(nets), 3), "total_net": round(sum(nets), 2),
            "per_eligible_opportunity": round(sum(nets) / n_eligible, 4) if n_eligible else None,
            "bankroll_return_pct": round(100 * sum(nets) / EX["bankroll_usd"], 1), "max_drawdown_pct": round(100 * dd, 1),
            "profit_factor": round(sum(wins) / -sum(losses), 2) if losses and sum(losses) < 0 else None,
            "avg_win": round(statistics.fmean(wins), 3) if wins else None, "avg_loss": round(statistics.fmean(losses), 3) if losses else None,
            "worst": round(min(nets), 3), "longest_losing_streak": streak,
            "costs_usd": round(sum(p["cost"] for _, p in taken) - EX["position_usd"] * len(closed), 2),
            "failed_tx_rate": round(sum(1 for _, p in taken if p["status"] == "failed_tx") / len(nets), 3),
            "top_winner_share": round(sum(srt[:3]) / sum(wins), 2) if wins else None,
            "total_without_top1/3/5": [round(sum(srt[k:]), 2) for k in (1, 3, 5)],
            "mean_ci95": ci, "label": label(len(closed), statistics.fmean(nets), ci[0] if ci else None)}


def build_tokens(rr1, rr2, period):
    lo, hi = PERIODS[period]
    snaps = {s["mint"]: s for s in rr2["snaps"]}
    rech = {r["mint"]: r for r in rr2.get("rechecks", [])}
    obs = {}
    for o in rr1["obs"]:
        obs.setdefault(o["mint"], []).append(o)
    toks, excl = [], {}
    now = max([d["decision_ms"] for d in rr1["decisions"]] + [0])
    for d in rr1["decisions"]:
        dms = d["decision_ms"]
        if not (lo <= dms < hi):
            continue
        if now - dms < WINDOW_MS and period != "all":
            excl["window_open"] = excl.get("window_open", 0) + 1; continue
        rcj = json.loads(d["rc"]) if d["rc"] and d["rc"] != "null" else None
        pd_ = json.loads(d["pair"]) if d["pair"] else None
        s = rr.score(d["mint"], rcj, [pd_] if pd_ else None, now_ms=dms)
        sn = snaps.get(d["mint"])
        pa = json.loads(sn["pair"]) if sn and sn.get("pair") else None
        sig = S.compute(pa, sn["t_ms"] if sn else None, pd_, dms, rcj)
        ob = sorted(obs.get(d["mint"], []), key=lambda o: o["k"])
        p0 = s["market"].get("price_usd")
        t = {"mint": d["mint"], "dms": dms, "rr": s, "verdict": s["verdict"], "sig": sig, "obs": ob, "p0": p0,
             "combined": S.combined_verdict(s["verdict"], sig), "hour_utc": datetime.fromtimestamp(dms / 1000, timezone.utc).hour}
        # outcome
        pxs = [o["price"] for o in ob if o["price"]]
        late = [o["price"] for o in ob if o["price"] and o["k"] >= 30]
        rg = rech.get(d["mint"])
        if rg and rg.get("rugged") == 1:
            t["outcome"] = "CONFIRMED_RUG"
        elif not p0:
            t["outcome"] = "UNRESOLVED"
        elif not late:
            t["outcome"] = "VANISHED"
        else:
            t["outcome"] = "COLLAPSE_90" if late[-1] / p0 <= 0.10 else "ALIVE"
        reason = None
        if not p0:
            reason = "no D price"
        elif s["verdict"] == "UNVERIFIED":
            reason = "rr-2.0 UNVERIFIED"
        elif sig["opp"] == "UNVERIFIED":
            reason = "opportunity UNVERIFIED: " + "; ".join(sorted({v["missing_reason"] for v in sig["signals"].values() if v["missing_reason"]}))
        if reason:
            excl[reason] = excl.get(reason, 0) + 1
            t["eligible"] = False
        else:
            t["eligible"] = True
        toks.append(t)
    return toks, excl


def evaluate(rr1, rr2, period="evaluation", stress=False):
    P = params(stress)
    toks, excl = build_tokens(rr1, rr2, period)
    el = [t for t in toks if t["eligible"]]
    for t in el:
        t["arms"] = arms_for(t)
        t["paths"] = {x: trade_path(t["mint"], t["obs"], x, P) for x in EXITS}
    out = {"experiment": CFG["experiment_id"], "label": "SIMULATED", "period": period, "stress": stress,
           "tokens_decided": len(toks), "eligible": len(el), "exclusions": excl,
           "combined_verdicts": {}, "outcomes": {}, "arms": {}, "filters": {}, "paired": {}}
    for t in toks:
        out["combined_verdicts"][t["combined"]] = out["combined_verdicts"].get(t["combined"], 0) + 1
        out["outcomes"][t["outcome"]] = out["outcomes"].get(t["outcome"], 0) + 1
    per_token = {}
    for x in EXITS:
        for a in ALL_ARMS:
            cands = [(t, t["paths"][x]) for t in el if t["arms"][a] and t["paths"][x]]
            taken, skipped = run_bankroll(cands)
            out["arms"][f"{a}|{x}"] = metrics(taken, skipped, len(el))
            per_token[(a, x)] = {tok["mint"]: p["proceeds"] - p["cost"] for tok, p in taken}
    # filter quality on the comparable eligible universe
    bad = {k: [t for t in el if t["outcome"] == k] for k in ("CONFIRMED_RUG", "COLLAPSE_90", "VANISHED")}
    allbad = [t for v in bad.values() for t in v]
    runners = [t for t in el if (t["paths"]["X1_quick"] or {}).get("max_mult") and t["paths"]["X1_quick"]["max_mult"] >= 2.0]
    for a in ALL_ARMS:
        if a == "CONTROL":
            continue
        rej = lambda ts_: sum(1 for t in ts_ if not t["arms"][a])
        out["filters"][a] = {"bad_seen": len(allbad), "bad_avoided_pct": round(100 * rej(allbad) / len(allbad), 1) if allbad else None,
                             "by_type_avoided": {k: f"{rej(v)}/{len(v)}" for k, v in bad.items()},
                             "runners_seen": len(runners), "runner_miss_pct": round(100 * rej(runners) / len(runners), 1) if runners else None}
    # paired per-opportunity comparisons (primary exit), value = trade net or 0 if not taken
    def paired(a, b, x="X1_quick"):
        rows = [(t["dms"], per_token[(a, x)].get(t["mint"], 0.0) - per_token[(b, x)].get(t["mint"], 0.0)) for t in el]
        if not rows:
            return None
        return {"mean_diff_per_opportunity": round(statistics.fmean(v for _, v in rows), 4), "ci95": block_boot(rows, statistics.fmean), "n_opportunities": len(rows)}
    out["paired"] = {"H1 COMBINED vs AVOID_ONLY": paired("COMBINED", "AVOID_ONLY"),
                     "Q1 AVOID_ONLY vs CONTROL": paired("AVOID_ONLY", "CONTROL"),
                     "Q2 OPPORTUNITY_ONLY vs CONTROL": paired("OPPORTUNITY_ONLY", "CONTROL"),
                     "Q4 COMBINED vs OPPORTUNITY_ONLY": paired("COMBINED", "OPPORTUNITY_ONLY"),
                     "Q5 COMBINED vs MOMENTUM_ONLY": paired("COMBINED", "MOMENTUM_ONLY")}
    return out


def fetch(url, kind):
    import httpx
    since, acc = 0, {}
    with httpx.Client(timeout=30) as c:
        while True:
            r = c.get(f"{url.rstrip('/')}/export", params={"since": since}).json()
            for k, v in r.items():
                if isinstance(v, list):
                    acc.setdefault(k, []).extend(v)
            nxt = r.get("next_since", since)
            if nxt == since or not any(isinstance(v, list) and v for v in r.values()):
                break
            since = nxt
    return acc


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rr1", required=True); ap.add_argument("--rr2", required=True)
    ap.add_argument("--period", default="evaluation", choices=list(PERIODS)); ap.add_argument("--stress", action="store_true")
    ap.add_argument("--json", action="store_true"); ap.add_argument("--health-only", action="store_true")
    a = ap.parse_args()
    rr1, rr2 = fetch(a.rr1, "rr1"), fetch(a.rr2, "rr2")
    r = evaluate(rr1, rr2, a.period, a.stress)
    if a.health_only:  # daily checkpoint: no performance numbers
        r = {k: r[k] for k in ("experiment", "period", "tokens_decided", "eligible", "exclusions", "combined_verdicts")}
    print(json.dumps(r, indent=1) if a.json else r)


if __name__ == "__main__":
    cli()
