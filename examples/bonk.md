# Sentinel research memo — Bonk (BONK)

**Score: 51/100 — WATCH**

- Price: $0.00000196 (-2.6% / 24h, -9.0% / 7d)
- Market cap: $172.64M (rank #160) · FDV $172.64M
- 24h volume: $25.10M · 24h range $0.00000194 – $0.0000021
- Circulating supply: 87.99T / 87.99T total
- Solana mint: `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263`

## Signals

| Signal | Points | Direction | What the data says |
|---|---|---|---|
| Trend (7d / 30d) | 3.0/25 | bearish | 7d -9.0%, 30d -37.0%; price below 7d average ($0.0000020994 USD) |
| Momentum & volume | 13.3/20 | bullish | 24h -2.6% (1h -1.3%); 24h volume $25,099,313 = 14.5% of market cap; 24h volume 1.2x its 7d average |
| Volatility & drawdown | 9.4/20 | neutral | daily volatility ~4.4%; -12.2% below its 7d high |
| Valuation | 12.5/15 | bullish | -96.6% below all-time high; market cap is 100% of FDV; 100% of supply circulating |
| Onchain safety | 13.0/20 | neutral | mint authority revoked — supply is fixed; freeze authority is set — holders' tokens can be frozen; holder concentration unavailable (RPC rate-limited); onchain supply matches CoinGecko (±1%) |

## Onchain verification (Solana RPC)

- Mint account exists; decimals 5; supply 87.99T
- Mint authority: revoked
- Freeze authority: SET
- Holder concentration: unavailable (RPC rate-limited at check time)

> Pool-level data needs a CoinGecko API key (set `COINGECKO_API_KEY`); the memo used market endpoints only.

## Most active markets

- BloFin: BONK/USDT — last $0.00000195, 24h volume $2.79M
- Binance: BONK/USDT — last $0.00000197, 24h volume $1.71M
- HTX: BONK/USDT — last $0.00000198, 24h volume $1.42M
- OKX: BONK/USDT — last $0.00000196, 24h volume $1.22M
- Bybit: BONK/USDT — last $0.00000196, 24h volume $1.15M

## Sources

- `GET /coins/markets`
- `GET /coins/{id}`
- `GET /coins/{id}/market_chart`
- `GET /coins/{id}/tickers`
- `GET /coins/solana/contract/{mint}`
- `Solana JSON-RPC: getAccountInfo, getTokenSupply, getTokenLargestAccounts`
- CoinGecko coin page: https://www.coingecko.com/en/coins/bonk

_Market data powered by CoinGecko. Generated 2026-12-04T18:14:41.304537+00:00 UTC in 19.3s (6 CoinGecko calls)._

_Research signals only — not financial advice. Scores come from transparent rules over live CoinGecko and Solana data; do your own research before any trade._
