"""Replay lab: test strategy variants on recorded RR1 price paths. PAPER / SIMULATION ONLY.

Entry = price at the first checkpoint (1 min after the rug-check decision), so every variant pays a
realistic delay. Exits are checked only at recorded checkpoints (1,2,3,5,10,15,20,30,45,60 min).
Costs match the live bot (BASE_COSTS in bot/bot.js). Coins are split by time: the older 60% is the
DESIGN set (pick the variant there), the newer 40% is the HOLDOUT (judge it there, once).

    python lab/replay_lab.py            # grid search, prints design winners and their holdout result
"""
import itertools, json, os, random, statistics, sys

HERE = os.path.dirname(__file__)
COSTS = dict(buy_slip=0.08, sell_slip=0.05, fee=0.0225, prio=0.45, fail=0.25)
SIZE = 20.0
KS = [1, 2, 3, 5, 10, 15, 20, 30, 45, 60]


def load():
    d = json.load(open(os.path.join(HERE, "rr1_cache.json")))
    paths = {}
    for o in d["obs"]:
        paths.setdefault(o["mint"], {})[o["k"]] = o
    coins = []
    for dec in d["dec"]:
        p = paths.get(dec["mint"])
        if not p or 1 not in p or not p[1]["price"]:
            continue
        if max(p) < 60:  # window not finished yet
            continue
        pr = [p[k]["price"] for k in sorted(p) if p[k]["price"]]
        if any(b / a > 20 for a, b in zip(pr, pr[1:])):  # glitched price data (0.6% of coins)
            continue
        try:
            rc = json.loads(dec["rc"]) if dec.get("rc") and dec["rc"] != "null" else {}
        except Exception:
            rc = {}
        coins.append(dict(mint=dec["mint"], t=dec["decision_ms"], rc=rc or {}, p=p))
    coins.sort(key=lambda c: c["t"])
    return coins


def feats(c):
    o1, rc = c["p"][1], c["rc"]
    risks = rc.get("risks") or []
    return dict(b5=o1.get("b5") or 0, s5=o1.get("s5") or 0, liq=o1.get("liq") or 0, mcap=o1.get("mcap") or 0,
                danger=sum(r.get("level") == "danger" for r in risks), holders=rc.get("totalHolders") or 0)


def trade(c, tp, sl, timeout, rng):
    """Return pnl in USD for one $20 paper trade."""
    if rng.random() < COSTS["fail"]:
        return -COSTS["prio"]
    entry = c["p"][1]["price"] * (1 + COSTS["buy_slip"])
    tokens = (SIZE - COSTS["prio"]) * (1 - COSTS["fee"]) / entry
    last, last_k, liq = c["p"][1]["price"], 1, c["p"][1].get("liq")
    exit_px = None
    for k in KS[1:]:
        if k > timeout:
            break
        o = c["p"].get(k)
        px = o["price"] if o else None
        if px is None:
            if k - last_k >= 10:  # vanished for 10+ min: treat as dead
                exit_px = 0.0
                break
            continue
        last, last_k, liq = px, k, (o.get("liq") or liq)
        if px >= c["p"][1]["price"] * tp or px <= c["p"][1]["price"] * sl:
            exit_px = px
            break
    if exit_px is None:
        exit_px = last
    gross = tokens * exit_px * (1 - COSTS["sell_slip"]) * (1 - COSTS["fee"])
    if liq:  # you cannot pull more than a slice of the pool out at that price
        gross = min(gross, 0.1 * liq)
    proceeds = gross - COSTS["prio"]
    return max(proceeds, -COSTS["prio"]) - SIZE


def run(coins, flt, ex, seed=7):
    rng = random.Random(seed)
    pnls = [trade(c, *ex, rng) for c in coins if flt(feats(c))]
    if not pnls:
        return dict(n=0, pnl=0, win=0, med=0, per=0.0)
    return dict(n=len(pnls), pnl=round(sum(pnls), 2), win=round(100 * sum(p > 0 for p in pnls) / len(pnls)),
                med=round(statistics.median(pnls), 2), per=round(sum(pnls) / len(pnls), 2))


FILTERS = {}
for b5, ratio, dmax, liq in itertools.product([0, 5, 20, 50], [0, 1.0, 2.0], [99, 0], [0, 5000]):
    FILTERS[f"b5>={b5} b/s>={ratio} danger<={dmax} liq>={liq}"] = (
        lambda f, b5=b5, ratio=ratio, dmax=dmax, liq=liq:
        f["b5"] >= b5 and f["b5"] >= ratio * max(f["s5"], 1) * (ratio > 0) and f["danger"] <= dmax and f["liq"] >= liq)
EXITS = list(itertools.product([1.3, 1.5, 2.0, 3.0], [0.5, 0.7, 0.85], [5, 15, 30, 60]))


def main():
    coins = load()
    cut = int(len(coins) * 0.6)
    design, hold = coins[:cut], coins[cut:]
    print(f"coins with full 60-min path: {len(coins)}  design={len(design)} holdout={len(hold)}")
    base = run(design, lambda f: True, (1.5, 0.6, 15))
    print("baseline (buy every coin, live-bot exits) design:", base)
    rows = []
    for (fn, flt), ex in itertools.product(FILTERS.items(), EXITS):
        r = run(design, flt, ex)
        if r["n"] >= 50:
            rows.append((r["per"], fn, ex, r))
    rows.sort(key=lambda x: -x[0])
    print(f"variants tried: {len(FILTERS) * len(EXITS)} (expect a few to look good by luck)")
    print("\nTop 5 on DESIGN, then their HOLDOUT result:")
    out = []
    for per, fn, ex, r in rows[:5]:
        h = run(hold, FILTERS[fn], ex)
        print(f"- {fn} | tp {ex[0]}x sl {ex[1]}x timeout {ex[2]}m\n    design {r}\n    holdout {h}")
        out.append(dict(filter=fn, exit=ex, design=r, holdout=h))
    json.dump(dict(n_coins=len(coins), baseline=base, top=out), open(os.path.join(HERE, "last_run.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
