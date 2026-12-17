# 02 - Picking copyable Solana wallets (research notes, 2026-12-16)

Plain English. Every claim has a source. "Not found" means I searched and no source gave a number.

## 1. Why top-PnL wallets are often not copyable

- Bitquery studied 3,170 Pump.fun wallet-token positions with $100k+ gains (Oct 2025 - Aug 2026), $752.5M total. Only 26% passed checks for ordinary market trading. [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- 51% of the gains came from wallets selling tokens they received by transfer, not bought. 13% looked like coordinated trading. 10% were unclassifiable. [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- Of 1,579 transfer-based winners, 1,104 traced to creator-associated addresses. [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- 15 of the 25 biggest reported gains met wash-loop criteria (e.g. a wallet spent $4,223 and "sold" ~$4.92M, 99% of its buying from a wallet it had funded). [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- The study did not measure copy-trader returns or same-block timing. [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- Pine Analytics: deployer-funded snipers hit 87% win rate; over 50% of tokens were sniped in the creation block; over 55% of snipes fully exited under 1 minute. A follower cannot buy in that block. [Pine Analytics](https://pineanalytics.substack.com/p/exit-liquidity-machines)
- Bundle bots show up in about a quarter of 6,000 Solana meme projects and link to lower returns and shorter dumps. [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2)
- Multi-wallet KOLs: Bubblemaps tied 5 wallets to one KOL who bought before 61% of his 534 October posts, about 20 seconds ahead of calls, and sold minutes later. Another KOL's public wallet bought first, then 3 side wallets bought in the same second. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)
- Key point for us: a KOL's public wallet can show a loss while hidden side wallets profit (one case: public wallet -$70k, side wallets +$270k). So the wallet you track may be the decoy. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)
- Bubblemaps presents these as estimates, not proven wrongdoing. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)

## 2. Criteria that separate copyable skill from insider/luck

- Funding links: direct SOL transfers deployer -> wallet before launch, hub-and-spoke funding, burner wallets, buys split across 2-4 wallets, 5-7 hop funding chains. [Pine Analytics](https://pineanalytics.substack.com/p/exit-liquidity-machines)
- Source of tokens: were they bought on market, or received by transfer? [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- Entry timing: snipers buy within 1-5 blocks (~0.4-2 s) of creation. Solana block time is ~400 ms. [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2)
- Hold time: sniper-style wallets exit in under 15 s (11%), under 1 min (55%), under 5 min (85%). Very short holds mean you cannot follow. [Pine Analytics](https://pineanalytics.substack.com/p/exit-liquidity-machines)
- PnL concentration: Bitquery's sample only counted $100k+ positions, and a few wash-loop positions dominated the top. Check if one token makes most of a wallet's PnL. (Our inference from the sample; no source gives a threshold.) [CryptoSlate](https://cryptoslate.com/pump-funs-biggest-winners-may-be-impossible-to-copy-as-752-million-study-exposes-hidden-trading-gap/)
- Selection filter used in an academic model: not a bundle bot, t-stat > 1.645 on returns, buy size under the 75th percentile. [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2)
- Cluster confirmation: one tutorial acts only when 3+ tracked wallets buy the same token. Practitioner advice, unvalidated. [DEV](https://dev.to/tatelyman/copy-trading-on-solana-how-it-works-and-what-to-watch-out-for-b03)
- Not found: any source giving thresholds for win rate vs. trade count or week-to-week consistency. Those below are our own proposals.

## 3. Delay sensitivity

- Best available: identified smart-money trades average +14% return, but estimated copier return is only ~3% per trade after realistic frictions. That is roughly 80% of edge gone to delay and costs. [arXiv 2601.08641](https://arxiv.org/html/2601.08641v2)
- Practitioner claim: copiers face "5-20% slippage easily" on memecoins. No time figure given. [DEV](https://dev.to/tatelyman/copy-trading-on-solana-how-it-works-and-what-to-watch-out-for-b03)
- Standard RPC lands in 1-3 blocks (0.4-1.2 s); direct landing targets under 0.4 s. So even a fast bot has ~1 s of built-in lag. [Alchemy](https://www.alchemy.com/blog/the-cost-of-latency-in-onchain-trading)
- Not found: any published curve of edge lost at 1 s vs 5 s vs 60 s. I could not source those numbers. Our 60 s simulation should be treated as a pessimistic case; measure it ourselves by comparing the price at KOL fill vs price at +1/+5/+60 s from our own logs.

## 4. Red flags a KOL is dumping on followers

- Buy -> post -> sell: wallets bought shortly before the call and selling started ~3 minutes after promotion went live, sometimes mid-promotion. [Crypto Briefing](https://cryptobriefing.com/bubblemaps-ethan-125k-token-callouts/)
- Buys ~20 s before posts, sells within minutes. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)
- Side wallets buying in the same second as the main wallet. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)
- Side wallets traced to token deployers. [Crypto Economy](https://crypto-economy.com/bubblemaps-flags-crypto-influencer-pre-call-wallet-tactics/)
- Token-level: top 10 holders over 30% of supply, bundled buys, fresh-wallet concentration. [arXiv 2507.01963](https://arxiv.org/html/2507.01963v2)
- Pump-and-dump scale: median pump +144%, median dump -56%; realized P&D losses of $3.27M across 5,783 addresses (a lower bound). Late buyers lose. [arXiv 2507.01963](https://arxiv.org/html/2507.01963v2)

## Wallet scorecard (computable from on-chain trades)

Thresholds are starting points to tune on our data, not proven cutoffs.

1. **Transfer-sourced sells**: share of sold tokens that were bought on market, not received by transfer. Require >= 90%. Confidence: HIGH (Bitquery: 51% of big gains were transfer-based).
2. **Deployer/funding link**: no SOL path from any token deployer to the wallet (or its funders) within 3 hops, none ever. Any link = reject. Confidence: HIGH (Bitquery, Pine).
3. **Same-block / sniper share**: fraction of buys within 5 blocks (~2 s) of token creation. Require < 10%. Confidence: MEDIUM (source defines 1-5 block sniping; the 10% cutoff is ours).
4. **Median hold time**: require > 5 min (and < 15 s holds under 5% of trades). Confidence: MEDIUM (Pine's exit-speed distribution; cutoff is ours).
5. **Copy-delay PnL**: replay each trade with +60 s delay, 1% fee each side, slippage. Require positive total PnL and median trade return > 0 after costs. Confidence: HIGH as a method (arXiv: 14% -> ~3%); threshold is ours.
6. **PnL concentration**: top single token <= 30% of total PnL, and PnL still positive with top 3 trades removed. Confidence: LOW-MEDIUM (our inference).
7. **Sample and consistency**: >= 50 closed trades, >= 4 weeks active, positive net PnL in >= 3 of 4 weeks, win rate between 35% and 75% (win rates above ~85% resemble sniper/insider patterns; Pine saw 87%). Confidence: LOW-MEDIUM.
8. **Call-then-sell pattern**: share of buys where the wallet sells within 5 min of a sizable follower-visible event (post/leaderboard spike), and cluster check for other wallets buying in the same second. Require same-second sibling buys = 0 and quick-dump share < 20%. Confidence: MEDIUM (Bubblemaps cases; thresholds ours).

Caveats: Bitquery and Bubblemaps figures are as reported by news outlets and Bubblemaps calls its own findings estimates. Several pages were read through a summarizing fetch tool, so exact wording was not verified against originals.
