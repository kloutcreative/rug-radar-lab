import random

from rugradar_eval import score as rr
from rugradar_eval.sim import Position, arm_passes, open_fill, sell_value, step_position
from rugradar_eval.runner import PARAMS

M = "Abc111111111111111111111111111111111111pump"


def rc(**kw):
    base = {"token": {"mintAuthority": None, "freezeAuthority": None, "supply": 10**15, "decimals": 6},
            "creatorBalance": 0, "topHolders": [{"address": f"w{i}", "owner": f"o{i}", "pct": 1.0} for i in range(10)],
            "knownAccounts": {}, "markets": [{"marketType": "pump_fun", "pubkey": "CURVE", "lp": {"lpLockedPct": 100}}],
            "risks": [], "rugged": False, "graphInsidersDetected": 0, "insiderNetworks": None}
    base.update(kw); return base


def pair(**kw):
    p = {"baseToken": {"address": M}, "dexId": "pumpfun", "priceUsd": "0.0001", "marketCap": 10000,
         "txns": {"m5": {"buys": 20, "sells": 10}}, "priceChange": {"h1": 10}}
    p.update(kw); return [p]


def test_missing_rugcheck_is_never_clean():
    s = rr.score(M, None, pair())
    assert s["verdict"] == "UNVERIFIED"


def test_missing_everything_unverified():
    assert rr.score(M, None, None)["verdict"] == "UNVERIFIED"


def test_pump_protocol_checks_carry_no_signal():
    s = rr.score(M, rc(), pair())
    titles = [f[2] for f in s["flags"]]
    assert "Mint locked" not in titles and any("set by pump.fun" in t for t in titles)
    assert s["stage"] == "curve" and s["verdict"] == "NO RED FLAGS"


def test_missing_holders_lowers_confidence_and_is_flagged_unknown():
    s = rr.score(M, rc(topHolders=[]), pair())
    assert any(f[1] == "u" and "Holder" in f[2] for f in s["flags"])
    assert s["confidence"] < 100 and s["verdict"] == "UNVERIFIED"


def test_curve_pool_excluded_from_concentration():
    h = [{"address": "CURVE", "owner": "x", "pct": 60}] + [{"address": f"w{i}", "owner": f"o{i}", "pct": 1} for i in range(10)]
    s = rr.score(M, rc(topHolders=h), pair())
    assert s["structural"] == 0


def test_insider_network_and_creator_history_drive_manipulation():
    s = rr.score(M, rc(insiderNetworks=[{"size": 10}], risks=[{"name": "Creator history of rugged tokens", "level": "danger"}]), pair())
    assert s["manipulation"] == 75 and s["verdict"] == "SKETCHY"


def test_non_pump_token_mint_authority():
    m = "Xyz1111111111111111111111111111111111111111"
    r = rc(token={"mintAuthority": "abc", "freezeAuthority": None, "supply": 10**9, "decimals": 6},
           markets=[{"marketType": "raydium", "lp": {"lpLockedPct": 20}}])
    s = rr.score(m, r, [{"baseToken": {"address": m}, "dexId": "raydium", "priceUsd": "1", "liquidity": {"usd": 50000}}])
    assert s["structural"] >= 75 and s["verdict"] == "SKETCHY"


def test_market_signals_do_not_change_verdict():
    a = rr.score(M, rc(), pair())
    b = rr.score(M, rc(), pair(txns={"m5": {"buys": 1, "sells": 50}}, priceChange={"h1": 900}))
    assert a["risk"] == b["risk"] and a["verdict"] == b["verdict"]


def test_arms():
    s = rr.score(M, rc(), pair())
    assert arm_passes("A0_all", s) and arm_passes("A1_not_sketchy", s) and arm_passes("A3_momentum", s)
    s2 = rr.score(M, rc(), pair(txns={"m5": {"buys": 3, "sells": 0}}))
    assert not arm_passes("A3_momentum", s2)


def test_fill_and_sell_costs_round_trip_loses_money_flat():
    P = PARAMS
    f = open_fill(1.0, 5.0, P, random.Random(5))
    while f["failed"]:
        f = open_fill(1.0, 5.0, P, random.Random(random.random()))
    v = sell_value(1.0, f["tokens"], P)
    loss_pct = (f["cost"] - v) / f["cost"]
    assert 0.10 < loss_pct < 0.14  # 3% + 5% slippage, 2 x 1.25% fee, 2 x $0.05 on $5


def test_x1_take_profit_stop_time():
    P = PARAMS
    p = Position(entry_px=1.0, tokens=5.0)
    assert step_position("X1_quick", p, 1.2, 60, P)[0] is False
    done, v, why = step_position("X1_quick", p, 1.6, 120, P)
    assert done and why == "take_profit" and v > 0
    p = Position(entry_px=1.0, tokens=5.0)
    assert step_position("X1_quick", p, 0.5, 60, P)[2] == "stop"
    p = Position(entry_px=1.0, tokens=5.0)
    assert step_position("X1_quick", p, 1.0, 901, P)[2] == "time"


def test_x2_half_then_trailing():
    P = PARAMS
    p = Position(entry_px=1.0, tokens=10.0)
    done, v, _ = step_position("X2_house_money", p, 2.2, 60, P)
    assert not done and p.half_sold and abs(p.tokens - 5.0) < 1e-9 and v > 0
    assert step_position("X2_house_money", p, 3.0, 120, P)[0] is False
    done, _, why = step_position("X2_house_money", p, 1.4, 180, P)
    assert done and why == "trailing_stop"


def test_missing_prices_write_off():
    P = PARAMS
    p = Position(entry_px=1.0, tokens=5.0)
    for i in range(P["max_missing_obs"] - 1):
        assert step_position("X1_quick", p, None, 60, P)[0] is False
    done, v, why = step_position("X1_quick", p, None, 60, P)
    assert done and v == 0 and why == "written_off_no_price"
