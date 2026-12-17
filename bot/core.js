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
