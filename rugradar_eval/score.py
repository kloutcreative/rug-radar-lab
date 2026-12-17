"""Rug Radar score, version rr-2.0. Pure function, no network.

Mirrors the scoring in Rug Radar's index.html (keep the two in sync; the version string
must change whenever either changes). Inputs are the raw RugCheck /report JSON (or None)
and the raw DexScreener /tokens/v1 pair list (or None).

Four separate outputs, never merged into "good trade":
  structural   0-100 risk from contract / supply / liquidity
  manipulation 0-100 risk from insiders, bundles, creator history
  market       informational only (momentum, age, pump); NOT part of the verdict
  confidence   0-100 share of the key inputs that were actually present

Unknown is never treated as safe: missing inputs lower confidence, and confidence < 60
forces the verdict UNVERIFIED, and so does a missing RugCheck report, holder list or
market pair (unless visible red flags already make it SKETCHY).
"""
from __future__ import annotations

VERSION = "rr-2.0"

PUMP_MARKETS = {"pump_fun", "pump_fun_amm"}


def _pairs_for(mint, pairs):
    out = [p for p in (pairs or []) if (p.get("baseToken") or {}).get("address") == mint]
    return out or list(pairs or [])


def pick_pair(mint, pairs):
    ps = _pairs_for(mint, pairs)
    if not ps:
        return None
    return sorted(ps, key=lambda p: ((p.get("liquidity") or {}).get("usd") or 0, p.get("dexId") == "pumpfun"), reverse=True)[0]


def stage_of(mint, rc, pair):
    """curve = still on the pump.fun bonding curve; pump_amm = graduated to PumpSwap; other."""
    kinds = {m.get("marketType") for m in (rc or {}).get("markets") or []}
    if "pump_fun_amm" in kinds or (pair and pair.get("dexId") == "pumpswap"):
        return "pump_amm"
    if "pump_fun" in kinds or (pair and pair.get("dexId") == "pumpfun") or (mint.endswith("pump") and not kinds):
        return "curve"
    return "other"


def score(mint, rc, pairs, now_ms=None):
    f = []  # (axis, level, title, detail)  level: r / y / g / u (unknown) / n (not applicable)

    def add(axis, level, title, detail):
        f.append((axis, level, title, detail))

    pair = pick_pair(mint, pairs)
    stage = stage_of(mint, rc, pair)
    pump = stage in ("curve", "pump_amm")
    have = {"rugcheck": rc is not None, "holders": False, "pair": pair is not None,
            "liquidity_or_curve": False, "price": bool(pair and pair.get("priceUsd"))}
    S = M = 0

    if rc is None:
        add("data", "u", "Safety scan unavailable", "RugCheck didn't answer. Contract, holder and insider checks are unknown.")
    else:
        t = rc.get("token") or {}
        if rc.get("rugged"):
            S = 100
            add("structural", "r", "Already rugged", "RugCheck has marked this token as rugged.")
        # Mint / freeze / LP are enforced by the pump.fun program: always clean, so they carry no signal.
        if pump:
            add("structural", "n", "Mint, freeze & LP: set by pump.fun", "Always locked on pump.fun coins, so they don't tell you anything here.")
        else:
            if t.get("mintAuthority"):
                S += 40; add("structural", "r", "Dev can mint more", "Mint authority is still on.")
            else:
                add("structural", "g", "Mint locked", "No one can print more supply.")
            if t.get("freezeAuthority"):
                S += 40; add("structural", "r", "Dev can freeze your coins", "Freeze authority is on.")
            else:
                add("structural", "g", "Freeze off", "Your tokens can't be frozen.")
            lps = [m["lp"]["lpLockedPct"] for m in rc.get("markets") or [] if (m.get("lp") or {}).get("lpLockedPct") is not None]
            if not lps:
                add("structural", "u", "Liquidity lock unknown", "No pool data, so the pool could be pulled.")
            else:
                best = max(lps)
                if best < 50:
                    S += 35; add("structural", "r", f"Only {best:.0f}% of liquidity locked", "The dev can pull the pool.")
                elif best < 90:
                    S += 15; add("structural", "y", f"{best:.0f}% of liquidity locked", "Part of the pool can be pulled.")
                else:
                    add("structural", "g", "Liquidity locked", "The pool can't be pulled.")

        skip = {k for k, v in (rc.get("knownAccounts") or {}).items() if (v or {}).get("type") != "CREATOR"}
        for m in rc.get("markets") or []:
            skip.update(v for v in m.values() if isinstance(v, str))
        holders = [h for h in rc.get("topHolders") or [] if h.get("address") not in skip and h.get("owner") not in skip][:10]
        if holders:
            have["holders"] = True
            top10 = sum(h.get("pct") or 0 for h in holders)
            big = holders[0].get("pct") or 0
            if top10 > 50:
                S += 30; add("structural", "r", f"Top 10 wallets hold {top10:.0f}%", "Supply is stacked in a few hands.")
            elif top10 > 30:
                S += 15; add("structural", "y", f"Top 10 wallets hold {top10:.0f}%", "Concentrated.")
            else:
                add("structural", "g", f"Top 10 wallets hold {top10:.0f}%", "Spread out (pools excluded).")
            if big > 20:
                S += 20; add("structural", "r", f"One wallet holds {big:.0f}%", "A single wallet can end this coin.")
            elif big > 10:
                S += 8; add("structural", "y", f"One wallet holds {big:.0f}%", "Heavy top holder.")
        else:
            add("structural", "u", "Holder data missing", "Can't see who holds the supply yet.")

        dec = t.get("decimals")
        sup = (t.get("supply") or 0) / 10 ** dec if dec is not None and t.get("supply") else 0
        cb = (rc.get("creatorBalance") or 0) / 10 ** (dec or 0) / sup * 100 if sup else 0
        if cb > 5:
            S += 10; add("structural", "y", f"Dev still holds {cb:.0f}%", "That bag can drop anytime.")

        net = max([n.get("size") or 0 for n in rc.get("insiderNetworks") or []] + [rc.get("graphInsidersDetected") or 0])
        ins = sum(1 for h in holders if h.get("insider"))
        if net >= 5 or ins >= 3:
            M += 35; add("manipulation", "r", f"Insider network of {max(net, ins)} wallets", "Linked wallets bought together. Classic bundle setup.")
        elif net or ins:
            M += 15; add("manipulation", "y", f"{max(net, ins)} linked insider wallet(s)", "Some top wallets are linked.")
        else:
            add("manipulation", "g", "No insider network found", "RugCheck found no linked wallet group.")
        for r in rc.get("risks") or []:
            name = (r.get("name") or "")
            lvl = r.get("level")
            if lvl not in ("danger", "warn"):
                continue
            low = name.lower()
            if any(k in low for k in ("mint authority", "freeze authority", "top 10", "single holder", "liquidity", "lp ", "insider")):
                continue  # already scored above
            if "creator" in low or "rug" in low or "bundle" in low or "sniper" in low:
                M += 40 if lvl == "danger" else 15
                add("manipulation", "r" if lvl == "danger" else "y", name, (r.get("description") or "") + (f" ({r['value']})" if r.get("value") else ""))
            else:
                S += 15 if lvl == "danger" else 5
                add("structural", "r" if lvl == "danger" else "y", name, (r.get("description") or "") + (f" ({r['value']})" if r.get("value") else ""))

    mk = {}
    if pair:
        liq = (pair.get("liquidity") or {}).get("usd")
        have["liquidity_or_curve"] = liq is not None or stage == "curve"
        m5 = (pair.get("txns") or {}).get("m5") or {}
        b, s = m5.get("buys") or 0, m5.get("sells") or 0
        created = pair.get("pairCreatedAt")
        mk = {"price_usd": float(pair["priceUsd"]) if pair.get("priceUsd") else None,
              "mcap": pair.get("marketCap") or pair.get("fdv"), "liquidity_usd": liq,
              "m5_buys": b, "m5_sells": s, "h1_change": (pair.get("priceChange") or {}).get("h1"),
              "m5_change": (pair.get("priceChange") or {}).get("m5"),
              "age_s": (now_ms - created) / 1000 if (now_ms and created) else None, "dex": pair.get("dexId")}
        if stage != "curve" and liq is not None and liq < 5000:
            add("market", "y", f"Thin liquidity: ${liq:,.0f}", "Big sells slip hard.")
        if s > 10 and s > 2 * b:
            add("market", "r", "Getting dumped right now", f"{s} sells vs {b} buys in 5 min.")
        if (mk["h1_change"] or 0) > 300:
            add("market", "y", f"Already up {mk['h1_change']:.0f}% this hour", "Late buyers are usually the exit.")
    else:
        add("data", "u", "No market data yet", "DexScreener hasn't indexed this coin yet.")

    conf = round(100 * sum(have.values()) / len(have))
    S, M = min(100, S), min(100, M)
    risk = min(100, S + M)
    essentials = have["rugcheck"] and have["holders"] and have["pair"]
    if risk >= 45:
        verdict = "SKETCHY"  # red flags we can see are real even when other data is missing
    elif not essentials or conf < 60:
        verdict = "UNVERIFIED"  # never call a coin clean on partial data
    elif risk >= 15:
        verdict = "CAREFUL"
    else:
        verdict = "NO RED FLAGS"
    return {"version": VERSION, "mint": mint, "stage": stage, "structural": S, "manipulation": M,
            "risk": risk, "confidence": conf, "inputs": have, "verdict": verdict, "market": mk,
            "flags": [list(x) for x in f]}
