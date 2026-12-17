// CT1-CF copy-trade tracker. SIMULATION / RESEARCH ONLY: no wallet keys, no signing, no orders.
// Watches public Solana wallets, logs their swaps, and paper-copies $5 per buy at the price we see
// when we detect it (up to ~1 min late, so copy results are a pessimistic bound).
const EXP = "CT1-CF";
const NTFY = "https://ntfy.sh/rugradar-micah-7f3k9q2x", SITE = "https://rug-radar-6vf.pages.dev";
const RCS = "https://api.rugcheck.xyz/v1/tokens/", NL = String.fromCharCode(10);
let HOOK = null, PUSHLOG = [];
async function push(title, body, click, tags = "", prio = "default") {
  // Discord webhook if Micah set DISCORD_WEBHOOK (ntfy.sh rate-limits Cloudflare's shared IPs)
  if (HOOK) {
    try {
      const r = await fetch(HOOK, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ username: "Rug Radar", embeds: [{ title: title.slice(0, 250), description: body.slice(0, 1800), url: click || SITE, color: prio === "high" ? 0xff4d5e : 0x19e08a }] }) });
      PUSHLOG.push("discord " + r.status); if (r.ok) return;
    } catch (e) { PUSHLOG.push("discord err"); }
  }
  try {
    const r = await fetch(NTFY, { method: "POST", body, headers: { Title: title.replace(/[^\x20-\x7E]/g, ""), Click: click || SITE, Tags: tags || "bell", Priority: prio } });
    PUSHLOG.push("ntfy " + r.status);
  } catch (e) { PUSHLOG.push("ntfy err"); }
}
async function rugLine(mint) {
  try {
    const r = await fetch(RCS + mint + "/report/summary"); if (!r.ok) return "Rug check: no data yet";
    const j = await r.json(), risks = (j.risks || []).filter(x => x.level === "danger").map(x => x.name).slice(0, 2);
    return risks.length ? `Rug check: DANGER - ${risks.join(", ")}` : `Rug check: no danger flags (RugCheck score ${j.score_normalised ?? j.score ?? "?"})`;
  } catch (e) { return "Rug check: unavailable"; }
}
let RPCS = ["https://solana-rpc.publicnode.com", "https://api.mainnet-beta.solana.com"];
// Free Helius key (set by Micah as the HELIUS_KEY secret in Cloudflare); public RPCs rate-limit Cloudflare IPs.
const setRpcs = env => { if (env.HELIUS_KEY) RPCS = [`https://mainnet.helius-rpc.com/?api-key=${env.HELIUS_KEY}`, "https://solana-rpc.publicnode.com"]; };
const DEX = "https://api.dexscreener.com/tokens/v1/solana/";
const WSOL = "So11111111111111111111111111111111111111112";
const STABLE = new Set(["EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"]);
const P = { size: 5, buySlip: 0.03, sellSlip: 0.05, fee: 0.01, maxWallets: 20, txPerTick: 30, perWallet: 6, sigLimit: 100, timeoutH: 24 };
const SEED = [
  ["5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij", "slingoor"], ["862TYSvRYoiHAK3F3WwTRYAfuGiQaGdxedN9AGvRGWo2", "Wugi"],
  ["78N177fzNJpp8pG49xDv1efYcTMSzo9tPTKEA9mAVkh2", "Sheep"], ["5dzH7gh5FjtrxUwtfBufJyTBA4fyCUGheZsdYQsE9vag", "Hermes"],
  ["95TWoKkvv2z85EXBzd2z6NwbxH2f54AvwuCA9x3NoKep", "Killua"], ["GJA1HEbxGnqBhBifH9uQauzXSB53to5rhDrzmKxhSU65", "Latuche"],
  ["2X4H5Y9C4Fy6Pf3wpq8Q4gMvLcWvfrrwDv2bdR8AAwQv", "Orange"], ["2T5NgDDidkvhJQg8AHDi74uCFwgp25pYFMRZXBaCUNBH", "Idontpaytaxes"],
  ["G6fUXjMKPJzCY1rveAE6Qm7wy5U3vZgKDJmN1VPAdiZC", "clukz"], ["6S8GezkxYUfZy9JPtYnanbcZTMB87Wjt1qx3c6ELajKC", "Nyhrox"],
];
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS wallets(addr TEXT PRIMARY KEY, label TEXT, added_ms INT, last_sig TEXT, added_by TEXT)",
  "CREATE TABLE IF NOT EXISTS trades(sig TEXT PRIMARY KEY, wallet TEXT, t_ms INT, seen_ms INT, mint TEXT, sym TEXT, side TEXT, sol REAL, tokens REAL, wprice REAL, cprice REAL, sol_usd REAL)",
  "CREATE INDEX IF NOT EXISTS tw ON trades(wallet, t_ms)",
  "CREATE TABLE IF NOT EXISTS health(t_ms INT, kind TEXT, detail TEXT)",
];
const cors = { "content-type": "application/json", "access-control-allow-origin": "*", "access-control-allow-methods": "GET,POST,OPTIONS", "access-control-allow-headers": "content-type" };
const wait = ms => new Promise(r => setTimeout(r, ms));

async function rpc(method, params) {
  let last;
  for (let i = 0; i < 3; i++) {
    const url = RPCS[i % RPCS.length];
    try {
      const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) });
      const j = await r.json();
      if (j.result !== undefined) return j.result;
      last = JSON.stringify(j.error || j).slice(0, 120);
    } catch (e) { last = String(e).slice(0, 120); }
    await wait(400);
  }
  throw new Error(`rpc ${method}: ${last}`);
}

// Net SOL and token changes for `w` in one transaction. Returns null if it isn't a token<->SOL swap.
export function parseSwap(tx, w) {
  if (!tx || !tx.meta || tx.meta.err) return null;
  const m = tx.meta, msg = tx.transaction.message;
  const keys = [...msg.accountKeys.map(k => typeof k === "string" ? k : k.pubkey), ...(m.loadedAddresses?.writable || []), ...(m.loadedAddresses?.readonly || [])];
  const i = keys.indexOf(w);
  let sol = i >= 0 ? (m.postBalances[i] - m.preBalances[i]) / 1e9 : 0;
  if (i === 0) sol += m.fee / 1e9;
  const d = {};
  for (const [k, arr] of [[0, m.preTokenBalances || []], [1, m.postTokenBalances || []]])
    for (const b of arr) if (b.owner === w) { (d[b.mint] ||= [0, 0])[k] += Number(b.uiTokenAmount.uiAmountString || 0); }
  let wsol = 0; const toks = [];
  for (const [mint, [a, b]] of Object.entries(d)) { const x = b - a; if (Math.abs(x) < 1e-12) continue; if (mint === WSOL) wsol += x; else if (!STABLE.has(mint)) toks.push([mint, x]); }
  sol += wsol;
  if (toks.length !== 1) return null;
  const [mint, tokens] = toks[0];
  if (tokens > 0 && sol < -0.0005) return { mint, side: "buy", sol: -sol, tokens };
  if (tokens < 0 && sol > 0.0005) return { mint, side: "sell", sol, tokens: -tokens };
  return null;
}

async function dexMany(mints) {
  const out = {};
  for (let i = 0; i < mints.length; i += 30) {
    const r = await fetch(DEX + mints.slice(i, i + 30).join(","));
    if (!r.ok) throw new Error("dex " + r.status);
    for (const p of await r.json()) {
      const a = p.baseToken?.address; if (!a || p.quoteToken?.address !== WSOL) continue;
      const liq = p.liquidity?.usd || 0;
      if (!out[a] || liq > out[a].liq) out[a] = { pn: Number(p.priceNative), pu: Number(p.priceUsd), sym: p.baseToken.symbol, liq, mc: p.marketCap || p.fdv };
    }
  }
  return out;
}

async function tick(env) {
  setRpcs(env); HOOK = env.DISCORD_WEBHOOK || null; PUSHLOG = [];
  const db = env.DB, now = Date.now();
  for (const s of SCHEMA) await db.prepare(s).run();
  const have = (await db.prepare("SELECT COUNT(*) n FROM wallets").first()).n;
  if (!have) for (const [a, l] of SEED) await db.prepare("INSERT OR IGNORE INTO wallets VALUES(?,?,?,?,?)").bind(a, l, now, null, "seed").run();
  const all = (await db.prepare("SELECT * FROM wallets ORDER BY added_ms").all()).results;
  // Over 12 wallets: each wallet is polled every other minute, so the free RPC plan stays under its monthly credits.
  const every = Math.ceil(all.length / 12), slot = Math.floor(now / 60000) % every;
  const wallets = all.filter((_, i) => i % every === slot);
  let budget = P.txPerTick, found = [], errs = 0, overflow = 0;
  for (const w of wallets) {
    try {
      if (!w.last_sig) { // first sight: start from now, no backfill
        const s = await rpc("getSignaturesForAddress", [w.addr, { limit: 1 }]);
        await db.prepare("UPDATE wallets SET last_sig=? WHERE addr=?").bind(s[0]?.signature || "none", w.addr).run();
        continue;
      }
      const opt = { limit: P.sigLimit }; if (w.last_sig !== "none") opt.until = w.last_sig;
      const sigs = (await rpc("getSignaturesForAddress", [w.addr, opt])).reverse(); // oldest first
      if (sigs.length === P.sigLimit) overflow++;
      let lastDone = null;
      let mine = 0;
      for (const s of sigs) {
        if (s.err) { lastDone = s.signature; continue; } // failed sniper retries: skip without fetching
        if (budget <= 0 || mine >= P.perWallet) break;
        budget--; mine++;
        const tx = await rpc("getTransaction", [s.signature, { encoding: "json", maxSupportedTransactionVersion: 1, commitment: "confirmed" }]);
        const sw = parseSwap(tx, w.addr);
        if (sw) found.push({ ...sw, sig: s.signature, wallet: w.addr, t_ms: (s.blockTime || tx?.blockTime || now / 1000) * 1000 });
        lastDone = s.signature;
        await wait(120);
      }
      if (lastDone) await db.prepare("UPDATE wallets SET last_sig=? WHERE addr=?").bind(lastDone, w.addr).run();
    } catch (e) { errs++; await db.prepare("INSERT INTO health VALUES(?,?,?)").bind(now, "rpc_error", `${w.label}: ${String(e).slice(0, 140)}`).run(); }
    await wait(150);
  }
  let priced = 0, px = {};
  if (found.length) {
    try { px = await dexMany([...new Set(found.map(f => f.mint))]); } catch (e) { await db.prepare("INSERT INTO health VALUES(?,?,?)").bind(now, "dex_error", String(e).slice(0, 140)).run(); }
    const seen = Date.now();
    for (const f of found) {
      const q = px[f.mint]; if (q) priced++;
      await db.prepare("INSERT OR IGNORE INTO trades VALUES(?,?,?,?,?,?,?,?,?,?,?,?)")
        .bind(f.sig, f.wallet, f.t_ms, seen, f.mint, q?.sym || null, f.side, f.sol, f.tokens, f.sol / f.tokens, q ? q.pn : null, q && q.pn ? q.pu / q.pn : null).run();
    }
  }
  // Phone alerts: one per new buy, with a quick rug check (paper research only)
  if (found.length) {
    const names = Object.fromEntries(all.map(w => [w.addr, w.label]));
    const pxs = px;
    for (const f of found.filter(f => f.side === "buy").slice(0, 6)) {
      const q = pxs[f.mint], sym = q?.sym || f.mint.slice(0, 4), usd = q?.pu && q?.pn ? f.sol * q.pu / q.pn : null;
      const mc = q?.mc ? ` | mcap $${q.mc >= 1e6 ? (q.mc / 1e6).toFixed(2) + "M" : Math.round(q.mc / 1e3) + "K"}` : "";
      await push(`${names[f.wallet]} bought $${sym}`, [`${usd ? "$" + Math.round(usd) + " in" : f.sol.toFixed(2) + " SOL in"}${mc}`, await rugLine(f.mint), "Tap to run the full Rug Radar scan. Paper research, not a buy call."].join(NL), `${SITE}/#scan=${f.mint}`, "eyes");
    }
  }
  // Daily summary at 14:00 UTC (8 AM Houston)
  const d = new Date(now);
  if (d.getUTCHours() === 14 && d.getUTCMinutes() === 0) {
    const tr = (await db.prepare("SELECT wallet,t_ms,seen_ms,mint,sym,side,sol,cprice,sol_usd FROM trades WHERE t_ms>?").bind(now - 864e5).all()).results;
    const g = {}; for (const t of tr) (g[t.wallet] ||= []).push(t);
    const rows = all.map(w => ({ l: w.label, ...stats(rounds(g[w.addr] || [], now)) })).filter(x => x.trades);
    const tot = rows.reduce((a, x) => a + x.copy_pnl, 0);
    const best = rows.sort((a, b) => b.copy_pnl - a.copy_pnl)[0];
    await push("Rug Radar daily", [`Last 24h: ${tr.length} wallet trades, copy P/L ${tot >= 0 ? "+" : "-"}$${Math.abs(tot).toFixed(2)} (fake $5 each).`, best ? `Best wallet: ${best.l} ${best.copy_pnl >= 0 ? "+" : "-"}$${Math.abs(best.copy_pnl).toFixed(2)}` : "", "Grading: Dec 24 + Dec 31. Open the dashboard for details."].filter(Boolean).join(NL), SITE, "bar_chart");
  }
  // Breakage alert: every wallet failed this tick (max one per hour)
  if (errs && errs === wallets.length) {
    const last = await db.prepare("SELECT MAX(t_ms) t FROM health WHERE kind='alerted'").first();
    if (!last?.t || now - last.t > 36e5) { await push("Copy tracker is failing", `All ${errs} wallet checks failed this minute. Data source may be down.`, SITE, "warning", "high"); await db.prepare("INSERT INTO health VALUES(?,?,?)").bind(now, "alerted", "rpc").run(); }
  }
  await db.prepare("INSERT INTO health VALUES(?,?,?)").bind(now, "tick", `wallets=${wallets.length}/${all.length} swaps=${found.length} priced=${priced} rpc_err=${errs} overflow=${overflow} tx_used=${P.txPerTick - budget}${PUSHLOG.length ? " push=" + PUSHLOG.join(",") : ""}`).run();
  await db.prepare("DELETE FROM health WHERE t_ms < ?").bind(now - 3 * 864e5).run();
}

// Turns a wallet's trade log into round trips: our copy buys at the first buy we saw, sells at the first sell we saw.
export function rounds(trades, nowMs) {
  const by = {}, out = [];
  for (const t of trades) (by[t.mint] ||= []).push(t);
  for (const [mint, ts] of Object.entries(by)) {
    ts.sort((a, b) => a.t_ms - b.t_ms);
    let i = 0;
    while (i < ts.length) {
      const b = ts.findIndex((t, k) => k >= i && t.side === "buy"); if (b < 0) break;
      const s = ts.findIndex((t, k) => k > b && t.side === "sell");
      const buys = ts.slice(b, s < 0 ? ts.length : s).filter(t => t.side === "buy");
      const sells = s < 0 ? [] : ts.slice(s).filter(t => t.side === "sell");
      const nextBuy = s < 0 ? -1 : ts.findIndex((t, k) => k > s && t.side === "buy");
      const sellsIn = nextBuy < 0 ? sells : sells.filter(t => t.t_ms < ts[nextBuy].t_ms);
      const B = ts[b], S = s >= 0 ? ts[s] : null;
      const solIn = buys.reduce((a, t) => a + t.sol, 0), solOut = sellsIn.reduce((a, t) => a + t.sol, 0);
      const r = { mint, sym: B.sym, buy_ms: B.t_ms, sell_ms: S?.t_ms || null, delay_s: Math.round((B.seen_ms - B.t_ms) / 1000), w_in: solIn, w_out: solOut, w_pnl_pct: S ? (solOut / solIn - 1) * 100 : null, sol_usd: B.sol_usd };
      if (B.cprice && S?.cprice) {
        const entry = B.cprice * (1 + P.buySlip), exit = S.cprice * (1 - P.sellSlip);
        const val = P.size * (1 - P.fee) * (exit / entry) * (1 - P.fee);
        r.c_pnl = val - P.size; r.c_pct = (val / P.size - 1) * 100; r.c_state = "closed";
      } else if (B.cprice && !S) r.c_state = (nowMs - B.t_ms > P.timeoutH * 36e5) ? "timeout" : "open", r.c_entry = B.cprice;
      else r.c_state = "no_price";
      out.push(r);
      if (nextBuy < 0) break; i = nextBuy;
    }
  }
  return out.sort((a, b) => b.buy_ms - a.buy_ms);
}

function stats(rs) {
  const closed = rs.filter(r => r.c_state === "closed"), wclosed = rs.filter(r => r.w_pnl_pct != null);
  const sum = a => a.reduce((x, y) => x + y, 0);
  return {
    trades: rs.length, closed: closed.length, open: rs.filter(r => r.c_state === "open").length,
    copy_pnl: +sum(closed.map(r => r.c_pnl)).toFixed(2),
    copy_win: closed.length ? Math.round(100 * closed.filter(r => r.c_pnl > 0).length / closed.length) : null,
    wallet_pnl_sol: +sum(wclosed.map(r => r.w_out - r.w_in)).toFixed(3),
    wallet_win: wclosed.length ? Math.round(100 * wclosed.filter(r => r.w_out > r.w_in).length / wclosed.length) : null,
    avg_delay_s: rs.length ? Math.round(sum(rs.map(r => r.delay_s)) / rs.length) : null,
    last_ms: rs[0]?.buy_ms || null,
  };
}

export default {
  async scheduled(event, env, ctx) { ctx.waitUntil(tick(env)); },
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: cors });
    const u = new URL(req.url), db = env.DB, J = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: cors });
    try {
      if (u.pathname === "/test-alert") { HOOK = env.DISCORD_WEBHOOK || null; PUSHLOG = []; await push("Rug Radar alerts are on", "You'll get a ping when a tracked wallet buys, plus a daily summary at 8 AM.", SITE, "white_check_mark"); return J({ ok: true, sent: PUSHLOG }); }
      if (u.pathname === "/status") {
        return J({ experiment: EXP, label: "SIMULATED / paper only", source: env.HELIUS_KEY ? "helius" : "public_rpc", wallets: (await db.prepare("SELECT COUNT(*) n FROM wallets").first()).n,
          trades: (await db.prepare("SELECT COUNT(*) n FROM trades").first()).n,
          last_ticks: (await db.prepare("SELECT * FROM health ORDER BY t_ms DESC LIMIT 6").all()).results });
      }
      if (u.pathname === "/wallets" && req.method === "GET") {
        const since = Date.now() - 30 * 864e5;
        const ws = (await db.prepare("SELECT addr,label,added_ms,added_by FROM wallets ORDER BY added_ms").all()).results;
        const tr = (await db.prepare("SELECT wallet,t_ms,seen_ms,mint,sym,side,sol,cprice,sol_usd FROM trades WHERE t_ms>?").bind(since).all()).results;
        const g = {}; for (const t of tr) (g[t.wallet] ||= []).push(t);
        return J({ params: P, wallets: ws.map(w => ({ ...w, ...stats(rounds(g[w.addr] || [], Date.now())) })) });
      }
      if (u.pathname === "/wallets" && req.method === "POST") {
        const b = await req.json().catch(() => ({}));
        const addr = String(b.addr || "").trim(), label = String(b.label || "").trim().slice(0, 24) || addr.slice(0, 6);
        if (!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(addr)) return J({ error: "That doesn't look like a Solana wallet address." }, 400);
        const n = (await db.prepare("SELECT COUNT(*) n FROM wallets").first()).n;
        if (n >= P.maxWallets) return J({ error: `Max ${P.maxWallets} wallets. Ask Micah to remove one.` }, 400);
        const r = await db.prepare("INSERT OR IGNORE INTO wallets VALUES(?,?,?,?,?)").bind(addr, label, Date.now(), null, "dashboard").run();
        return J({ ok: true, added: r.meta.changes === 1 });
      }
      if (u.pathname === "/trades") {
        const w = u.searchParams.get("wallet") || "";
        const tr = (await db.prepare("SELECT * FROM trades WHERE wallet=? ORDER BY t_ms DESC LIMIT 400").bind(w).all()).results;
        return J({ rounds: rounds(tr, Date.now()).slice(0, 60) });
      }
      return J({ ok: true, endpoints: ["/status", "/wallets", "/trades?wallet="] });
    } catch (e) {
      if (String(e).includes("no such table")) return J({ wallets: [], rounds: [], note: "warming up" });
      return J({ error: String(e).slice(0, 200) }, 500);
    }
  },
};
