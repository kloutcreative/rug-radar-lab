import json, time
from rugradar_eval.cf_replay import replay
from rugradar_eval import report

def _dec(m, p0, t):
    rc = {"token": {"supply": 10**15, "decimals": 6}, "topHolders": [{"address": "a", "owner": "b", "pct": 3}],
          "markets": [{"marketType": "pump_fun", "pubkey": "C", "lp": {"lpLockedPct": 100}}], "risks": [], "rugged": False, "knownAccounts": {}}
    pair = {"baseToken": {"address": m}, "dexId": "pumpfun", "priceUsd": str(p0), "txns": {"m5": {"buys": 20, "sells": 10}}}
    return {"mint": m, "decision_ms": t, "rc": json.dumps(rc), "pair": json.dumps(pair)}

def test_replay_runner_and_collapse(tmp_path):
    t = int(time.time() * 1000) - 3 * 3600 * 1000
    dec = [_dec("UPpump", 1.0, t), _dec("DNpump", 1.0, t + 1)]
    ks = [1, 2, 3, 5, 10, 15, 20, 30, 45, 60]
    up = [1.0, 1.2, 1.7, 2.0, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5]
    dn = [1.0, 0.7, 0.3, 0.1, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05]
    obs = [{"mint": "UPpump", "k": k, "t_ms": t + k * 60000, "price": p, "mcap": None, "liq": None, "b5": 1, "s5": 1} for k, p in zip(ks, up)]
    obs += [{"mint": "DNpump", "k": k, "t_ms": t + k * 60000, "price": p, "mcap": None, "liq": None, "b5": 1, "s5": 1} for k, p in zip(ks, dn)]
    db = str(tmp_path / "r.sqlite")
    rid = replay(dec, obs, db)
    r = report.build(db, rid)
    assert r["universe"]["outcomes"] == {"ALIVE": 1, "COLLAPSE_90": 1}
    a0 = r["arms"]["A0_all|X1_quick"]
    assert a0["n"] + a0["failed_tx"] == 2
