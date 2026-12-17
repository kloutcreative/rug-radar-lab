# 03 Execution costs: what a retail trader on a phone really pays

Assumed SOL price: about $150 (my assumption, not sourced; rescale if different). A $5 trade is about 0.033 SOL.

## 1. Fee stack per trade
- **Pump.fun curve fee: 1.25% each side** (0.95% protocol + 0.30% creator, LP 0%). [pump.fun/docs/fees](https://pump.fun/docs/fees)
- **PumpSwap (after graduation): 1.25% at the lowest market caps, stepping down to 0.30% above ~98k SOL cap.** About 1.0% around 4.4k-9.8k SOL cap. Same source.
- Flat 0.015 SOL migration fee is paid by the curve at graduation, not by the trader. [BloFin](https://blofin.com/academy/education/pumpfun/pump-fun-fees-explained)
- **App fee, on top of the pump.fun fee:** BullX 1% each side. [BullX docs](https://bullx.gitbook.io/bullx-neo-docs/fees-and-gas) Axiom 1% at the base tier (0.95% net after 0.05% cashback), 0.75% at the top tier. [Medium, unofficial](https://medium.com/@crypto-deploy/axiom-trade-fees-what-you-actually-pay-and-how-to-pay-less-0df290e57f7b) Pump.fun's own app adds 0.45%. [pump.fun/docs/fees](https://pump.fun/docs/fees) I did not verify Photon or GMGN fees (assume about 1%).
- **Priority fee + Jito tip: the real killer at $5.** BullX defaults are 0.01 SOL priority + 0.01 SOL bribe, with a 0.002 SOL minimum when using MEV-only mode. [BullX docs](https://bullx.gitbook.io/bullx-neo-docs/fees-and-gas) 0.01 SOL is about $1.50. On a $100 trade that alone is about 1%. [Medium](https://medium.com/@crypto-deploy/axiom-trade-fees-what-you-actually-pay-and-how-to-pay-less-0df290e57f7b)
- Uncontested accounts typically land with 0.00002-0.00005 SOL priority; base fee is 5,000 lamports. [RPC Fast](https://rpcfast.com/blog/why-do-solana-transactions-get-dropped)
- **Per-side total on a $5 buy:**
  - Percent fees: 1.25% + 1% = 2.25%, about $0.11.
  - App defaults (0.02 SOL): about $3.00, which is 60% of the position.
  - Trimmed settings (0.003 SOL): about $0.45, which is 9%.
  - Round trip with trimmed settings: about 4.5% + 18%, roughly 22% of a $5 position. At defaults it is above 60%.
- Implication: $5 positions are mostly eaten by fixed costs. Our $0.05 network cost is about 10x too low. Consider testing at $25-50.

## 2. Slippage and bonding curve math
- Curve starts at 30 virtual SOL and 1.073B virtual tokens with constant product (x*y=k). [DeepWiki on pump public docs](https://deepwiki.com/pump-fun/pump-public-docs/3.1-pump-bonding-curve-mechanism) Fees come out before reserves update (same source).
- Own-trade impact is roughly trade size / virtual SOL reserve (my calculation from x*y=k):
  - $5 at ~$5k cap (about 30 SOL reserve): about 0.1%.
  - $100 at ~$5k cap: about 2.2%.
  - $5 at ~$100k cap (reserve roughly 5x larger): about 0.02%. $100 at $100k cap: about 0.5%.
- So the curve itself barely moves for $5. Real slippage comes from other buyers landing between your alert and your fill. The research paper calls late entry "mechanically penalized along the curve." [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2) That same paper found copiers of smart-money trades earn about 3% per trade under realistic frictions versus 14% for the originals.
- Slippage tolerance you set is a cap, not the expected cost. High tolerance invites sandwiches (see 3).

## 3. MEV and sandwich exposure
- Bitquery counted 6.85M sandwiches (Oct 2025 to Oct 2026) hitting 2.15M wallets, about $29.7M gross. 96% were on pump.fun curve or PumpSwap. [CryptoSlate](https://cryptoslate.com/solana-sandwich-bots-took-29-7-million-before-costs-bitquery-estimates/)
- Trades allowing 20-50% slippage were sandwiched 14x more than those under 3% (same source, observational).
- Average loss about $13.7 gross per Solana sandwich. [arXiv 2609.28115](https://arxiv.org/pdf/2609.28115) That would wipe out a $5 position, but bots probably skip tiny orders (my inference, no source gives a minimum size).
- MEV-protect (Jito-only routing) helps but is imperfect. On Axiom, 98.5% of sandwiched victims had the anti-front flag set, yet victim share stayed above 37%. [arXiv 2609.28115](https://arxiv.org/pdf/2609.28115)
- Mitigation: turn on MEV protect (Axiom: free [Medium](https://medium.com/@crypto-deploy/axiom-trade-fees-what-you-actually-pay-and-how-to-pay-less-0df290e57f7b); BullX "MEV Only Mode" [docs](https://bullx.gitbook.io/bullx-neo-docs/fees-and-gas)), keep slippage under ~10-15%, pay the 0.002 SOL minimum tip. Do not use 500%+ slippage (the BullX doc examples show 500-1000%).

## 4. Failed transactions and human latency
- Network-wide failure was 20-45% (avg ~39%) in congested 2025 periods; single unsourced figure. [RPC Fast](https://rpcfast.com/blog/why-do-solana-transactions-get-dropped) Many failures are bots' failed arbitrage, so retail failure is probably lower; failure on a contested new token is higher.
- Slippage-exceeded failures cost only the fee (about 5,000 lamports + priority), but cost the entry.
- Bots buy within 1-5 blocks (0.4-2 s) of creation, "well below human reaction time." [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2)
- Human latency: I found no measured study. My estimate: push arrives 1-5 s, unlock and open app 3-8 s, find token and tap 3-10 s, confirm 1-2 s. Total about 10-25 s, realistically 15-40 s on a phone. That is 25-100 slots; on a hot token the price may have moved far more than 3%.

## Recommended paper-trading cost assumptions (per side, $5 position)
| Item | Low | Realistic | Pessimistic |
|---|---|---|---|
| Pump/PumpSwap fee | 1.0% | 1.25% | 1.25% |
| App fee | 0.75% | 1.0% | 1.0% |
| Priority + Jito tip | $0.15 | $0.45 | $3.00 (app defaults) |
| Buy slippage (incl. 15-30 s delay drift) | 3% | 8% | 15% |
| Sell slippage | 3% | 6% | 12% |
| Failed/missed buys | 15% | 25% | 40% |
| Sandwich hit (extra loss) | 0% | 2% of trades | 5% of trades |
| Entry delay | 5 s | 20 s | 45 s |

## Verdict
- **Too optimistic:** the $0.05 network cost (off by roughly 3-60x at $5), the 1.25% fee (omits the 1% app fee), the 3% buy slippage (fine only for a bot, not a human on a phone) and the 15% fail rate (low for hot launches).
- **About right or slightly harsh:** the 5% sell slippage, which is reasonable.
- Add an entry-delay model; replay price at alert time + 20 s rather than at alert time.
- Caveats: several sources are secondary or unofficial; SOL price and latency figures are my estimates.
