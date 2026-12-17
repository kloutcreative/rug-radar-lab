# 01 - Edge evidence: does a rule-based entry 1-10 min after pump.fun launch have positive EV?

Short answer: no published evidence of a net-of-cost edge. Plenty of evidence on base rates and on what predicts graduation. Treat everything below as hypotheses to test on our own paper data.

## 1. Base rates
- Graduation (bonding curve complete, ~85 real SOL) is rare: 0.63% of 655,770 tokens, Sep 2025. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Q4 2024: fewer than 2% graduated. [arXiv 2512.11850](https://arxiv.org/pdf/2512.11850v1)
- Graduates reach the threshold in a median of ~4.4 min (457 curve steps). So a 2-min score is mid-race. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Regime shifts: BOOST (default launch mode, July 2026) lifted daily graduation from ~0.8% (June) to 6.7% peak. [The Block](https://www.theblock.co/post/409815/pump-fun-token-graduation-rate-jumps-boost-changes-launch-incentives) Base rates are not stable; log launch-mechanism changes.
- Collapse: 98.6% of 7M+ tokens (Jan 2024-Mar 2025) fell below $1k liquidity. This counts "worthless", not strict rugs. [Solidus Labs](https://www.soliduslabs.com/reports/solana-rug-pulls-pump-dumps-crypto-compliance)
- 68.67% of 18.67M tokens had their last trade on launch day. [CoinGecko via KuCoin](https://www.kucoin.com/news/flash/coingecko-analysis-68-67-of-pump-fun-tokens-stop-trading-on-launch-day)
- 92.22% of tokens with 30+ swaps had a detected dump event; only 2.55% graduated. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Among tokens that did migrate (Dec 2024-Mar 2025), 84% were "high-risk" (price fell below 30% of migration price within 20 min). Even graduation is not safe. [MemeTrans, arXiv 2602.13480](https://arxiv.org/html/2602.13480)
- I found no clean published distribution of max multiples in the first hour. Gap; we should compute it ourselves.

## 2. Features that predict (and effect sizes)
- Liquidity velocity (fewer trades to reach a given curve SOL) is called the single most informative graduation predictor. No AUC visible in what I could read. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Bot-heavy flow lowers graduation odds at later stages. Early participation by ex-ante top traders raises it, but still sits below the buy-and-hold breakeven curve. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Top-10 creators beat breakeven at advanced stages, on a small sample. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Rug-risk model (122 features): AUPRC 0.58 vs 0.26 random. Top-100 picks lost 26.6% on average vs 60.7% unfiltered. Market-activity features mattered most, bundle-adjusted concentration second. [MemeTrans](https://arxiv.org/html/2602.13480)
- High-risk tokens: first 10 buyers hold ~17 points more supply; top-10 holder share rises ~24 vs ~6 points (median); bundled wallets hold 36.5% at migration; fewer holders, larger average buys. [MemeTrans](https://arxiv.org/html/2602.13480)
- Warning: a pre-registered logistic graduation model scored AUROC 0.86 in development and 0.46 in a later holdout (749,816 mints, May-Jun 2026). Features did not generalize across time. [arXiv 2607.02823](https://arxiv.org/abs/2607.02823)
- Social signals: comment bots raise trader count ~116% and wash bots ~98%. This is manufactured attention, not a clean signal. [Ding, Luo, Xu (SBFC 2025)](https://sbfc.sydney.edu.au/2025/papers/SBFC2025_4G3_P154.pdf)

## 3. Documented profitable approaches
- None found that is rigorous and net of costs.
- The Sep 2025 graduation paper only does a qualitative buy-and-hold breakeven check (graduation probability must exceed vSol^2/115^2). The baseline fails it, and it ignores fees. [arXiv 2602.14860](https://arxiv.org/html/2602.14860v1)
- Winners are disproportionately creators (19.2%) and snipers (16%) vs normal traders (~4%). Snipers profit, but by being first, which we cannot do at 2 min. [SBFC 2025](https://sbfc.sydney.edu.au/2025/papers/SBFC2025_4G3_P154.pdf)
- Aggregate trader stats: share of profitable wallets was 30-50% through 2025, then 73% in Apr 2026. Realized PnL only, bots and wash not filtered. [CoinGecko Research](https://www.coingecko.com/research/publications/pump-fun-traders-are-making-a-comeback)
- Post-dump re-entry and momentum-after-sniper-exit: no published tests found. Open question.
- Vendor and DEV.to "my bot makes $X/day" posts exist; I skipped them as unverifiable.

## 4. Pitfalls
- Wash trading: at least 17% of ~4M sampled trades (lower bound); 50% in the 27 busiest tokens. Such tactics raise graduation chances up to 10x, so "organic" volume can be bought. [Carnegie Mellon / ETH study via Crypto Briefing](https://cryptobriefing.com/pump-fun-wash-trading-study-17-percent)
- Of tokens that gained >100% in 3 months, 82.9% showed suspicious activity. 18.8% of sampled tokens used bundle buys. [arXiv 2507.01963](https://arxiv.org/html/2507.01963v2)
- Survivorship in "smart money": only 26% of $752.5M in large reported gains passed ordinary-trading checks. 51% came from token transfers, and 1,104 of 1,579 transfer-sourced positions were creator-linked. [Bitquery via KuCoin](https://www.kucoin.com/news/flash/bitquery-study-reveals-74-of-pump-fun-gains-cannot-be-replicated-by-copy-traders)
- Label error: collector "timeout" labels do not prove a token failed to graduate. [arXiv 2607.02823](https://arxiv.org/abs/2607.02823)
- MemeTrans labels depend on one 20-min window and exclude unmigrated tokens (selection bias). [MemeTrans](https://arxiv.org/html/2602.13480)
- Sniper and sale-duration filters: dropping sub-1-min sales or under-100-holder launches removed 47.8% of tokens, 95% of them high-risk. A cheap pre-filter. [MemeTrans](https://arxiv.org/html/2602.13480)
- No source I read nets out Jito tips, priority fees, 1% pump.fun fee or slippage. Our paper fills must model them.

## What this means for our signals
Preregister before looking at outcomes. Split train and test by time (2607.02823 shows random splits lie). Report net PnL after fee + slippage.

1. **Rug filter as veto, not alpha.** Rule: skip if top-10 holders (ex-curve) > 35%, or bundled-cluster share > 20%, or dev bought > 10% at creation. Compare avg net return of passed vs vetoed coins. Confidence: med (consistent with MemeTrans).
2. **Velocity beats ratio.** Rule: at t=2 min, enter only if curve SOL >= 35 reached in <= 80 trades. Compare against buy/sell ratio 0.65-0.92 alone and against both combined. Confidence: low-med (top predictor in one paper; thresholds ours).
3. **Organic-flow check.** Rule: reject if >30% of buys come from wallets funded by one source, or if unique buyers / buys < 0.5 (wash proxy). Test whether it raises graduation rate among otherwise-passing coins. Confidence: low.
4. **Graduation-probability vs breakeven.** Rule: enter only when estimated P(graduate) > (curveSOL/115)^2 + 0.05 margin, using our own calibrated model. Confidence: low (paper says baseline fails; conditioning is untested).
5. **Time-exit rule.** Rule: exit at +10 min or on 3 consecutive net-sell 20 s windows, whichever first; compare to hold-to-graduation. Tests if edge survives sale fees. Confidence: low.
6. **Regime stability.** Rule: freeze thresholds; retest weekly on the next 7 days. Declare dead if AUROC < 0.55 or net EV <= 0 on two consecutive holdouts. Confidence: high that this guard is needed.

Honest prior: expect slightly negative net EV; treat any positive result as suspect until it survives two forward windows.
