// PX1 paper bot. PAPER ONLY: no wallet, no keys, no signing, no real orders.
// Reads RR1 decisions + RR2 pre-decision snapshots (read-only), applies the Rug Radar rules
// (rr-2.0 verdict + RR2 opportunity), and paper-trades CANDIDATE coins with realistic costs.
const SITE = "https://rug-radar-6vf.pages.dev", NTFY = "https://ntfy.sh/rugradar-micah-7f3k9q2x";
const DEX = "https://api.dexscreener.com/tokens/v1/solana/";
const LIMITS = { bankroll_start: 200, size_usd: 20, max_open: 5, daily_loss_stop_usd: 40, max_entries_per_day: 20, tp_mult: 1.5, sl_mult: 0.6, timeout_min: 15, max_signal_age_min: 3, vanish_min: 10 };
// Realistic retail costs (docs/research/03_execution.md, "realistic" column)
const BASE_COSTS = { buy_slip: 0.08, sell_slip: 0.05, fee_each_side: 0.0225, priority_usd_each_side: 0.45, fail_prob: 0.25, sell_retry_prob: 0.15 };
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT)",
  "CREATE TABLE IF NOT EXISTS pos(mint TEXT PRIMARY KEY, sym TEXT, entry_ms INT, entry_px REAL, tokens REAL, cost_usd REAL, last_px REAL, last_ms INT, half INT DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY AUTOINCREMENT, mint TEXT, sym TEXT, entry_ms INT, exit_ms INT, entry_px REAL, exit_px REAL, cost_usd REAL, proceeds_usd REAL, pnl_usd REAL, pnl_pct REAL, reason TEXT)",
  "CREATE TABLE IF NOT EXISTS health(t_ms INT, kind TEXT, detail TEXT)",
];
// Two paper bots side by side. "safe" = original rules (tables unprefixed). "risky" = looser entries, wider stop,
// longer hold, sells half at 2x and lets the rest run (stop moves to break-even after the half sells).
// Snipe arm: buys EVERY new coin the moment our tracker first sees it (no filters). Uses harsher sniping costs:
// contested launches mean bigger slippage, more failed buys and higher priority tips. Our feed is seconds-to-minutes
// late, so this tests "buy instantly, no checks", not true same-block sniping.
const SNIPE_COSTS = { buy_slip: 0.15, sell_slip: 0.12, fee_each_side: 0.0225, priority_usd_each_side: 1.0, fail_prob: 0.4, sell_retry_prob: 0.25 };
const CHAMP = /*__CHAMP__*/{"v": 1, "rule": {"b5": 0, "ratio": 2, "liq": 5000}, "tp": 3, "sl": 0.7, "timeout": 60, "since": "2026-12-19", "why": "E1 seed (same as Lab bot)"};
const ARMS = {
  safe: { id: "safe", label: "Safe bot", p: "", L: LIMITS, accept: (cv) => cv === "CANDIDATE", half: false },
  lab1: { id: "lab1", label: "Lab bot", p: "l_", lab: true, rule: { b5: 0, ratio: 2, liq: 5000 }, L: { ...LIMITS, tp_mult: 3, sl_mult: 0.7, timeout_min: 60, max_signal_age_min: 3 }, accept: (cv) => cv === "LAB", half: false },
  champ: { id: "champ", label: "Champion", p: "c" + CHAMP.v + "_", lab: true, rule: CHAMP.rule, L: { ...LIMITS, tp_mult: CHAMP.tp, sl_mult: CHAMP.sl, timeout_min: CHAMP.timeout, max_signal_age_min: 3 }, accept: (cv) => cv === "LAB", half: false },
  snipe: { id: "snipe", label: "Snipe bot", p: "s_", snipe: true, C: SNIPE_COSTS, L: { ...LIMITS, size_usd: 10, max_open: 5, max_entries_per_day: 40, tp_mult: 1.5, sl_mult: 0.6, timeout_min: 5, max_signal_age_min: 2 }, accept: (cv) => cv === "SNIPE", half: false },
  risky: { id: "risky", label: "Risky bot", p: "b_", L: { ...LIMITS, tp_mult: 2, sl_mult: 0.4, timeout_min: 60, runner_mult: 5 }, accept: (cv, v, opp) => (v === "NO RED FLAGS" || v === "CAREFUL") && opp === "PASS", half: true },
};
const wrap = (db, A) => ({ prepare: q => db.prepare(A.p ? q.replace(/\b(kv|pos|trades|health)\b/g, A.p + "$1") : q) });
const cors = { "content-type": "application/json", "access-control-allow-origin": "*" };

// Copied from Rug Radar index.html (rr-2.0 + RR2 opportunity rules). Keep in sync.
const money=n=>n==null||isNaN(n)?'—':'$'+(n>=1e9?(n/1e9).toFixed(2)+'B':n>=1e6?(n/1e6).toFixed(2)+'M':n>=1e3?(n/1e3).toFixed(1)+'K':n>=1?(+n).toFixed(2):Number(n).toPrecision(3));
function pickPair(mint,pairs){let ps=(pairs||[]).filter(p=>p.baseToken?.address===mint);if(!ps.length)ps=pairs||[];if(!ps.length)return null;
  return ps.slice().sort((a,b)=>((b.liquidity?.usd||0)-(a.liquidity?.usd||0))||((b.dexId==='pumpfun')-(a.dexId==='pumpfun')))[0]}
function stageOf(mint,rc,pair){const k=new Set((rc?.markets||[]).map(m=>m.marketType));
  if(k.has('pump_fun_amm')||pair?.dexId==='pumpswap')return'pump_amm';
  if(k.has('pump_fun')||pair?.dexId==='pumpfun'||(mint.endsWith('pump')&&!k.size))return'curve';return'other'}
function analyze(mint,rc,pairs){
  const f=[];const add=(ax,l,t,d)=>f.push([l,t,d,ax]);
  const pair=pickPair(mint,pairs),stage=stageOf(mint,rc,pair),pump=stage!=='other';
  const have={rugcheck:!!rc,holders:false,pair:!!pair,liq:false,price:!!pair?.priceUsd};
  let S=0,M=0,holders=[],top10=null;
  if(!rc)add('data','u','Safety scan unavailable','RugCheck didn\'t answer. Contract, holder and insider checks are unknown.');
  else{
    const t=rc.token||{};
    if(rc.rugged){S=100;add('structural','r','Already rugged','RugCheck has marked this token as rugged.')}
    if(pump)add('structural','n','Mint, freeze & LP: set by pump.fun','Always locked on pump.fun coins, so they don\'t tell you anything here.');
    else{
      if(t.mintAuthority){S+=40;add('structural','r','Dev can mint more','Mint authority is still on. They can print new supply and dump it on you.')}else add('structural','g','Mint locked','No one can print more supply.');
      if(t.freezeAuthority){S+=40;add('structural','r','Dev can freeze your coins','Freeze authority is on. They can lock your tokens so you can\'t sell.')}else add('structural','g','Freeze off','Your tokens can\'t be frozen.');
      const lps=(rc.markets||[]).map(m=>m.lp?.lpLockedPct).filter(x=>x!=null);
      if(!lps.length)add('structural','u','Liquidity lock unknown','No pool data, so the pool could be pulled.');
      else{const b=Math.max(...lps);if(b<50){S+=35;add('structural','r',`Only ${b.toFixed(0)}% of liquidity locked`,'The dev can pull the pool.')}
        else if(b<90){S+=15;add('structural','y',`${b.toFixed(0)}% of liquidity locked`,'Part of the pool can be pulled.')}else add('structural','g','Liquidity locked','The pool can\'t be pulled.')}
    }
    const skip=new Set();
    Object.entries(rc.knownAccounts||{}).forEach(([k,v])=>{if(v?.type!=='CREATOR')skip.add(k)});
    (rc.markets||[]).forEach(m=>Object.values(m||{}).forEach(v=>{if(typeof v==='string')skip.add(v)}));
    holders=(rc.topHolders||[]).filter(h=>!skip.has(h.address)&&!skip.has(h.owner)).slice(0,10);
    if(holders.length){have.holders=true;top10=holders.reduce((s,h)=>s+(h.pct||0),0);const big=holders[0].pct||0;
      if(top10>50){S+=30;add('structural','r',`Top 10 wallets hold ${top10.toFixed(0)}%`,'Supply is stacked in a few hands. One sell tanks the chart.')}
      else if(top10>30){S+=15;add('structural','y',`Top 10 wallets hold ${top10.toFixed(0)}%`,'Concentrated. Watch those wallets.')}
      else add('structural','g',`Top 10 wallets hold ${top10.toFixed(0)}%`,'Spread out. Pools are excluded.');
      if(big>20){S+=20;add('structural','r',`One wallet holds ${big.toFixed(0)}%`,'A single wallet can end this coin.')}
      else if(big>10){S+=8;add('structural','y',`One wallet holds ${big.toFixed(0)}%`,'The biggest holder is heavy.')}
    }else add('structural','u','Holder data missing','Can\'t see who holds the supply yet.');
    const dec=t.decimals,sup=(dec!=null&&t.supply)?t.supply/10**dec:0;
    const cb=sup?(rc.creatorBalance||0)/10**(dec||0)/sup*100:0;
    if(cb>5){S+=10;add('structural','y',`Dev still holds ${cb.toFixed(0)}%`,'The creator hasn\'t sold yet. That bag can drop anytime.')}
    const net=Math.max(0,rc.graphInsidersDetected||0,...(rc.insiderNetworks||[]).map(n=>n.size||0));
    const ins=holders.filter(h=>h.insider).length,n2=Math.max(net,ins);
    if(net>=5||ins>=3){M+=35;add('manipulation','r',`Insider network of ${n2} wallets`,'Linked wallets bought together. Classic bundle setup.')}
    else if(n2){M+=15;add('manipulation','y',`${n2} linked insider wallet${n2>1?'s':''}`,'Some top wallets are linked.')}
    else add('manipulation','g','No insider network found','RugCheck found no linked wallet group.');
    (rc.risks||[]).forEach(r=>{const lvl=r.level;if(lvl!=='danger'&&lvl!=='warn')return;const low=(r.name||'').toLowerCase();
      if(['mint authority','freeze authority','top 10','single holder','liquidity','lp ','insider'].some(k=>low.includes(k)))return;
      const d=(r.description||'')+(r.value?` (${r.value})`:'');
      if(['creator','rug','bundle','sniper'].some(k=>low.includes(k))){M+=lvl==='danger'?40:15;add('manipulation',lvl==='danger'?'r':'y',r.name,d)}
      else{S+=lvl==='danger'?15:5;add('structural',lvl==='danger'?'r':'y',r.name,d)}});
  }
  if(pair){const liq=pair.liquidity?.usd;have.liq=liq!=null||stage==='curve';const m5=pair.txns?.m5||{};const b=m5.buys||0,s=m5.sells||0;
    if(stage!=='curve'&&liq!=null&&liq<5000)add('market','y',`Thin liquidity: ${money(liq)}`,'Big sells slip hard. You may not get out at the price you see.');
    if(s>10&&s>2*b)add('market','r','Getting dumped right now',`${s} sells vs ${b} buys in the last 5 minutes.`);
    const h1=pair.priceChange?.h1;if(h1>300)add('market','y',`Already up ${h1.toFixed(0)}% this hour`,'You\'d be buying after the pump. Late buyers are usually the exit.');
    const age=pair.pairCreatedAt?Date.now()-pair.pairCreatedAt:null;if(age!=null&&age<36e5)add('market','y',age<6e5?'Brand new':'Under an hour old','Most rugs happen in the first hour.');
  }else add('data','u','No market data yet','DexScreener hasn\'t indexed this coin yet.');
  const conf=Math.round(100*Object.values(have).filter(Boolean).length/Object.keys(have).length);
  S=Math.min(100,S);M=Math.min(100,M);const risk=Math.min(100,S+M);
  const ess=have.rugcheck&&have.holders&&have.pair;
  const v=risk>=45?['r','SKETCHY','Red flags in the contract or the wallets. Most people should skip this one.']
    :(!ess||conf<60)?['u','UNVERIFIED','Key data is missing, so this can\'t be called safe. Treat it as risky.']
    :risk>=15?['y','CAREFUL','Some warning signs. If you trade it, size small and take profits early.']
    :['g','NO RED FLAGS','None of the common rug setups showed up. That\'s not a buy signal.'];
  const ord='ryung';f.sort((a,b)=>ord.indexOf(a[0])-ord.indexOf(b[0]));
  return {f,score:risk,S,M,conf,stage,v,pair,holders,top10};
}


const OPP_LV={strong:1,moderate:.5,weak:0};
function oppSignals(pa,ta,pd,td,rc){
  const h1=(p,k)=>p?.txns?.h1?.[k]??null, mc=p=>p?.marketCap??p?.fdv??null;
  const gap=(td-ta)/1000, fresh=gap>=30&&gap<=180;
  const ba=h1(pa,'buys'),sa=h1(pa,'sells'),bd=h1(pd,'buys'),sd=h1(pd,'sells');
  let flow=fresh&&[ba,sa,bd,sd].every(x=>x!=null),dB=flow?bd-ba:null,dS=flow?sd-sa:null;
  if(flow&&(dB<0||dS<0)){flow=false;dB=dS=null}
  const sg={};
  const ma=mc(pa),md=mc(pd);
  if(!flow||ma==null||md==null)sg.EFF={why:'missing trades or market cap'};
  else if(dB+dS<5)sg.EFF={why:'fewer than 5 trades in 60 s'};
  else{const e=(md-ma)/(dB+dS);sg.EFF={v:e,lv:e>=75?'strong':e>=30?'moderate':'weak',txt:`each trade moved market cap ${money(e)}`}}
  if(!flow)sg.PRES={why:'missing trades'};
  else if(dB+dS<8)sg.PRES={why:'fewer than 8 trades in 60 s'};
  else{const q=dB/(dB+dS);sg.PRES={v:q,lv:(q>=.65&&q<=.92)?'strong':(q>=.55&&q<.65)?'moderate':'weak',txt:`${Math.round(q*100)}% of trades were buys${q>.92?' (too one-sided, looks like bots)':''}`}}
  const hold=rc?.totalHolders;
  if(!hold)sg.BREADTH={why:'no holder count'};
  else if(bd==null||bd<10)sg.BREADTH={why:'fewer than 10 buys'};
  else{const b=hold/bd;sg.BREADTH={v:b,lv:b>=.6?'strong':b>=.35?'moderate':'weak',txt:b>=.6?'lots of different wallets buying':b>=.35?'some repeat wallets':'same few wallets buying over and over'}}
  const pts=Object.values(sg).map(x=>x.lv?OPP_LV[x.lv]:null);
  const known=pts.filter(x=>x!=null);
  const score=known.length?Math.round(100*known.reduce((a,b)=>a+b,0)/3):null;
  const opp=pts.some(x=>x==null)?'UNVERIFIED':(pts.reduce((a,b)=>a+b,0)/3>=.666?'PASS':'FAIL');
  return {sg,score,opp,fresh};
}
function combinedVerdict(v,opp){if(v==='SKETCHY')return'AVOID';if(v==='UNVERIFIED'||opp==='UNVERIFIED')return'UNVERIFIED';return opp==='PASS'?'CANDIDATE':'WATCH'}


// ---- Execution adapters. Only the paper one exists; live is deliberately not implemented. ----
class PaperExecutor {
  constructor(seed, C) { this.seed = seed; this.C = C; }
  luck(mint) { let h = 2166136261; for (const c of this.seed + mint) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return (h >>> 0) / 4294967296; }
  buy(mint, px, usd) {
    if (this.luck(mint) < this.C.fail_prob) return { ok: false, cost: this.C.priority_usd_each_side };
    const fill = px * (1 + this.C.buy_slip), spend = usd * (1 - this.C.fee_each_side);
    return { ok: true, fill, tokens: spend / fill, cost: usd + this.C.priority_usd_each_side };
  }
  sell(tokens, px) {
    if (!px) return { proceeds: 0, fill: 0 };
    const retry = this.luck("sell" + px) < this.C.sell_retry_prob; // failed sell: pay again and get a worse price
    const fill = px * (1 - this.C.sell_slip) * (retry ? 0.9 : 1);
    return { proceeds: Math.max(0, tokens * fill * (1 - this.C.fee_each_side) - this.C.priority_usd_each_side * (retry ? 2 : 1)), fill };
  }
}
class LiveExecutor { buy() { throw new Error("Live trading is not built. Paper only."); } sell() { throw new Error("Live trading is not built."); } }
const executor = (env, costs, arm) => { if ((env.MODE || "paper") !== "paper") throw new Error("MODE must be 'paper'"); return new PaperExecutor("px1-20261217" + (arm || ""), costs); };

const day = ms => new Date(ms).toISOString().slice(0, 10);
async function kv(db, k, d = null) {
  if (!(await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='kv'").first())) return d;
  const r = await db.prepare("SELECT v FROM kv WHERE k=?").bind(k).first(); return r ? JSON.parse(r.v) : d;
}
const setkv = (db, k, v) => db.prepare("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v").bind(k, JSON.stringify(v)).run();
async function push(title, body, click) { try { await fetch(NTFY, { method: "POST", body, headers: { Title: title.replace(/[^\x20-\x7E]/g, ""), Click: click || SITE + "/#bot", Tags: "robot" } }); } catch (e) {} }
async function prices(mints) {
  const out = {};
  for (let i = 0; i < mints.length; i += 30) {
    const r = await fetch(DEX + mints.slice(i, i + 30).join(","));
    if (!r.ok) throw new Error("dex " + r.status);
    for (const p of await r.json()) { const a = p.baseToken?.address; if (a && (!out[a] || (p.liquidity?.usd || 0) > (out[a].liquidity?.usd || 0))) out[a] = p; }
  }
  return out;
}

async function tick(env, A) {
  const LIMITS = A.L, COSTS = A.C || BASE_COSTS, db = wrap(env.DB, A), now = Date.now(), ex = executor(env, COSTS, A.id === "snipe" ? "snipe" : ""), log = [];
  let st = await kv(db, "state", null);
  if (!st) { for (const q of SCHEMA) await db.prepare(q).run(); st = { cash: LIMITS.bankroll_start, cursor: now - 60000, day: day(now), day_pnl: 0, day_entries: 0, signals_today: 0, paused_reason: null, fees: 0 }; }
  if (st.day !== day(now)) { st.day = day(now); st.day_pnl = 0; st.day_entries = 0; st.signals_today = 0; if (st.paused_reason === "daily_loss") st.paused_reason = null; }
  const killed = env.BOT_PAUSED === "1";

  // 1) Exits
  const open = (await db.prepare("SELECT * FROM pos").all()).results;
  let px = {}, dexOk = true;
  if (open.length) { try { px = await prices(open.map(p => p.mint)); } catch (e) { dexOk = false; log.push("dex_err"); } }
  for (const p of open) {
    const q = px[p.mint], cur = q?.priceUsd ? Number(q.priceUsd) : null, ageMin = (now - p.entry_ms) / 6e4;
    let reason = null;
    if (cur) {
      await db.prepare("UPDATE pos SET last_px=?, last_ms=? WHERE mint=?").bind(cur, now, p.mint).run();
      if (A.half && !p.half && cur >= p.entry_px * LIMITS.tp_mult) reason = "half_profit";
      else if (!A.half && cur >= p.entry_px * LIMITS.tp_mult) reason = "take_profit";
      else if (A.half && p.half && cur >= p.entry_px * LIMITS.runner_mult) reason = "take_profit";
      else if (cur <= p.entry_px * (p.half ? 1 : LIMITS.sl_mult)) reason = p.half ? "breakeven_stop" : "stop_loss";
      else if (ageMin >= LIMITS.timeout_min) reason = "timeout";
    } else if (dexOk && (now - (p.last_ms || p.entry_ms)) / 6e4 >= LIMITS.vanish_min) reason = "vanished";
    if (!reason) continue;
    const liq = q?.liquidity?.usd, thin = q && q.dexId !== "pumpfun" && liq != null && liq < 2000;
    const halfSell = reason === "half_profit", qty = halfSell ? p.tokens / 2 : p.tokens, basis = halfSell ? p.cost_usd / 2 : p.cost_usd;
    const s = ex.sell(qty, reason === "vanished" || (thin && liq < 300) ? 0 : thin ? cur * 0.7 : cur);
    const pnl = s.proceeds - basis;
    st.cash += s.proceeds; st.day_pnl += pnl; st.fees += COSTS.priority_usd_each_side;
    await db.prepare("INSERT INTO trades(mint,sym,entry_ms,exit_ms,entry_px,exit_px,cost_usd,proceeds_usd,pnl_usd,pnl_pct,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)")
      .bind(p.mint, p.sym, p.entry_ms, now, p.entry_px, s.fill || null, basis, s.proceeds, pnl, pnl / basis * 100, reason).run();
    if (halfSell) await db.prepare("UPDATE pos SET tokens=?, cost_usd=?, half=1 WHERE mint=?").bind(p.tokens / 2, basis, p.mint).run();
    else await db.prepare("DELETE FROM pos WHERE mint=?").bind(p.mint).run();
    await setkv(db, "state", st);
    await push(`${A.label} sold ${halfSell ? "half of " : ""}$${p.sym} (${reason.replace("_", " ")})`, `${pnl >= 0 ? "+" : "-"}$${Math.abs(pnl).toFixed(2)} on a $${LIMITS.size_usd} paper trade. Fake money.`);
    log.push(`exit ${p.sym} ${reason}`);
  }
  let unreal = 0;
  for (const p of (await db.prepare("SELECT * FROM pos").all()).results) if (p.last_px) unreal += p.tokens * p.last_px * (1 - COSTS.sell_slip) * (1 - COSTS.fee_each_side) - p.cost_usd;
  if (st.day_pnl + Math.min(0, unreal) <= -LIMITS.daily_loss_stop_usd && st.paused_reason !== "daily_loss") { st.paused_reason = "daily_loss"; await push(`${A.label} paused for today`, `Hit the -$${LIMITS.daily_loss_stop_usd} daily loss stop. It restarts at midnight UTC.`); }

  // 2) New signals from RR1 decisions (read-only), with RR2 pre-decision snapshot
  const decs = (A.lab ? await env.RR1.prepare("SELECT o.mint, o.t_ms AS decision_ms, o.b5, o.s5, o.liq FROM obs o WHERE o.k = 1 AND o.t_ms > ? ORDER BY o.t_ms LIMIT 30").bind(now - LIMITS.max_signal_age_min * 6e4).all()
    : A.snipe ? await env.RR1.prepare("SELECT mint, seen_ms AS decision_ms FROM seen WHERE seen_ms > ? ORDER BY seen_ms LIMIT 30").bind(now - LIMITS.max_signal_age_min * 6e4).all()
    : await env.RR1.prepare("SELECT mint, decision_ms, rc, pair FROM decisions WHERE decision_ms > ? ORDER BY decision_ms LIMIT 15").bind(st.cursor - 30000).all()).results;
  const seenSet = new Set(st.recent || []);
  const held = new Set((await db.prepare("SELECT mint FROM pos").all()).results.map(r => r.mint));
  let nOpen = held.size;
  for (const d of decs) {
    st.cursor = Math.max(st.cursor, d.decision_ms);
    if (seenSet.has(d.mint)) continue;
    if (now - d.decision_ms > LIMITS.max_signal_age_min * 6e4 || held.has(d.mint)) { seenSet.add(d.mint); st.signals_today++; continue; }
    if (!A.snipe) { seenSet.add(d.mint); st.signals_today++; }
    let cv = null, rv = null, op = null;
    if (A.lab) { const R = A.rule; cv = (d.liq || 0) >= R.liq && (d.b5 || 0) >= R.b5 && (!R.ratio || (d.b5 || 0) >= R.ratio * Math.max(d.s5 || 0, 1)) ? "LAB" : "SKIP"; }
    else if (A.snipe) cv = "SNIPE"; else try {
      const rc = d.rc && d.rc !== "null" ? JSON.parse(d.rc) : null, pd = d.pair ? JSON.parse(d.pair) : null;
      const sn = await env.RR2.prepare("SELECT t_ms, pair FROM snaps WHERE mint=? ORDER BY t_ms DESC").bind(d.mint).first();
      const pa = sn?.pair ? JSON.parse(sn.pair) : null;
      rv = analyze(d.mint, rc, pd ? [pd] : []).v[1]; op = oppSignals(pa, sn?.t_ms, pd, d.decision_ms, rc).opp; cv = combinedVerdict(rv, op);
    } catch (e) { log.push("sig_err"); continue; }
    if (!A.accept(cv, rv, op)) continue;
    log.push("candidate " + d.mint.slice(0, 6));
    if (killed || st.paused_reason) continue;
    if (nOpen >= LIMITS.max_open || st.day_entries >= LIMITS.max_entries_per_day || st.cash < LIMITS.size_usd + COSTS.priority_usd_each_side) continue;
    let live = null; try { live = (await prices([d.mint]))[d.mint]; } catch (e) {}
    const lp = live?.priceUsd ? Number(live.priceUsd) : null; if (!lp) continue;
    if (!A.snipe && (live.txns?.m5?.buys || 0) < 3) { log.push("dead " + d.mint.slice(0, 6)); continue; }
    if (A.snipe) { seenSet.add(d.mint); st.signals_today++; }
    const sym = live.baseToken?.symbol || d.mint.slice(0, 4);
    const b = ex.buy(d.mint, lp, LIMITS.size_usd);
    st.day_entries++; st.cash -= b.cost; st.fees += COSTS.priority_usd_each_side;
    if (!b.ok) {
      st.day_pnl -= b.cost;
      await db.prepare("INSERT INTO trades(mint,sym,entry_ms,exit_ms,entry_px,exit_px,cost_usd,proceeds_usd,pnl_usd,pnl_pct,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)").bind(d.mint, sym, now, now, lp, null, b.cost, 0, -b.cost, -100, "failed_buy").run();
      await setkv(db, "state", st);
      continue;
    }
    await db.prepare("INSERT INTO pos(mint,sym,entry_ms,entry_px,tokens,cost_usd,last_px,last_ms) VALUES(?,?,?,?,?,?,?,?)").bind(d.mint, sym, now, b.fill, b.tokens, b.cost, lp, now).run();
    nOpen++; held.add(d.mint); await setkv(db, "state", st);
    await push(`${A.label} bought $${sym}`, `${cv === "SNIPE" ? "New coin, bought instantly with no checks" : cv === "CANDIDATE" ? "Passed rug check + buying check" : `Rug check: ${rv} (risky entry)`}. $${LIMITS.size_usd} paper trade. ${A.half ? `Sells half at ${LIMITS.tp_mult}x, rest rides to ${LIMITS.runner_mult}x` : `Sells at ${LIMITS.tp_mult}x`}, stop ${LIMITS.sl_mult}x, max ${LIMITS.timeout_min} min. Fake money.`, `${SITE}/#scan=${d.mint}`);
  }
  st.recent = [...seenSet].slice(-200); st.last_tick = now;
  await setkv(db, "state", st);
  if (log.length || new Date(now).getUTCMinutes() % 10 === 0) await db.prepare("INSERT INTO health VALUES(?,?,?)").bind(now, "tick", `decs=${decs.length} open=${nOpen} ${killed ? "KILLED " : ""}${log.join(" | ")}`.slice(0, 300)).run();
  await db.prepare("DELETE FROM health WHERE t_ms < ?").bind(now - 3 * 864e5).run();
}

export default {
  async scheduled(e, env, ctx) { ctx.waitUntil((async () => { for (const A of Object.values(ARMS)) { try { await tick(env, A); } catch (err) { console.log(A.id, String(err)); } } })()); },
  async fetch(req, env) {
    const u = new URL(req.url), A = ARMS[u.searchParams.get("bot")] || ARMS.safe, LIMITS = A.L, COSTS = A.C || BASE_COSTS, db = wrap(env.DB, A), J = o => new Response(JSON.stringify(o), { headers: cors });
    try {
      if (u.pathname === "/status") {
        const st = await kv(db, "state", null);
        if (!st) return J({ note: "warming up" });
        const open = (await db.prepare("SELECT * FROM pos ORDER BY entry_ms DESC").all()).results.map(p => {
          const val = p.last_px ? p.tokens * p.last_px * (1 - COSTS.sell_slip) * (1 - COSTS.fee_each_side) - COSTS.priority_usd_each_side : 0;
          return { ...p, pnl_usd: +(val - p.cost_usd).toFixed(2), pnl_pct: +((val / p.cost_usd - 1) * 100).toFixed(1) };
        });
        const t = await db.prepare("SELECT SUM(reason!='failed_buy') n, SUM(pnl_usd>0) w, SUM(pnl_usd) p FROM trades").first();
        const today = await db.prepare("SELECT COUNT(*) n FROM trades WHERE reason!='failed_buy' AND exit_ms > ?").bind(Date.parse(st.day + "T00:00:00Z")).first();
        const last = await db.prepare("SELECT MAX(t_ms) t FROM health").first();
        const equity = st.cash + open.reduce((a, p) => a + p.cost_usd + p.pnl_usd, 0);
        return J({ bot: A.id, label: A.label, bots: Object.keys(ARMS), mode: "paper", paused: env.BOT_PAUSED === "1" || !!st.paused_reason, pause_reason: env.BOT_PAUSED === "1" ? "kill_switch" : st.paused_reason,
          bankroll_start: LIMITS.bankroll_start, cash: +st.cash.toFixed(2), equity: +equity.toFixed(2), open,
          today: { entries: st.day_entries, exits: today.n, pnl_usd: +st.day_pnl.toFixed(2) },
          totals: { trades: t.n || 0, wins: t.w || 0, pnl_usd: +(t.p || 0).toFixed(2), fees_usd: +st.fees.toFixed(2) },
          limits: LIMITS, costs: COSTS, last_tick_ms: st.last_tick || last?.t || null, cursor_ms: st.cursor, signals_seen_today: st.signals_today });
      }
      if (u.pathname === "/trades") {
        const n = Math.min(200, Number(u.searchParams.get("limit") || 50));
        return J({ trades: (await db.prepare("SELECT * FROM trades ORDER BY exit_ms DESC LIMIT ?").bind(n).all()).results });
      }
      if (u.pathname === "/health") return J({ ticks: (await db.prepare("SELECT * FROM health ORDER BY t_ms DESC LIMIT 20").all()).results });
      return J({ ok: true, mode: "paper", endpoints: ["/status", "/trades?limit=50", "/health"] });
    } catch (e) {
      if (String(e).includes("no such table")) return J({ note: "warming up" });
      return new Response(JSON.stringify({ error: String(e).slice(0, 200) }), { status: 500, headers: cors });
    }
  },
};
