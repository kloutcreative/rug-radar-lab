"""Rug Radar forward test (experiment RR1). SIMULATION ONLY: no wallet, no keys, no signing, no orders.

Watches every new pump.fun launch (PumpPortal free stream), takes a decision-time snapshot
120 s after first sight (RugCheck report + DexScreener pair), scores it with rr-2.0, then
paper-trades each pre-registered arm x exit strategy on later DexScreener observations and
labels each token's outcome at +60 min. Parameters live in PARAMS and are hashed into the run.

    python -m rugradar_eval.runner --db rr1.sqlite --minutes 0      # 0 = until Ctrl-C
"""
from __future__ import annotations

import argparse, asyncio, hashlib, json, random, sqlite3, time

import httpx, websockets

from . import score as rr
from .sim import ARMS, STRATS, Position, arm_passes, step_position, open_fill

PARAMS = {
    "experiment": "RR1", "score_version": rr.VERSION, "seed": 20261216,
    "decision_delay_s": 120, "observe_every_s": 60, "observe_for_s": 3900,
    "rugcheck_per_min": 12, "bankroll_usd": 50.0, "position_usd": 5.0,
    "buy_slippage": 0.03, "sell_slippage": 0.05, "fee_rate": 0.0125, "network_fee_usd": 0.05,
    "buy_fail_prob": 0.15, "max_missing_obs": 5, "min_fill_delay_s": 10,
    "outcome": {"version": "O1", "at_s": 3600, "collapse_mult": 0.10},
}
PARAMS_HASH = hashlib.sha256(json.dumps(PARAMS, sort_keys=True).encode()).hexdigest()[:16]
DEX = "https://api.dexscreener.com/tokens/v1/solana/"
RC = "https://api.rugcheck.xyz/v1/tokens/{}/report"
WS = "wss://pumpportal.fun/api/data"

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, started_ms INT, params TEXT, params_hash TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS tokens(mint TEXT PRIMARY KEY, run_id TEXT, first_seen_ms INT, symbol TEXT, creator TEXT,
  status TEXT DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS decisions(mint TEXT PRIMARY KEY, run_id TEXT, decision_ms INT, rc_ok INT, dex_ok INT,
  verdict TEXT, risk INT, structural INT, manipulation INT, confidence INT, stage TEXT, price REAL, mcap REAL,
  m5_buys INT, m5_sells INT, score_json TEXT, pair_json TEXT, rc_summary TEXT);
CREATE TABLE IF NOT EXISTS observations(mint TEXT, t_ms INT, price REAL, mcap REAL, liq REAL, m5_buys INT,
  m5_sells INT, present INT, PRIMARY KEY(mint, t_ms));
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, run_id TEXT, arm TEXT, strat TEXT, mint TEXT, status TEXT,
  decision_ms INT, entry_ms INT, entry_px REAL, cost_usd REAL, proceeds_usd REAL, exit_ms INT, reason TEXT,
  state TEXT, UNIQUE(run_id, arm, strat, mint));
CREATE TABLE IF NOT EXISTS outcomes(mint TEXT PRIMARY KEY, label TEXT, version TEXT, last_mult REAL, max_mult REAL,
  n_obs INT, labeled_ms INT);
CREATE TABLE IF NOT EXISTS health(t_ms INT, kind TEXT, detail TEXT);
"""


def now_ms():
    return int(time.time() * 1000)


class Runner:
    def __init__(self, db, minutes):
        self.db = sqlite3.connect(db)
        self.db.executescript(SCHEMA)
        self.minutes = minutes
        self.run_id = time.strftime("RR1-%Y%m%dT%H%M%S")
        self.rng = random.Random(PARAMS["seed"])
        self.rc_times = []
        self.http = httpx.AsyncClient(timeout=15, headers={"User-Agent": "rugradar-eval/1 (research)"})
        self.db.execute("INSERT INTO runs VALUES(?,?,?,?,?)", (self.run_id, now_ms(), json.dumps(PARAMS), PARAMS_HASH,
                        "SIMULATED. Paper only."))
        self.db.commit()

    def log(self, kind, detail=""):
        self.db.execute("INSERT INTO health VALUES(?,?,?)", (now_ms(), kind, str(detail)[:500]))
        self.db.commit()

    # ---- discovery -------------------------------------------------------------------------
    async def stream(self):
        backoff = 1
        while True:
            try:
                async with websockets.connect(WS, ping_interval=20, open_timeout=15) as ws:
                    await ws.send(json.dumps({"method": "subscribeNewToken"}))
                    self.log("ws_connect"); backoff = 1
                    async for raw in ws:
                        try:
                            m = json.loads(raw)
                        except ValueError:
                            continue
                        if m.get("txType") == "create" and m.get("mint"):
                            self.db.execute("INSERT OR IGNORE INTO tokens(mint, run_id, first_seen_ms, symbol, creator) VALUES(?,?,?,?,?)",
                                            (m["mint"], self.run_id, now_ms(), str(m.get("symbol", ""))[:32], m.get("traderPublicKey")))
                            self.db.commit()
            except Exception as e:  # reconnect with capped backoff
                self.log("ws_error", repr(e))
                await asyncio.sleep(backoff); backoff = min(backoff * 2, 120)

    # ---- data ------------------------------------------------------------------------------
    async def dex(self, mints):
        out = {}
        for i in range(0, len(mints), 30):
            chunk = mints[i:i + 30]
            try:
                r = await self.http.get(DEX + ",".join(chunk))
                if r.status_code != 200:
                    self.log("dex_http", r.status_code); continue
                for p in r.json() or []:
                    out.setdefault((p.get("baseToken") or {}).get("address"), []).append(p)
            except Exception as e:
                self.log("dex_error", repr(e))
        return out

    def rc_slot(self):
        t = time.time()
        self.rc_times = [x for x in self.rc_times if t - x < 60]
        if len(self.rc_times) >= PARAMS["rugcheck_per_min"]:
            return False
        self.rc_times.append(t); return True

    async def rugcheck(self, mint):
        try:
            r = await self.http.get(RC.format(mint))
            if r.status_code == 200:
                return r.json()
            self.log("rc_http", f"{r.status_code} {mint}")
        except Exception as e:
            self.log("rc_error", repr(e))
        return None

    # ---- decisions -------------------------------------------------------------------------
    async def decide(self):
        cutoff = now_ms() - PARAMS["decision_delay_s"] * 1000
        due = [r[0] for r in self.db.execute(
            "SELECT mint FROM tokens WHERE status='pending' AND run_id=? AND first_seen_ms<=? ORDER BY first_seen_ms",
            (self.run_id, cutoff))]
        if not due:
            return
        take, skipped = [], []
        for m in due:
            (take if self.rc_slot() else skipped).append(m)
        for m in skipped:  # selection by arrival time and capacity only, never by features
            self.db.execute("UPDATE tokens SET status='skipped_capacity' WHERE mint=?", (m,))
        pairs = await self.dex(take)
        rcs = await asyncio.gather(*(self.rugcheck(m) for m in take))
        t = now_ms()
        for m, rcj in zip(take, rcs):
            s = rr.score(m, rcj, pairs.get(m), now_ms=t)
            mk = s["market"]
            pair = rr.pick_pair(m, pairs.get(m))
            summ = None if rcj is None else json.dumps({k: rcj.get(k) for k in ("rugged", "graphInsidersDetected", "totalHolders",
                                                        "creatorBalance", "risks", "insiderNetworks", "launchpad")})[:4000]
            self.db.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                m, self.run_id, t, int(rcj is not None), int(pair is not None), s["verdict"], s["risk"], s["structural"],
                s["manipulation"], s["confidence"], s["stage"], mk.get("price_usd"), mk.get("mcap"), mk.get("m5_buys"),
                mk.get("m5_sells"), json.dumps(s), json.dumps(pair)[:6000] if pair else None, summ))
            self.db.execute("UPDATE tokens SET status='decided' WHERE mint=?", (m,))
            if mk.get("price_usd"):
                for arm in ARMS:
                    if not arm_passes(arm, s):
                        continue
                    for strat in STRATS:
                        self.db.execute("INSERT OR IGNORE INTO trades(run_id, arm, strat, mint, status, decision_ms, state) VALUES(?,?,?,?,?,?,?)",
                                        (self.run_id, arm, strat, m, "pending", t, "{}"))
        self.db.commit()

    # ---- observations, fills, exits, outcomes ------------------------------------------------
    def cash(self, arm, strat):
        spent = self.db.execute("SELECT COALESCE(SUM(cost_usd),0), COALESCE(SUM(proceeds_usd),0) FROM trades WHERE run_id=? AND arm=? AND strat=?",
                                (self.run_id, arm, strat)).fetchone()
        return PARAMS["bankroll_usd"] - spent[0] + spent[1]

    async def observe(self):
        t = now_ms()
        live = [r[0] for r in self.db.execute("SELECT mint FROM decisions WHERE run_id=? AND decision_ms>=?",
                                              (self.run_id, t - PARAMS["observe_for_s"] * 1000))]
        if not live:
            return
        pairs = await self.dex(live)
        for m in live:
            p = rr.pick_pair(m, pairs.get(m))
            px = float(p["priceUsd"]) if p and p.get("priceUsd") else None
            m5 = ((p or {}).get("txns") or {}).get("m5") or {}
            self.db.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?)", (
                m, t, px, (p or {}).get("marketCap"), ((p or {}).get("liquidity") or {}).get("usd"),
                m5.get("buys"), m5.get("sells"), int(px is not None)))
            self.step_trades(m, t, px)
        self.label(t)
        self.db.commit()

    def step_trades(self, mint, t, px):
        rows = self.db.execute("SELECT id, arm, strat, status, decision_ms, entry_ms, entry_px, cost_usd, state FROM trades "
                               "WHERE run_id=? AND mint=? AND status IN ('pending','open')", (self.run_id, mint)).fetchall()
        for tid, arm, strat, status, dms, ems, epx, cost, state in rows:
            st = json.loads(state or "{}")
            if status == "pending":
                if t - dms < PARAMS["min_fill_delay_s"] * 1000:
                    continue
                if px is None:
                    st["miss"] = st.get("miss", 0) + 1
                    if st["miss"] >= 3:
                        self.db.execute("UPDATE trades SET status='expired', reason='no_price', cost_usd=?, proceeds_usd=0, exit_ms=? WHERE id=?",
                                        (0.0, t, tid))
                    else:
                        self.db.execute("UPDATE trades SET state=? WHERE id=?", (json.dumps(st), tid))
                    continue
                cash = self.cash(arm, strat)
                size = min(PARAMS["position_usd"], cash - PARAMS["network_fee_usd"])
                if size < 1:
                    self.db.execute("UPDATE trades SET status='no_cash', cost_usd=0, proceeds_usd=0 WHERE id=?", (tid,)); continue
                res = open_fill(px, size, PARAMS, self.rng)
                if res["failed"]:
                    self.db.execute("UPDATE trades SET status='failed_tx', entry_ms=?, cost_usd=?, proceeds_usd=0, exit_ms=? WHERE id=?",
                                    (t, PARAMS["network_fee_usd"], t, tid)); continue
                pos = Position(entry_px=px, tokens=res["tokens"], peak=1.0)
                self.db.execute("UPDATE trades SET status='open', entry_ms=?, entry_px=?, cost_usd=?, proceeds_usd=0, state=? WHERE id=?",
                                (t, px, res["cost"], json.dumps(pos.__dict__), tid))
                continue
            pos = Position(**{k: v for k, v in st.items() if k in Position.__dataclass_fields__})
            done, proceeds_add, reason = step_position(strat, pos, px, (t - ems) / 1000, PARAMS)
            prev = self.db.execute("SELECT proceeds_usd FROM trades WHERE id=?", (tid,)).fetchone()[0] or 0
            if done:
                self.db.execute("UPDATE trades SET status='closed', proceeds_usd=?, exit_ms=?, reason=?, state=? WHERE id=?",
                                (prev + proceeds_add, t, reason, json.dumps(pos.__dict__), tid))
            else:
                self.db.execute("UPDATE trades SET proceeds_usd=?, state=? WHERE id=?", (prev + proceeds_add, json.dumps(pos.__dict__), tid))

    def label(self, t):
        o = PARAMS["outcome"]
        rows = self.db.execute("SELECT d.mint, d.price, d.decision_ms FROM decisions d LEFT JOIN outcomes x ON x.mint=d.mint "
                               "WHERE d.run_id=? AND x.mint IS NULL AND d.decision_ms<=?", (self.run_id, t - o["at_s"] * 1000)).fetchall()
        for mint, p0, dms in rows:
            obs = self.db.execute("SELECT t_ms, price FROM observations WHERE mint=? AND t_ms>? ORDER BY t_ms", (mint, dms)).fetchall()
            pxs = [p for _, p in obs if p]
            late = [p for tt, p in obs if p and tt >= dms + 1800 * 1000]
            if not p0:
                lab, last, mx = "UNKNOWN_NO_DECISION_PRICE", None, None
            elif not late:
                lab, last, mx = "VANISHED", None, (max(pxs) / p0 if pxs else None)
            else:
                last, mx = late[-1] / p0, max(pxs) / p0
                lab = "COLLAPSE_90" if last <= o["collapse_mult"] else "ALIVE"
            self.db.execute("INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?,?,?,?)", (mint, lab, o["version"], last, mx, len(obs), t))

    async def main(self):
        tasks = [asyncio.create_task(self.stream())]
        end = time.time() + self.minutes * 60 if self.minutes else None
        last_obs = 0
        try:
            while end is None or time.time() < end:
                await self.decide()
                if time.time() - last_obs >= PARAMS["observe_every_s"]:
                    last_obs = time.time(); await self.observe()
                await asyncio.sleep(5)
        finally:
            for x in tasks:
                x.cancel()
            await self.http.aclose()
            self.log("stop")


def cli():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="rr1.sqlite")
    ap.add_argument("--minutes", type=float, default=0)
    a = ap.parse_args()
    asyncio.run(Runner(a.db, a.minutes).main())


if __name__ == "__main__":
    cli()
