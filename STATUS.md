# Rug Radar STATUS (read first, update after every change)

Last updated: 2026-12-19 19:30 CT

## Hard rules
- Paper trading only. No real-money execution, no signing, no wallet keys or seed phrases. Real money is Micah's separate decision after Dec 31.
- Secrets stay server-side (Cloudflare secrets). Never type or store API keys.
- No third-party Solana bot repos from GitHub (known key-stealing malware, e.g. zldp2002/solana-pumpfun-bot, audiofilter/pumpfun-pumpswap-sniper-copy-trading-bot). Official tools only: Helius, DexScreener, Jupiter quote API.
- Do not touch RR1-CF / RR2 preregistered rules. Grading runs by itself Dec 24 + Dec 31.
- Skip funnel prompts (Signal Desk / aidesk.trade, grokbots.trade, @0xAlbus).
- Spend no money without Micah's OK. Workers Paid ($5/mo) is already on.

## What is live
- Site: https://rug-radar-6vf.pages.dev (Cloudflare Pages, direct upload)
- px1-bot worker (cron every minute): 3 paper arms, Safe / Risky / Snipe. Code: bot/bot.js + bot/core.js -> bot/px1.min.js. Deploy = push changes to bot/ or web/ on main; GitHub Actions (deploy.yml, secret CLOUDFLARE_API_TOKEN) deploys px1-bot + site. No more dashboard pasting.
- ct1-collector worker: tracks 14 wallets, simulates a fake $5 copy per trade. Endpoints: /status /wallets (GET, POST to add) /trades?wallet=
- rr1-collector, rr2-collector, D1 dbs: rr1, rr2, ct1, px1
- Alerts: ntfy topic rugradar-micah-7f3k9q2x

## Wallet watch list (ct1)
Seed: slingoor, Wugi, Sheep, Hermes, Killua, Latuche, Orange, Idontpaytaxes, clukz, Nyhrox
Added 2026-12-19: Marcell, Goyim, decu, Tom (best-fit swing traders per research)
NOT tracked: Cupsey. Address 2fg5QD...rx6f is unverified (only uwuu.ai links it to him). DiLBRo3f... is his drained wallet; never use.

## Open work
0. DONE 12-19: daily loop = .github/workflows/lab.yml (6 AM CT). lab/loop.py grid-searches 4,800 rules, promotes to lab/champion.json only if it beats the Champion on holdout (n>=30, profit, +$0.50/trade). Champion arm in px1 is built from champion.json (bot/build.py). Log: lab/experiments.md. Runs on GitHub, no Claude usage.
1. Copy-trade paper bot (4th arm): copy wallet buys after a delay, sell when wallet sells, every buy through the rug filter.
2. Speed up ct1: it polls half the wallets per minute, so copy delay is 27-166 s. Fix: poll all wallets each tick, repeat inside the tick.
3. PumpSwap new-pool shadow test (graduations go to PumpSwap, program pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA, not Raydium). Paper only, rug filter first.
4. Snipe arm uses the RR1 "seen" feed, so it does not watch PumpSwap pools yet.

## Known issues / caveats
- Snipe test is slower than real snipers (seconds vs our tens of seconds). It tests buy-everything-instantly, not same-block sniping.
- Costs are harsh on purpose (snipe: 15% buy slip, 40% failed buys, $1 tip per side).
- One bad-price coin inflated some strategy totals earlier.
- Live executor is unimplemented and off.

## Findings (Opus review, 2026-12-19)
- Risky arm 0/30 wins was NOT a bug: 17 of 30 coins had no trades after entry (price frozen, exit = entry minus costs). The RR1 decision feed mostly hands us coins that are already dying.
- Risky arm data was archived/reset on 12-20 UTC by another chat (tables archive_b_*_20261219). Say so in STATUS when you reset anything.
- ct1 backlog bug: busy wallets return 100 new signatures (overflow), are processed oldest-first 6 per tick, so they fall behind. Copy bot needs newest-first and skip buys older than ~2 min.
- Copier capture 14% -> ~3% is sourced (arXiv 2601.08641, docs/research/02_wallet_copy.md).

## Results snapshot (2026-12-19)
Safe $205.92 (3 trades, 2 wins) / Risky $48.78 (30 trades, 0 wins) / Snipe just started.

- Another chat (12-20 UTC) changed px1: Risky now needs buying check PASS; non-snipe arms skip coins with <3 buys in 5 min. Merged into repo 117ba28+. ALWAYS commit live changes to the repo before deploying, or the next deploy overwrites them.

- 2026-12-20 loop fixes (flagged by 'Rug Radar sniper experiment recovery' chat): loop.py only uses coins before Dec 17 until 2027-01-01 (blind window), split 60/25/15 design/holdout/fresh, promotion needs holdout n>=50, bootstrap 5th pct > 0, profit at 2x costs, fresh slice > 0 (n>=15), +$0.50 vs champion, max 1 per 7 days. Note: E1 (Lab bot rule) was found on blind-window coins before this fix; treat it as exploratory.
- Copy trading: 'we make robots' chat (W1, pumpdata data) found past human-speed winners went 91 up / 93 down the following days when copied. Copy bot + Helius webhook deprioritized; ct1 keeps tracking as a cheap live check.

## Experiment log
- 2026-12-19 E1 replay grid (lab/replay_lab.py, 9,212 clean coins, 2,304 variants). Buy-everything: -$3.36/trade. Best: buyers>=2x sellers (5 min) + liquidity>=$5k, exit 3x / -30% / 60 min: design +$0.98/trade (n=54), holdout +$5.58/trade (n=24). Holdout too small; next = run it as a live paper arm.

## Go-live cost plan (only after a strategy wins on paper)
- Helius Business $499/mo (mainnet LaserStream gRPC), VPS near validators ~$20-100/mo (estimate), priority fees/Jito tips per trade (0.0001-0.001 SOL normal, 0.01+ SOL competitive). ~$520-600/mo fixed. Separate bot-only wallet, small balance, key as server secret; Micah decides and sets it up.

- 2026-12-24 CASH CHECK (Micah's OK): the original RR2 grader sells at the last shown price without checking the pool. Its $95,505 "win" was a rug pull (pool $20,995 -> $7.06). cash_check.py is a second grader that caps each sale at the pool's cash. Week 1 COMBINED: +$95,530 original, -$49.85 cashable (-$14.75 on coins with $1k+ liquidity at the buy). Runs Dec 31 after the original (.github/workflows/cash_check.yml). Nothing in rr2/ rules or grade.py changed. Rules were fixed before week 2 was viewed. Treat big numbers in evaluation.json / validation.json as unverified until cash_check agrees.
