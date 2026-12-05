# Sentinel — Long-Tail Solana Token Research Agent

**CoinGecko "Long Tail" Hackathon · Track: AI Agents** · Built 1–15 December 2026
· Submitted via [Superteam Earn](https://superteam.fun/earn/listing/long-tail-ai-agents-with-coingecko-data/)

Sentinel is an autonomous research agent for the long tail of Solana tokens.
Give it a ticker, a CoinGecko id, or a Solana mint address and it produces a
grounded research memo: live price / volume / trend data from CoinGecko,
onchain verification from Solana RPC (mint authority, freeze authority,
supply, holder concentration), and a transparent 0–100 score from five
rule-based signals — every number traceable to the endpoint that produced
it. It also watches a watchlist on its own, flags anomalies, and writes a
daily brief.

> Research signals only — not financial advice. Scores come from transparent
> rules over live data; do your own research before any trade.

## What it does

| Command | What happens |
|---|---|
| `research <token>` | Full due-diligence memo (Markdown + optional single-file HTML report with a 30-day price chart) |
| `watch [--once]` | Polls a watchlist, logs anomalies (price moves, volume spikes, drawdowns) to `alerts.jsonl` |
| `scout` | Screens the newest Solana pools against safety rules (needs API key) |
| `wallet <address>` | Read-only exposure check: SPL holdings priced via CoinGecko |
| `brief` | Daily brief for the whole watchlist |

## Example output (real, live data — 4 Dec 2026)

**BONK — 51/100 WATCH.** Price $0.00000197 (−4.7% / 24h, −7.1% / 7d), market
cap $173M (rank #160). Mint authority revoked, freeze authority still set,
onchain supply matches CoinGecko (±1%).

**PONKE — 30/100 CAUTION.** Price $0.0112 (−10.6% / 24h, −16.8% / 7d), market
cap $6.2M (rank #1350). The memo's key finding: **mint authority still LIVE**
(supply can be inflated) **and** freeze authority set — two flags a holder
should know before touching it.

Full memos: [`examples/bonk.md`](examples/bonk.md) ·
[`examples/ponke.md`](examples/ponke.md) (HTML reports alongside them).

Visual reports (30-day price chart as inline SVG, scorecard, full memo):
[`examples/bonk.html`](examples/bonk.html) ·
[`examples/ponke.html`](examples/ponke.html).

Screenshots are generated from live data by
[`scripts/make_screenshots.py`](scripts/make_screenshots.py); the raw memo
JSON behind them is in `examples/*.json`.

## Quickstart (no key needed)

```bash
git clone <repo-url> && cd sentinel
pip install -r requirements.txt
python main.py research BONK --out examples --html
python main.py research DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
cp watchlist.example.json watchlist.json
python main.py watch --watchlist watchlist.json --once
python main.py brief --watchlist watchlist.json
```

Python 3.10+; the only runtime dependency is `requests`.

## How CoinGecko API is used

The agent runs **fully without an API key** on the public market endpoints,
and unlocks pool-level onchain data when `COINGECKO_API_KEY` is set (e.g. the
complimentary Analyst key from the hackathon access form).

| Endpoint | Used for | Key needed? |
|---|---|---|
| `GET /ping` | connectivity check | no |
| `GET /search` | resolve ticker/name → coin | no |
| `GET /coins/solana/contract/{mint}` | resolve mint address → coin | no |
| `GET /coins/markets` | price, market cap, FDV, volume, 1h/24h/7d/30d changes | no |
| `GET /coins/{id}` | ATH/ATL, supply, categories, links | no |
| `GET /coins/{id}/market_chart` | 30d prices/volumes → trend, volatility, drawdown | no |
| `GET /coins/{id}/tickers` | most active markets | no |
| `GET /search/trending` | (available to the CLI via the client) | no |
| `GET /onchain/networks/solana/tokens/{mint}` | token price/FDV/reserves/holders | **yes** |
| `GET /onchain/networks/solana/tokens/{mint}/pools` | top DEX pools for a token | **yes** |
| `GET /onchain/networks/solana/new_pools` | new-pool scout (megafilter) | **yes** |
| `GET /onchain/networks/solana/pools/{pool}/ohlcv/{tf}` | pool candles | **yes** |

Without a key the `/onchain` calls are skipped gracefully and the memo says
so — the agent never fabricates pool data. With a key, the research memo
gains a "Top DEX pools" section and `scout` screens new pools.

Rate limits are respected: a minimum interval between calls plus
exponential backoff on HTTP 429.

## How Solana is used

Everything is **read-only** — no wallet connection, no signing, no
transactions. Via Solana JSON-RPC (`getAccountInfo`, `getTokenSupply`,
`getTokenLargestAccounts`, `getTokenAccountsByOwner`):

- **Mint verification:** the mint account is fetched and its 82-byte layout
  decoded — mint authority live/revoked, freeze authority set/none,
  decimals, total supply. The onchain supply is cross-checked against
  CoinGecko's figure.
- **Holder concentration:** share of supply held by the top 10 holders
  (best-effort: the public RPC rate-limits this method, so a miss is
  reported as "unavailable", never invented).
- **Wallet command:** lists a wallet's SPL token accounts and prices each
  holding through CoinGecko.

## The score — transparent rules, no black box

Five signals, 0–100 points (higher = more interesting / lower risk):

| Signal | Max | Rules over… |
|---|---|---|
| Trend (7d / 30d) | 25 | 7d/30d change, price vs 7-day moving average |
| Momentum & volume | 20 | 24h change, volume/market-cap, volume vs 7d average |
| Volatility & drawdown | 20 | daily volatility, distance below 7d high |
| Valuation | 15 | distance from ATH, market-cap/FDV, circulating % |
| Onchain safety | 20 | mint authority, freeze authority, holder spread, supply agreement |

Verdicts: ≥70 **STRONG WATCH** · 45–69 **WATCH** · 25–44 **CAUTION** ·
<25 **AVOID**. The exact rules live in [`sentinel/signals.py`](sentinel/signals.py);
every signal in the memo prints its numbers and its source endpoint.

## Project layout

```
main.py                  entry point
sentinel/
  coingecko.py           CoinGecko client (no-key + keyed /onchain tiers)
  solana_rpc.py          read-only Solana JSON-RPC client + mint parser
  signals.py             transparent scoring rules + anomaly detection
  research.py            token resolution + research orchestration
  report.py              Markdown memo + single-file HTML report renderers
  watch.py               watchlist polling + JSONL alert log
  scout.py               new-pool screening rules
  wallet.py              read-only wallet exposure
  cli.py                 argparse CLI
tests/                   unittest suite (offline) + live smoke test
scripts/make_screenshots.py   regenerate README screenshots from live data
examples/                real memos (BONK, PONKE) + raw memo JSON
demo/DEMO_SCRIPT.md      ≤3-minute demo video script
```

## Tests

```bash
python -m unittest discover -s tests -v        # offline suite (15 tests)
SENTINEL_LIVE=1 python -m unittest tests.test_live -v   # live smoke test (5 tests)
```

The live suite runs a full end-to-end research pass on BONK against the
real CoinGecko API and Solana RPC.

## Configuration

Copy `.env.example` to `.env` (optional — everything works without it):

```
COINGECKO_API_KEY=   # optional: unlocks /onchain endpoints (pools, scout)
SOLANA_RPC_URL=      # optional: comma-separated RPC endpoints
```

No keys are committed. The repo contains no secrets.

## Demo video

Script (≤3 min): [`demo/DEMO_SCRIPT.md`](demo/DEMO_SCRIPT.md).

## Attribution

Market data powered by [CoinGecko](https://www.coingecko.com/en/api).
Built for the CoinGecko "Long Tail" Hackathon on Solana (1–15 Dec 2026),
track: AI Agents. License: MIT.
