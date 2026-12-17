import json, time

from rr2 import signals as S
from rr2 import evaluate as E

M = "Tok1111111111111111111111111111111111111pump"


def pair(buys, sells, mcap, m5=(20, 5), price="0.00001"):
    return {"baseToken": {"address": M}, "dexId": "pumpfun", "priceUsd": price, "marketCap": mcap,
            "txns": {"h1": {"buys": buys, "sells": sells}, "m5": {"buys": m5[0], "sells": m5[1]}}}


def rc(holders=40, insiders=0, risks=()):
    return {"token": {"supply": 10**15, "decimals": 6}, "totalHolders": holders, "knownAccounts": {},
            "topHolders": [{"address": f"w{i}", "owner": f"o{i}", "pct": 2} for i in range(10)],
            "markets": [{"marketType": "pump_fun", "pubkey": "C"}], "risks": list(risks), "rugged": False,
            "insiderNetworks": [{"size": insiders}] if insiders else None}


def test_strong_signals_pass():
    s = S.compute(pair(10, 2, 5000), 0, pair(40, 8, 9000), 90_000, rc(holders=30))
    # dB=30 dS=6 -> EFF=(9000-5000)/36=111 strong; PRES=30/36=.83 strong; BREADTH=30/40=.75 strong
    assert [s["signals"][k]["level"] for k in S.SIGNALS] == ["strong"] * 3
    assert s["opp"] == "PASS" and s["score"] == 100.0


def test_missing_snapshot_never_candidate():
    s = S.compute(None, None, pair(40, 8, 9000), 90_000, rc())
    assert s["opp"] == "UNVERIFIED" and S.combined_verdict("NO RED FLAGS", s) == "UNVERIFIED"


def test_stale_snapshot_unverified():
    s = S.compute(pair(10, 2, 5000), 0, pair(40, 8, 9000), 400_000, rc())
    assert not s["fresh"] and s["opp"] == "UNVERIFIED"


def test_counters_backwards_is_missing_not_signal():
    s = S.compute(pair(50, 2, 5000), 0, pair(40, 8, 9000), 90_000, rc())
    assert s["signals"]["EFF"]["level"] is None and s["opp"] == "UNVERIFIED"


def test_sketchy_never_candidate_even_with_max_opportunity():
    s = S.compute(pair(10, 2, 5000), 0, pair(40, 8, 9000), 90_000, rc(holders=30))
    assert s["opp"] == "PASS"
    assert S.combined_verdict("SKETCHY", s) == "AVOID"
    assert S.combined_verdict("UNVERIFIED", s) == "UNVERIFIED"
    assert S.combined_verdict("CAREFUL", s) == "CANDIDATE"


def test_one_sided_flow_is_weak():
    s = S.compute(pair(10, 0, 5000), 0, pair(60, 1, 9000), 90_000, rc())
    assert s["signals"]["PRES"]["level"] == "weak"


def test_watch_when_opportunity_weak():
    s = S.compute(pair(10, 2, 5000), 0, pair(20, 12, 5100), 90_000, rc(holders=5))
    assert s["opp"] == "FAIL" and S.combined_verdict("NO RED FLAGS", s) == "WATCH"


def _fixture(n=12, collapse=False):
    t0 = int(time.time() * 1000) - 5 * 3600 * 1000
    dec, obs, snaps = [], [], []
    for i in range(n):
        m = f"T{i:03d}" + "x" * 36 + "pump"
        dms = t0 + i * 60_000
        p = pair(40, 8, 9000); p["baseToken"]["address"] = m
        pa = pair(10, 2, 5000); pa["baseToken"]["address"] = m
        r = rc(holders=30)
        dec.append({"mint": m, "decision_ms": dms, "rc": json.dumps(r), "pair": json.dumps(p)})
        snaps.append({"mint": m, "t_ms": dms - 90_000, "pair": json.dumps(pa)})
        path = [0.00001 * (0.05 if collapse else 1.0 + 0.2 * k) for k in range(10)]
        for k, px in zip([1, 2, 3, 5, 10, 15, 20, 30, 45, 60], path):
            obs.append({"mint": m, "k": k, "t_ms": dms + k * 60_000, "price": px, "mcap": None, "liq": None, "b5": 1, "s5": 1})
    return {"decisions": dec, "obs": obs}, {"snaps": snaps, "rechecks": []}


def test_bankroll_cap_and_concurrency():
    rr1, rr2 = _fixture(n=40)
    r = E.evaluate(rr1, rr2, period="all")
    a = r["arms"]["CONTROL|X2_house_money"]
    # 40 overlapping candidates, $5 each, <= 5 open at once: many must be skipped for capacity
    assert a["capacity_skips"] > 0 and a["attempts"] <= 40
    assert r["eligible"] == 40


def test_collapse_counted_and_runner_detection():
    rr1, rr2 = _fixture(n=6, collapse=True)
    r = E.evaluate(rr1, rr2, period="all")
    assert r["outcomes"].get("COLLAPSE_90") == 6
    rr1, rr2 = _fixture(n=6, collapse=False)
    r = E.evaluate(rr1, rr2, period="all")
    assert r["filters"]["AVOID_ONLY"]["runners_seen"] >= 1


def test_confirmed_rug_from_recheck():
    rr1, rr2 = _fixture(n=3)
    rr2["rechecks"] = [{"mint": rr1["decisions"][0]["mint"], "rugged": 1, "t_ms": 0}]
    r = E.evaluate(rr1, rr2, period="all")
    assert r["outcomes"].get("CONFIRMED_RUG") == 1


def test_bootstrap_reproducible():
    rows = [(i * 3_600_000 // 5, (i % 7) - 3.0) for i in range(100)]
    assert E.block_boot(rows, lambda v: sum(v) / len(v)) == E.block_boot(rows, lambda v: sum(v) / len(v))


def test_paired_fill_luck_identical_across_arms():
    rr1, rr2 = _fixture(n=10)
    r = E.evaluate(rr1, rr2, period="all")
    # COMBINED and AVOID_ONLY take the same tokens here -> paired difference exactly 0
    assert r["paired"]["H1 COMBINED vs AVOID_ONLY"]["mean_diff_per_opportunity"] == 0
