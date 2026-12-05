# Sentinel research memo — PONKE (PONKE)

**Score: 30/100 — CAUTION**

- Price: $0.0111 (-10.0% / 24h, -16.8% / 7d)
- Market cap: $6.18M (rank #1349) · FDV $6.18M
- 24h volume: $4.25M · 24h range $0.0107 – $0.0133
- Circulating supply: 555.53M / 555.53M total
- Solana mint: `5z3EqYQo9HiCEs3R84RCDMu2n7anpDMxRhdK8PSWmrRC`

## Signals

| Signal | Points | Direction | What the data says |
|---|---|---|---|
| Trend (7d / 30d) | 1.0/25 | bearish | 7d -16.8%, 30d -41.0%; price below 7d average ($0.0129 USD) |
| Momentum & volume | 7.5/20 | neutral | 24h -10.0% (1h -0.1%); 24h volume $4,245,469 = 68.7% of market cap; 24h volume 1.7x its 7d average |
| Volatility & drawdown | 9.0/20 | neutral | daily volatility ~3.1%; -17.1% below its 7d high |
| Valuation | 12.5/15 | bullish | -98.7% below all-time high; market cap is 100% of FDV; 100% of supply circulating |
| Onchain safety | 0.0/20 | bearish | mint authority still LIVE — supply can be inflated; freeze authority is set — holders' tokens can be frozen; holder concentration unavailable (RPC rate-limited); onchain supply matches CoinGecko (±1%) |

## Onchain verification (Solana RPC)

- Mint account exists; decimals 9; supply 555.53M
- Mint authority: STILL LIVE
- Freeze authority: SET
- Holder concentration: unavailable (RPC rate-limited at check time)

> Pool-level data needs a CoinGecko API key (set `COINGECKO_API_KEY`); the memo used market endpoints only.

## Most active markets

- HTX: PONKE/USDT — last $0.0111, 24h volume $3.86M
- Raydium: 5Z3EQYQO9HICES3R84RCDMU2N7ANPDMXRHDK8PSWMRRC/SO11111111111111111111111111111111111111112 — last $0.0113, 24h volume $99,649.00
- Bitunix: PONKE/USDT — last $0.0112, 24h volume $65,290.00
- MEXC: PONKE/USDT — last $0.0113, 24h volume $51,619.00
- Gate: PONKE/USDT — last $0.0113, 24h volume $48,821.00

## Sources

- `GET /coins/markets`
- `GET /coins/{id}`
- `GET /coins/{id}/market_chart`
- `GET /coins/{id}/tickers`
- `GET /coins/solana/contract/{mint}`
- `Solana JSON-RPC: getAccountInfo, getTokenSupply, getTokenLargestAccounts`
- CoinGecko coin page: https://www.coingecko.com/en/coins/ponke

_Market data powered by CoinGecko. Generated 2026-12-04T18:15:07.247271+00:00 UTC in 25.6s (7 CoinGecko calls)._

_Research signals only — not financial advice. Scores come from transparent rules over live CoinGecko and Solana data; do your own research before any trade._
