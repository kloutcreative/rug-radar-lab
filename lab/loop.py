"""Daily self-improvement loop. PAPER ONLY. Runs in GitHub Actions, no Claude usage.

1. Pull the full RR1 history (every coin + its price path).
2. Grid-search rules on the older 60% (design), judge the best on the newest 40% (holdout).
3. Promote the challenger to Champion only if it clearly beats the current Champion on the holdout.
   Guardrails: holdout n >= 30, positive average after costs, beats champion by >= $0.50/trade.
4. Log to lab/experiments.md and ping ntfy. A promotion edits lab/champion.json; the workflow then deploys.
"""
import datetime, itertools, json, os, sys

import httpx

sys.path.insert(0, os.path.dirname(__file__))
import replay_lab as L

HERE = os.path.dirname(__file__)
RR1 = "https://rr1-collector.micahsashington1.workers.dev"
BOT = "https://px1-bot.micahsashington1.workers.dev"
NTFY = "https://ntfy.sh/rugradar-micah-7f3k9q2x"
MIN_HOLD, MARGIN = 30, 0.50


def fetch():
    since, dec, obs = 0, [], []
    with httpx.Client(timeout=90) as c:
        while True:
            r = c.get(RR1 + "/export", params={"since": since}).json()
            dec += r["decisions"]; obs += r["obs"]
            if not r["decisions"] or r["next_since"] == since:
                break
            since = r["next_since"]
    json.dump({"dec": dec, "obs": obs}, open(os.path.join(HERE, "rr1_cache.json"), "w"))


def flt(rule):
    return lambda f: (f["liq"] >= rule["liq"] and f["b5"] >= rule["b5"]
                      and (not rule["ratio"] or f["b5"] >= rule["ratio"] * max(f["s5"], 1)))


def score(coins, c):
    return L.run(coins, flt(c["rule"]), (c["tp"], c["sl"], c["timeout"]))


def live(bot):
    try:
        d = httpx.get(f"{BOT}/status?bot={bot}", timeout=20).json()
        return f"{d['label']}: ${d['equity']:.2f}, {d['totals']['trades']} trades, {d['totals']['wins']} wins"
    except Exception:
        return f"{bot}: no answer"


def main():
    if "--no-fetch" not in sys.argv:
        fetch()
    coins = L.load()
    cut = int(len(coins) * 0.6)
    design, hold = coins[:cut], coins[cut:]
    champ = json.load(open(os.path.join(HERE, "champion.json")))
    best = None
    grid = itertools.product([0, 5, 20, 50], [0, 1.5, 2, 3], [0, 2000, 5000, 10000, 20000],
                             [1.3, 1.5, 2, 3, 5], [0.5, 0.7, 0.85], [5, 15, 30, 60])
    tried = 0
    for b5, ratio, liq, tp, sl, to in grid:
        tried += 1
        c = dict(rule=dict(b5=b5, ratio=ratio, liq=liq), tp=tp, sl=sl, timeout=to)
        r = score(design, c)
        if r["n"] >= 50 and (best is None or r["per"] > best[1]["per"]):
            best = (c, r)
    ch_hold = score(hold, champ)
    msg = [f"Coins: {len(coins)} ({len(design)} design / {len(hold)} holdout). Rules tried: {tried}.",
           f"Champion v{champ['v']} on holdout: {ch_hold['per']:+.2f}/trade over {ch_hold['n']}."]
    promoted = False
    if best:
        c, r = best
        h = score(hold, c)
        msg.append(f"Challenger {c['rule']} tp{c['tp']} sl{c['sl']} {c['timeout']}m: design {r['per']:+.2f} (n={r['n']}), holdout {h['per']:+.2f} (n={h['n']}).")
        same = all(c[k] == champ[k] for k in ("rule", "tp", "sl", "timeout"))
        if not same and h["n"] >= MIN_HOLD and h["per"] > 0 and h["per"] >= ch_hold["per"] + MARGIN:
            new = dict(c, v=champ["v"] + 1, since=str(datetime.date.today()),
                       why=f"holdout {h['per']:+.2f}/trade n={h['n']} vs champion {ch_hold['per']:+.2f}")
            if "--dry" not in sys.argv:
                json.dump(new, open(os.path.join(HERE, "champion.json"), "w"))
            msg.append(f"PROMOTED to Champion v{new['v']}. New paper bot starts fresh.")
            promoted = True
        else:
            msg.append("No promotion (guardrails: holdout n>=30, profit after costs, beat champion by $0.50/trade).")
    msg += ["Live: " + live("champ"), "Live: " + live("lab1"), "Live: " + live("safe")]
    text = "\n".join(msg)
    print(text)
    if "--dry" in sys.argv:
        return
    with open(os.path.join(HERE, "experiments.md"), "a") as f:
        f.write(f"\n## {datetime.datetime.utcnow():%Y-%m-%d %H:%M} UTC\n" + "\n".join("- " + m for m in msg) + "\n")
    try:
        httpx.post(NTFY, content=text, headers={"Title": "Rug Radar lab: " + ("NEW CHAMPION" if promoted else "daily run"),
                                               "Tags": "test_tube", "Click": "https://rug-radar-6vf.pages.dev"}, timeout=20)
    except Exception:
        pass
    open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a").write(f"promoted={'true' if promoted else 'false'}\n")


if __name__ == "__main__":
    main()
