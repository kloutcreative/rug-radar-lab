"""Pull RR1-CF snapshots from the Cloudflare collector, score them with rr-2.0 and replay the
pre-registered paper trades into an RR1-format SQLite file, then print the RR1 scoreboard.
SIMULATION ONLY.

    python -m rugradar_eval.cf_replay --url https://rr1-collector.<acct>.workers.dev --db rr1cf.sqlite
"""
from __future__ import annotations

import argparse, hashlib, json, random, sqlite3, time

import httpx

from . import score as rr
from .runner import PARAMS, SCHEMA, PARAMS_HASH
from .sim import ARMS, STRATS, Position, arm_passes, open_fill, step_position
from . import report

COMPLETE_AFTER_MS = 62 * 60 * 1000  # only replay decisions whose 60-min window has closed


def fetch_all(url):
    since, dec, obs = 0, [], []
    with httpx.Client(timeout=30) as c:
        while True:
            r = c.get(f"{url.rstrip('/')}/export", params={"since": since}).json()
            dec += r["decisions"]; obs += r["obs"]
            if not r["decisions"] or r["next_since"] == since:
                break
            since = r["next_since"]
    return dec, obs


def replay(dec, obs, db_path, run_id="RR1-CF"):
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    for t in ("tokens", "decisions", "observations", "trades", "outcomes", "runs"):
        db.execute(f"DELETE FROM {t}")
    db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (run_id, int(time.time() * 1000), json.dumps(PARAMS), PARAMS_HASH,
                                                    "Cloudflare collector, checkpoint observations, replayed offline. SIMULATED."))
    by = {}
    for o in obs:
        by.setdefault(o["mint"], []).append(o)
    now = int(time.time() * 1000)
    for d in dec:
        if now - d["decision_ms"] < COMPLETE_AFTER_MS:
            continue
        m, dms = d["mint"], d["decision_ms"]
        rcj = json.loads(d["rc"]) if d["rc"] and d["rc"] != "null" else None
        pair = json.loads(d["pair"]) if d["pair"] else None
        s = rr.score(m, rcj, [pair] if pair else None, now_ms=dms)
        mk = s["market"]
        db.execute("INSERT INTO tokens(mint, run_id, first_seen_ms, status) VALUES(?,?,?,?)", (m, run_id, dms - 120000, "decided"))
        db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            m, run_id, dms, int(rcj is not None), int(pair is not None), s["verdict"], s["risk"], s["structural"], s["manipulation"],
            s["confidence"], s["stage"], mk.get("price_usd"), mk.get("mcap"), mk.get("m5_buys"), mk.get("m5_sells"), json.dumps(s),
            d["pair"], None))
        ob = sorted(by.get(m, []), key=lambda o: o["k"])
        for o in ob:
            db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?)", (m, o["t_ms"], o["price"], o["mcap"], o["liq"],
                                                                                    o["b5"], o["s5"], int(o["price"] is not None)))
        p0 = mk.get("price_usd")
        # outcome O1
        pxs = [o["price"] for o in ob if o["price"]]
        late = [o["price"] for o in ob if o["price"] and o["k"] >= 30]
        if not p0:
            lab, last, mx = "UNKNOWN_NO_DECISION_PRICE", None, None
        elif not late:
            lab, last, mx = "VANISHED", None, (max(pxs) / p0 if pxs else None)
        else:
            last, mx = late[-1] / p0, max(pxs) / p0
            lab = "COLLAPSE_90" if last <= PARAMS["outcome"]["collapse_mult"] else "ALIVE"
        db.execute("INSERT INTO outcomes VALUES(?,?,?,?,?,?,?)", (m, lab, "O1", last, mx, len(ob), now))
        if not p0:
            continue
        for arm in ARMS:
            if not arm_passes(arm, s):
                continue
            for strat in STRATS:
                seed = int(hashlib.sha256(f"{PARAMS['seed']}|{m}|{arm}|{strat}".encode()).hexdigest()[:12], 16)
                rng = random.Random(seed)
                entry = next((o for o in ob if o["price"]), None)  # first checkpoint (>= +1 min) = fill
                if entry is None:
                    db.execute("INSERT INTO trades(run_id, arm, strat, mint, status, decision_ms, cost_usd, proceeds_usd, reason) VALUES(?,?,?,?,?,?,?,?,?)",
                               (run_id, arm, strat, m, "expired", dms, 0, 0, "no_price")); continue
                res = open_fill(entry["price"], PARAMS["position_usd"], PARAMS, rng)
                if res["failed"]:
                    db.execute("INSERT INTO trades(run_id, arm, strat, mint, status, decision_ms, entry_ms, cost_usd, proceeds_usd, exit_ms, reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                               (run_id, arm, strat, m, "failed_tx", dms, entry["t_ms"], PARAMS["network_fee_usd"], 0, entry["t_ms"], "failed_tx")); continue
                pos = Position(entry_px=entry["price"], tokens=res["tokens"])
                proceeds, done, why, exit_ms = 0.0, False, "", None
                for o in ob:
                    if o["k"] <= entry["k"]:
                        continue
                    done, add, why = step_position(strat, pos, o["price"], (o["k"] - entry["k"]) * 60, PARAMS)
                    proceeds += add
                    if done:
                        exit_ms = o["t_ms"]; break
                if not done:  # window ended: count the rest at the last price (or zero if none)
                    lastpx = next((o["price"] for o in reversed(ob) if o["price"]), None)
                    from .sim import sell_value
                    proceeds += sell_value(lastpx, pos.tokens, PARAMS) if lastpx else 0.0
                    why, exit_ms = "window_end", (ob[-1]["t_ms"] if ob else dms)
                db.execute("INSERT INTO trades(run_id, arm, strat, mint, status, decision_ms, entry_ms, entry_px, cost_usd, proceeds_usd, exit_ms, reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (run_id, arm, strat, m, "closed", dms, entry["t_ms"], entry["price"], res["cost"], proceeds, exit_ms, why))
    db.commit()
    return run_id


def cli():
    ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); ap.add_argument("--db", default="rr1cf.sqlite"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    dec, obs = fetch_all(a.url)
    rid = replay(dec, obs, a.db)
    r = report.build(a.db, rid)
    print(json.dumps(r, indent=1) if a.json else r)


if __name__ == "__main__":
    cli()
