"""Pure paper-trading logic for RR1 (no network, fully unit-tested). SIMULATION ONLY."""
from __future__ import annotations

from dataclasses import dataclass

# Pre-registered arms (filters applied to the decision-time rr-2.0 score). Changing any = new experiment id.
ARMS = {
    "A0_all": "every token with a decision-time price (baseline)",
    "A1_not_sketchy": "verdict CAREFUL or NO RED FLAGS",
    "A2_no_red_flags": "verdict NO RED FLAGS only",
    "A3_momentum": ">=15 buys in last 5 min and buy share 50-90%",
    "A4_not_sketchy_momentum": "A1 and A3",
}
# Pre-registered exits. mult = observed price / entry observation price.
STRATS = {
    "X1_quick": "sell all at 1.5x, stop at 0.6x, time stop 15 min",
    "X2_house_money": "sell half at 2x (principal back), rest: stop at 50% of peak or 0.5x, time stop 60 min",
}


def arm_passes(arm, s):
    mk = s.get("market") or {}
    b, sl = mk.get("m5_buys") or 0, mk.get("m5_sells") or 0
    mom = b >= 15 and b + sl > 0 and 0.5 <= b / (b + sl) <= 0.9
    ok = s["verdict"] in ("CAREFUL", "NO RED FLAGS")
    return {"A0_all": True, "A1_not_sketchy": ok, "A2_no_red_flags": s["verdict"] == "NO RED FLAGS",
            "A3_momentum": mom, "A4_not_sketchy_momentum": ok and mom}[arm]


@dataclass
class Position:
    entry_px: float
    tokens: float
    peak: float = 1.0
    half_sold: bool = False
    miss: int = 0


def open_fill(px, size_usd, P, rng):
    """Buy `size_usd` of token at observed price px. Returns cost (all-in) and tokens received."""
    failed = rng.random() < P["buy_fail_prob"]
    if failed:
        return {"failed": True, "cost": P["network_fee_usd"], "tokens": 0.0}
    exec_px = px * (1 + P["buy_slippage"])
    tokens = size_usd * (1 - P["fee_rate"]) / exec_px
    return {"failed": False, "cost": size_usd + P["network_fee_usd"], "tokens": tokens}


def sell_value(px, tokens, P):
    gross = tokens * px * (1 - P["sell_slippage"])
    return max(0.0, gross * (1 - P["fee_rate"]) - P["network_fee_usd"])


def step_position(strat, pos, px, held_s, P):
    """Advance one observation. Returns (done, proceeds_added_usd, reason)."""
    if px is None:
        pos.miss += 1
        if pos.miss >= P["max_missing_obs"]:
            pos.tokens = 0.0
            return True, 0.0, "written_off_no_price"
        return False, 0.0, ""
    pos.miss = 0
    mult = px / pos.entry_px
    pos.peak = max(pos.peak, mult)

    def sell_all(reason):
        v = sell_value(px, pos.tokens, P)
        pos.tokens = 0.0
        return True, v, reason

    if strat == "X1_quick":
        if mult >= 1.5:
            return sell_all("take_profit")
        if mult <= 0.6:
            return sell_all("stop")
        if held_s >= 15 * 60:
            return sell_all("time")
        return False, 0.0, ""
    if strat == "X2_house_money":
        if not pos.half_sold:
            if mult >= 2.0:
                half = pos.tokens / 2
                v = sell_value(px, half, P)
                pos.tokens -= half
                pos.half_sold = True
                return False, v, ""
            if mult <= 0.5:
                return sell_all("stop")
        else:
            if mult <= 0.5 * pos.peak:
                return sell_all("trailing_stop")
        if held_s >= 60 * 60:
            return sell_all("time")
        return False, 0.0, ""
    raise ValueError(strat)
