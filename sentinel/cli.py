"""Sentinel CLI — Long-Tail Solana Token Research Agent.

Usage:
  python main.py research BONK [--out out/] [--html]
  python main.py research DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263
  python main.py watch --watchlist watchlist.json --once
  python main.py watch --watchlist watchlist.json --interval 900
  python main.py scout [--limit 20]
  python main.py wallet <solana-address>
  python main.py brief --watchlist watchlist.json [--out out/]

Environment:
  COINGECKO_API_KEY   optional; unlocks CoinGecko /onchain endpoints
                      (pools, new-pool scout). Without it the agent runs
                      fully on the public market endpoints.
  SOLANA_RPC_URL      optional; comma-separated RPC endpoints
                      (default: mainnet-beta + publicnode).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from sentinel.coingecko import CoinGeckoClient
from sentinel.report import render_brief_markdown, render_html, render_markdown
from sentinel.research import brief_for_watchlist, research_token
from sentinel.scout import scout_new_pools
from sentinel.solana_rpc import SolanaRpc
from sentinel.wallet import wallet_exposure
from sentinel.watch import load_watchlist, run_watch


def build_clients() -> tuple[CoinGeckoClient, SolanaRpc]:
    rpc_urls = os.environ.get("SOLANA_RPC_URL")
    endpoints = [u.strip() for u in rpc_urls.split(",")] if rpc_urls else None
    return CoinGeckoClient(), SolanaRpc(endpoints=endpoints)


def cmd_research(args: argparse.Namespace) -> int:
    cg, rpc = build_clients()
    try:
        memo = research_token(cg, rpc, args.query, history_days=args.days)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    md = render_markdown(memo)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        slug = memo["token"]["id"]
        (out / f"{slug}.md").write_text(md)
        if args.html:
            (out / f"{slug}.html").write_text(render_html(memo))
        print(f"memo written to {out / (slug + '.md')}"
              + (f" and {out / (slug + '.html')}" if args.html else ""))
    print(md)
    if not cg.has_key and cg.onchain_calls_skipped:
        print("\nNote: CoinGecko /onchain endpoints were skipped — no API key. "
              "Set COINGECKO_API_KEY to unlock pool-level data.", file=sys.stderr)
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    cg, rpc = build_clients()
    return run_watch(
        cg,
        rpc,
        Path(args.watchlist),
        Path(args.state),
        Path(args.alert_log),
        interval_s=args.interval,
        once=args.once,
    )


def cmd_scout(args: argparse.Namespace) -> int:
    cg, rpc = build_clients()
    result = scout_new_pools(cg, rpc, limit=args.limit)
    if not result["available"]:
        print(result["reason"])
        return 0
    print(f"Screened newest Solana pools — {len(result['passed'])} passed, "
          f"{len(result['dropped'])} dropped.")
    for v in result["passed"]:
        print(f"  PASS  {v['name']} ({v['mint'][:8]}...) "
              f"liq ${float(v['liquidity_usd'] or 0):,.0f} — {'; '.join(v['reasons'])}")
    for v in result["dropped"]:
        print(f"  DROP  {v['name']} ({v['mint'][:8]}...) — {'; '.join(v['reasons'])}")
    return 0


def cmd_wallet(args: argparse.Namespace) -> int:
    cg, rpc = build_clients()
    report = wallet_exposure(cg, rpc, args.address)
    print(f"Wallet {report['wallet']}")
    print(f"Total priced value: ${report['total_usd']:,.2f} "
          f"({report['priced']} priced, {report['unpriced']} unpriced holdings)")
    print(f"{'Token':<10} {'Amount':>18} {'Price':>14} {'Value USD':>14}")
    for row in report["holdings"]:
        price = f"${row['price_usd']:,.6g}" if row["price_usd"] else "n/a"
        value = f"${row['value_usd']:,.2f}" if row["value_usd"] else "n/a"
        print(f"{row['symbol']:<10} {row['amount']:>18,.4f} {price:>14} {value:>14}")
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    cg, rpc = build_clients()
    entries = load_watchlist(Path(args.watchlist))
    brief = brief_for_watchlist(cg, rpc, entries)
    text = render_brief_markdown(brief)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        (out / f"brief-{stamp}.md").write_text(text)
        print(f"brief written to {out / ('brief-' + stamp + '.md')}")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sentinel",
        description="Long-tail Solana token research agent (CoinGecko + Solana RPC).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("research", help="research one token (ticker, id, or mint)")
    p.add_argument("query")
    p.add_argument("--days", type=int, default=30, help="history window (default 30)")
    p.add_argument("--out", help="directory to write the memo into")
    p.add_argument("--html", action="store_true", help="also render an HTML report")
    p.set_defaults(func=cmd_research)

    p = sub.add_parser("watch", help="monitor a watchlist for anomalies")
    p.add_argument("--watchlist", default="watchlist.json")
    p.add_argument("--state", default="watch_state.json")
    p.add_argument("--alert-log", default="alerts.jsonl")
    p.add_argument("--interval", type=int, default=900, help="poll interval seconds")
    p.add_argument("--once", action="store_true", help="single pass, then exit")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("scout", help="screen newest Solana pools (needs API key)")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_scout)

    p = sub.add_parser("wallet", help="read-only exposure check for a Solana wallet")
    p.add_argument("address")
    p.set_defaults(func=cmd_wallet)

    p = sub.add_parser("brief", help="daily brief for the watchlist")
    p.add_argument("--watchlist", default="watchlist.json")
    p.add_argument("--out", help="directory to write the brief into")
    p.set_defaults(func=cmd_brief)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
