"""Auto-grader for the Rug Radar forward tests (SIMULATED, paper only).

Runs in GitHub Actions. It never changes the frozen rules: it calls rr2.evaluate exactly as
pre-registered and turns the output into plain-language verdicts for the dashboard.

    python grade.py health        # daily: counts only, no performance (pre-registered rule)
    python grade.py evaluation    # runs once, on/after 2026-12-24 01:05 UTC
    python grade.py validation    # runs once, on/after 2026-12-31 01:05 UTC
"""
import json, os, sys
from datetime import datetime, timezone

from rr2 import evaluate as E

RR1 = "https://rr1-collector.micahsashington1.workers.dev"
RR2 = "https://rr2-collector.micahsashington1.workers.dev"
OUT = os.path.join(os.path.dirname(__file__), "results")
READY = {"evaluation": "2026-12-24T01:05:00Z", "validation": "2026-12-31T01:05:00Z"}
MIN_N = 50
NTFY = "https://ntfy.sh/rugradar-micah-7f3k9q2x"
CT1 = "https://ct1-collector.micahsashington1.workers.dev"


def watchdog():
    """Ping Micah's phone if any collector has gone quiet for 30+ minutes."""
    import httpx
    bad = []
    for name, url in (("Rug check", RR1), ("Buying check", RR2), ("Copy tracker", CT1)):
        try:
            t = httpx.get(url + "/status", timeout=20).json().get("last_ticks", [{}])[0].get("t_ms", 0)
            if (now().timestamp() * 1000 - t) > 30 * 60 * 1000:
                bad.append(f"{name}: last ran {int((now().timestamp()*1000 - t)/60000)} min ago")
        except Exception as e:
            bad.append(f"{name}: not answering")
    if bad:
        httpx.post(NTFY, content="\n".join(bad), headers={"Title": "Rug Radar: a tracker stopped", "Tags": "warning", "Priority": "high"})
    return bad



def now():
    return datetime.now(timezone.utc)


def verdict(pair, n_arm):
    """Plain-language call on one paired comparison."""
    if not pair or not pair.get("ci95") or n_arm < MIN_N:
        return "NOT ENOUGH DATA"
    lo, hi = pair["ci95"]
    if lo > 0:
        return "WORKS"
    if hi < 0:
        return "HURTS"
    return "NO CLEAR EDGE"


def arm(r, name, x="X1_quick"):
    a = r["arms"].get(f"{name}|{x}", {})
    keep = ("n", "win_rate", "mean_net", "total_net", "bankroll_return_pct", "max_drawdown_pct", "mean_ci95", "label")
    return {k: a.get(k) for k in keep}


def summarize(r, stress, period):
    p = r["paired"]
    n_comb = r["arms"].get("COMBINED|X1_quick", {}).get("n", 0)
    n_avoid = r["arms"].get("AVOID_ONLY|X1_quick", {}).get("n", 0)
    rug = p.get("Q1 AVOID_ONLY vs CONTROL")
    buy = p.get("H1 COMBINED vs AVOID_ONLY")
    f = r["filters"].get("AVOID_ONLY", {})
    s = {
        "period": period, "graded_utc": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "label": "SIMULATED / paper only",
        "coins_scored": r["tokens_decided"], "eligible": r["eligible"],
        "rug_check": {"verdict": verdict(rug, n_avoid), "per_coin_edge_usd": rug and rug["mean_diff_per_opportunity"], "ci95": rug and rug["ci95"],
                      "bad_coins_avoided_pct": f.get("bad_avoided_pct"), "runners_missed_pct": f.get("runner_miss_pct")},
        "buy_check": {"verdict": verdict(buy, n_comb), "per_coin_edge_usd": buy and buy["mean_diff_per_opportunity"], "ci95": buy and buy["ci95"]},
        "strategies": {k: arm(r, k) for k in ("CONTROL", "AVOID_ONLY", "COMBINED")},
        "stress_test": {"rug_check": verdict(stress["paired"].get("Q1 AVOID_ONLY vs CONTROL"), n_avoid),
                        "buy_check": verdict(stress["paired"].get("H1 COMBINED vs AVOID_ONLY"), n_comb)},
        "full": r,
    }
    if period == "validation":
        ev = os.path.join(OUT, "evaluation.json")
        prev = json.load(open(ev)) if os.path.exists(ev) else None
        for k in ("rug_check", "buy_check"):
            was = prev and prev[k]["verdict"]
            v = s[k]["verdict"]
            s[k]["confirmed"] = ("CONFIRMED" if was == "WORKS" and v == "WORKS" else
                                 "DIDN'T HOLD UP" if was == "WORKS" else
                                 "STILL NO EDGE" if v != "WORKS" else "WORKED ONLY IN WEEK 2")
    return s


def main(mode):
    os.makedirs(OUT, exist_ok=True)
    rr1, rr2 = E.fetch(RR1, "rr1"), E.fetch(RR2, "rr2")
    if mode == "health":
        print("watchdog:", watchdog())
        period = "evaluation" if now() < datetime(2026, 12, 24, tzinfo=timezone.utc) else "validation"
        r = E.evaluate(rr1, rr2, period)
        h = {k: r[k] for k in ("tokens_decided", "eligible", "exclusions", "combined_verdicts")}
        h.update({"period": period, "updated_utc": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "note": "Counts only. No performance until the checkpoint."})
        json.dump(h, open(os.path.join(OUT, "health.json"), "w"), indent=1)
        return
    if now() < datetime.fromisoformat(READY[mode].replace("Z", "+00:00")):
        print(f"{mode}: not time yet ({READY[mode]})"); return
    path = os.path.join(OUT, f"{mode}.json")
    if os.path.exists(path):
        print(f"{mode}: already graded, results are final"); return
    r = E.evaluate(rr1, rr2, mode)
    st = E.evaluate(rr1, rr2, mode, stress=True)
    json.dump(summarize(r, st, mode), open(path, "w"), indent=1, default=str)
    print(f"{mode}: graded")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "health")
