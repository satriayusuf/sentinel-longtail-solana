# Demo video script — Sentinel (≤ 3 minutes)

Target: a judge who has never seen the project understands in 3 minutes
what it does, that it works on live data, and why it deserves to win.
Record terminal + the HTML report in a browser. No facecam needed.

## 0:00–0:20 — The problem (terminal, `watchlist.json` on screen)
> "Solana has 51 million onchain tokens. Most of them are long-tail —
> tiny, thinly traded, and nobody has time to check each one. Sentinel is
> a research agent that does the checking: it reads live CoinGecko data,
> verifies the token on Solana itself, and writes you a memo you can
> actually trace back to the data."

## 0:20–1:10 — Research a long-tail token (live run)
Run, on camera:
```bash
python main.py research PONKE --out examples --html
```
While it runs (~35s, no key needed), narrate:
> "No API key, no account — it uses CoinGecko's public market endpoints.
> It resolves PONKE, pulls 30 days of prices, the tickers, then asks
> Solana RPC: does this mint exist, can supply still be inflated, can
> holders be frozen?"
Show the memo output scrolling. Stop on the score line and the Onchain
section:
> "PONKE scores 30 out of 100 — CAUTION. The finding that matters: mint
> authority is still live and freeze authority is set. That is the kind
> of thing you want to know before you buy, not after."

## 1:10–1:45 — Contrast with a healthier token + the HTML report
```bash
python main.py research BONK --out examples --html
```
Show the BONK memo headline (51/100 WATCH, mint authority revoked),
then open `examples/ponke.html` in the browser: score badge, 30-day
price chart, signal table with a source column for every row.
> "Every number cites its endpoint. Nothing here is invented — if a
> source is missing, the memo says so instead of guessing."

## 1:45–2:30 — It acts on its own: watch mode
```bash
python main.py watch --watchlist watchlist.json --once
```
Show the per-token lines and `alerts.jsonl`:
> "Watch mode polls the list by itself and logs anomalies — a 15%
> 24-hour move, a volume spike, a sharp drawdown — with the score
> attached. Leave it running and it keeps watch while you do something
> else. `brief` turns the same list into a daily brief."

## 2:30–3:00 — Close: Solana + CoinGecko, and the key
Show `wallet` on a public address (optional, 10s):
```bash
python main.py wallet 5G59v7wprdMpeqPYLFkWffXb1iXShwRLrJJyiYKRQyPV
```
Close on the README's endpoint table:
> "CoinGecko is the data core — market endpoints today, and with the
> Analyst key the agent unlocks pool-level onchain data and the new-pool
> scout. Solana is the verification layer — the mint, the supply, the
> holders, checked onchain. Sentinel: research you can trace, for the
> tokens nobody else is watching."

## Checklist before recording
- [ ] `pip install -r requirements.txt` in a fresh venv
- [ ] `python -m unittest discover -s tests` passes
- [ ] Terminal font large enough to read at 1080p
- [ ] `examples/ponke.html` open in a browser tab, ready
- [ ] Keep the PONKE run in the video — the CAUTION verdict is the story
