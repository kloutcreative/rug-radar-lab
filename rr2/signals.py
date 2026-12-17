"""RR2-CF opportunity signals (frozen with rr2_experiment_config.json). Pure functions, no network.

Inputs at decision time D only:
  pair_a  DexScreener pair at the pre-decision snapshot S_a (t_a)
  pair_d  DexScreener pair at RR1's decision snapshot (t_d)
  rc      RugCheck report at D (RR1's stored copy)
"""
from __future__ import annotations

VERSION = "rr2-signals-1"
POINTS = {"strong": 1.0, "moderate": 0.5, "weak": 0.0}
SIGNALS = ("EFF", "PRES", "BREADTH")


def _h1(p, side):
    try:
        v = ((p or {}).get("txns") or {}).get("h1", {}).get(side)
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _mcap(p):
    v = (p or {}).get("marketCap") or (p or {}).get("fdv")
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def level_eff(e):
    return "strong" if e >= 75 else "moderate" if e >= 30 else "weak"


def level_pres(p):
    if 0.65 <= p <= 0.92:
        return "strong"
    if 0.55 <= p < 0.65:
        return "moderate"
    return "weak"


def level_breadth(b):
    return "strong" if b >= 0.60 else "moderate" if b >= 0.35 else "weak"


def compute(pair_a, t_a, pair_d, t_d, rc):
    """Return {'signals': {name: {value, level, missing_reason}}, 'fresh': bool, 'score', 'opp': PASS/FAIL/UNVERIFIED}."""
    out = {"version": VERSION, "signals": {}, "fresh": False, "gap_s": None}
    if pair_a is not None and t_a is not None and t_d is not None:
        gap = (t_d - t_a) / 1000
        out["gap_s"] = gap
        out["fresh"] = 30 <= gap <= 180
    ba, sa, bd, sd = _h1(pair_a, "buys"), _h1(pair_a, "sells"), _h1(pair_d, "buys"), _h1(pair_d, "sells")
    have_flow = out["fresh"] and None not in (ba, sa, bd, sd)
    dB = (bd - ba) if have_flow else None
    dS = (sd - sa) if have_flow else None
    if have_flow and (dB < 0 or dS < 0):  # counters went backwards = inconsistent data, never a signal
        have_flow, dB, dS = False, None, None

    def put(name, value, level, why=None):
        out["signals"][name] = {"value": value, "level": level, "missing_reason": why}

    # EFF
    ma, md = _mcap(pair_a), _mcap(pair_d)
    if not out["fresh"]:
        put("EFF", None, None, "no fresh pre-decision snapshot")
    elif not have_flow or ma is None or md is None:
        put("EFF", None, None, "missing txns or market cap")
    elif dB + dS < 5:
        put("EFF", None, None, "fewer than 5 trades in window")
    else:
        e = (md - ma) / (dB + dS)
        put("EFF", round(e, 2), level_eff(e))
    # PRES
    if not out["fresh"]:
        put("PRES", None, None, "no fresh pre-decision snapshot")
    elif not have_flow:
        put("PRES", None, None, "missing txns")
    elif dB + dS < 8:
        put("PRES", None, None, "fewer than 8 trades in window")
    else:
        p = dB / (dB + dS)
        put("PRES", round(p, 3), level_pres(p))
    # BREADTH
    holders = (rc or {}).get("totalHolders")
    if rc is None or not holders:
        put("BREADTH", None, None, "no RugCheck holder count")
    elif bd is None or bd < 10:
        put("BREADTH", None, None, "fewer than 10 buys")
    else:
        b = holders / bd
        put("BREADTH", round(b, 3), level_breadth(b))

    pts = {k: (POINTS[v["level"]] if v["level"] else None) for k, v in out["signals"].items()}
    known = [x for x in pts.values() if x is not None]
    out["points"] = pts
    out["score"] = round(100 * sum(known) / len(SIGNALS), 1) if known else None  # partial score shown, can't pass
    if any(x is None for x in pts.values()):
        out["opp"] = "UNVERIFIED"
    else:
        out["opp"] = "PASS" if sum(pts.values()) / len(SIGNALS) >= 0.666 else "FAIL"
    return out


def opp_without(sig, name):
    """Opportunity rule on the remaining two signals (diagnostic arms COMBINED-X)."""
    rest = [v for k, v in sig["points"].items() if k != name]
    if any(x is None for x in rest):
        return False
    return sum(rest) / len(rest) >= 0.666


def combined_verdict(rr_verdict, sig):
    if rr_verdict == "SKETCHY":
        return "AVOID"  # an opportunity score never overrides a failed defensive filter
    if rr_verdict == "UNVERIFIED" or sig["opp"] == "UNVERIFIED":
        return "UNVERIFIED"
    return "CANDIDATE" if sig["opp"] == "PASS" else "WATCH"
