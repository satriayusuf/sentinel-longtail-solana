"""Research orchestration: resolve a token, gather every data source,
score it, and return one memo dict that the report renderers consume.

Resolution order for the ``query`` argument:
  1. a Solana mint address (base58, 32-44 chars) -> CoinGecko
     ``/coins/solana/contract/{mint}``;
  2. a CoinGecko coin id or ticker -> ``/search`` (exact symbol/id match
     preferred, otherwise first result);
  3. anything else -> ``/search`` best result.

Nothing here invents data: if a source fails or is unavailable (e.g. the
/onchain endpoints without an API key), the memo records the gap.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Optional

from .coingecko import CoinGeckoClient, OnchainUnavailable
from .signals import Scorecard, detect_anomalies, score_token
from .solana_rpc import SolanaRpc, SolanaRpcError

BASE58_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

COINGECKO_COIN_URL = "https://www.coingecko.com/en/coins/{coin_id}"
COINGECKO_API_DOCS = "https://docs.coingecko.com/reference/introduction"


def is_mint_address(query: str) -> bool:
    return bool(BASE58_RE.match(query.strip()))


def resolve_token(cg: CoinGeckoClient, query: str) -> dict:
    """Resolve a query to a CoinGecko coin. Raises ValueError if unknown."""
    q = query.strip()
    if is_mint_address(q):
        coin = cg.coin_by_solana_mint(q)
        if coin:
            return {
                "id": coin["id"],
                "name": coin.get("name"),
                "symbol": (coin.get("symbol") or "").upper(),
                "mint": q,
                "resolved_via": "coins/solana/contract/{mint}",
            }
        raise ValueError(
            f"mint {q} is not listed on CoinGecko (coins/solana/contract returned nothing)"
        )
    results = cg.search(q).get("coins", [])
    if not results:
        raise ValueError(f"no CoinGecko coin matches '{q}'")
    ql = q.lower()
    best = None
    for cand in results:
        if cand.get("id", "").lower() == ql or cand.get("symbol", "").lower() == ql:
            best = cand
            break
    best = best or results[0]
    coin_id = best["id"]
    detail = cg.coin_detail(coin_id) or {}
    platforms = detail.get("platforms", {}) or {}
    return {
        "id": coin_id,
        "name": best.get("name"),
        "symbol": (best.get("symbol") or "").upper(),
        "mint": platforms.get("solana"),
        "resolved_via": "search",
    }


def research_token(
    cg: CoinGeckoClient,
    rpc: SolanaRpc,
    query: str,
    history_days: int = 30,
) -> dict:
    """Run a full research pass on one token. Returns the memo dict."""
    started = datetime.now(timezone.utc)
    token = resolve_token(cg, query)
    coin_id = token["id"]

    market = cg.coin_markets(coin_id)
    detail = cg.coin_detail(coin_id) or {}
    history = cg.market_chart(coin_id, days=history_days)
    tickers_payload = cg.tickers(coin_id)
    tickers = (tickers_payload or {}).get("tickers", [])[:5]

    # Onchain pool data — only when an API key unlocks /onchain.
    pools: list[dict] = []
    onchain_token: Optional[dict] = None
    if token.get("mint"):
        onchain_token = cg.onchain_token(token["mint"])
        pools = cg.onchain_token_pools(token["mint"], limit=5)

    # Solana onchain verification (read-only RPC).
    onchain: dict = {"exists": None}
    concentration: dict = {"available": False}
    if token.get("mint"):
        try:
            onchain = rpc.get_mint_info(token["mint"])
        except SolanaRpcError as exc:
            onchain = {"exists": None, "error": str(exc)}
        if onchain.get("exists"):
            try:
                concentration = rpc.top_holder_concentration(token["mint"])
            except SolanaRpcError:
                concentration = {"available": False}
    onchain["concentration"] = concentration

    market_for_scoring = market or detail.get("market_data", {})
    # Normalise /coins/{id} market_data into the flat shape score_token wants.
    if market is None and detail.get("market_data"):
        md = detail["market_data"]
        market_for_scoring = {
            "current_price": (md.get("current_price") or {}).get("usd"),
            "market_cap": (md.get("market_cap") or {}).get("usd"),
            "fully_diluted_valuation": (md.get("fully_diluted_valuation") or {}).get("usd"),
            "total_volume": (md.get("total_volume") or {}).get("usd"),
            "price_change_percentage_24h": md.get("price_change_percentage_24h"),
            "price_change_percentage_1h_in_currency": (md.get("price_change_percentage_1h_in_currency") or {}).get("usd"),
            "price_change_percentage_7d_in_currency": (md.get("price_change_percentage_7d_in_currency") or {}).get("usd"),
            "price_change_percentage_30d_in_currency": (md.get("price_change_percentage_30d_in_currency") or {}).get("usd"),
            "ath_change_percentage": (md.get("ath_change_percentage") or {}).get("usd"),
            "circulating_supply": md.get("circulating_supply"),
            "total_supply": md.get("total_supply"),
        }

    scorecard: Scorecard = score_token(market_for_scoring, history, onchain)
    anomalies = detect_anomalies(market_for_scoring, history)

    finished = datetime.now(timezone.utc)
    return {
        "token": token,
        "market": market,
        "detail": {
            "categories": detail.get("categories", []),
            "links": {k: v for k, v in (detail.get("links") or {}).items() if v},
            "market_cap_rank": detail.get("market_cap_rank"),
            "description": (detail.get("description") or {}).get("en", "")[:600],
        },
        "history": history,
        "tickers": tickers,
        "pools": pools,
        "onchain_token": onchain_token,
        "onchain": onchain,
        "scorecard": {
            "score": scorecard.score,
            "verdict": scorecard.verdict,
            "signals": [
                {
                    "name": s.name,
                    "direction": s.direction,
                    "severity": s.severity,
                    "points": round(s.points, 1),
                    "max_points": s.max_points,
                    "detail": s.detail,
                    "source": s.source,
                }
                for s in scorecard.signals
            ],
        },
        "anomalies": anomalies,
        "meta": {
            "generated_at_utc": finished.isoformat(),
            "duration_s": round((finished - started).total_seconds(), 1),
            "coingecko_calls": cg.calls_made,
            "onchain_api_key": cg.has_key,
            "onchain_calls_skipped": cg.onchain_calls_skipped,
            "coingecko_coin_url": COINGECKO_COIN_URL.format(coin_id=coin_id),
            "sources": [
                "GET /coins/markets",
                "GET /coins/{id}",
                "GET /coins/{id}/market_chart",
                "GET /coins/{id}/tickers",
                "GET /coins/solana/contract/{mint}" if token.get("mint") else "GET /search",
                "Solana JSON-RPC: getAccountInfo, getTokenSupply, getTokenLargestAccounts",
            ]
            + (["GET /onchain/networks/solana/tokens/{mint}", "GET /onchain/networks/solana/tokens/{mint}/pools"] if cg.has_key else []),
        },
    }


def brief_for_watchlist(
    cg: CoinGeckoClient,
    rpc: SolanaRpc,
    entries: list[dict],
    history_days: int = 7,
) -> dict:
    """One research pass per watchlist entry, for the daily brief."""
    items = []
    for entry in entries:
        query = entry.get("mint") or entry.get("id") or entry.get("query")
        try:
            memo = research_token(cg, rpc, query, history_days=history_days)
            items.append({"entry": entry, "memo": memo, "error": None})
        except Exception as exc:  # one bad token must not kill the brief
            items.append({"entry": entry, "memo": None, "error": str(exc)})
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "items": items,
    }
