"""CoinGecko API client for Sentinel.

Two tiers, by design:

* **No-key tier** (works out of the box, no account needed): the public
  ``/coins`` market endpoints — ``/simple/price``, ``/coins/markets``,
  ``/search``, ``/coins/{id}``, ``/coins/{id}/market_chart``,
  ``/coins/{id}/tickers``, ``/coins/solana/contract/{mint}`` and
  ``/search/trending``. These are the endpoints a research run uses by
  default, so a judge can run the agent with zero setup.
* **Keyed tier** (``COINGECKO_API_KEY`` set, e.g. the complimentary
  Analyst key from the hackathon access form): the ``/onchain`` endpoints —
  token lookup by address, DEX pools, new-pool megafilter, pool OHLCV and
  token info. When no key is present these calls are skipped gracefully and
  the memo says so; nothing in the no-key path fabricates pool data.

Rate limits are respected with a minimum interval between calls plus
exponential backoff on HTTP 429.
"""

from __future__ import annotations

import os
import time
from typing import Any, Optional

import requests

BASE_URL = "https://api.coingecko.com/api/v3"
SOLANA_NETWORK = "solana"

# Public API without a key is throttled harder than with a key.
NO_KEY_MIN_INTERVAL_S = 2.0
KEY_MIN_INTERVAL_S = 0.25
MAX_RETRIES = 4


class CoinGeckoError(Exception):
    """Raised when the CoinGecko API cannot serve a request."""


class OnchainUnavailable(CoinGeckoError):
    """Raised when an /onchain endpoint needs an API key that is absent."""


class CoinGeckoClient:
    """Thin, rate-limit-aware wrapper around the CoinGecko REST API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = BASE_URL,
        min_interval_s: Optional[float] = None,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY") or None
        self.base_url = base_url.rstrip("/")
        self.has_key = bool(self.api_key)
        self.min_interval_s = (
            min_interval_s
            if min_interval_s is not None
            else (KEY_MIN_INTERVAL_S if self.has_key else NO_KEY_MIN_INTERVAL_S)
        )
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "sentinel-longtail-agent/1.0 (+https://github.com/satriayusuf)",
            }
        )
        if self.api_key:
            # Demo/Analyst keys are sent as x-cg-demo-api-key; Pro keys as
            # x-cg-pro-api-key. The hackathon Analyst key is a demo key.
            self.session.headers["x-cg-demo-api-key"] = self.api_key
        self._last_call = 0.0
        self.calls_made = 0
        self.onchain_calls_skipped = 0

    # -- low-level ------------------------------------------------------
    def _get(self, path: str, params: Optional[dict] = None) -> Any:
        """GET with pacing + 429 backoff. Returns parsed JSON."""
        wait = self.min_interval_s - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        last_exc: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            try:
                resp = self.session.get(
                    f"{self.base_url}{path}", params=params, timeout=30
                )
            except requests.RequestException as exc:  # network blip: retry
                last_exc = exc
                time.sleep(2**attempt)
                continue
            self._last_call = time.monotonic()
            self.calls_made += 1
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else 2**attempt * 5
                time.sleep(min(delay, 60))
                continue
            if resp.status_code == 401:
                body = resp.json() if resp.content else {}
                msg = body.get("status", {}).get("error_message", "unauthorized")
                raise OnchainUnavailable(
                    f"CoinGecko 401 for {path}: {msg} "
                    "(this endpoint needs COINGECKO_API_KEY)"
                )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        raise CoinGeckoError(f"GET {path} failed after retries: {last_exc}")

    # -- no-key tier ----------------------------------------------------
    def ping(self) -> dict:
        return self._get("/ping")

    def simple_price(self, ids: list[str], vs_currency: str = "usd") -> dict:
        return self._get(
            "/simple/price",
            {
                "ids": ",".join(ids),
                "vs_currencies": vs_currency,
                "include_24hr_change": "true",
                "include_24hr_vol": "true",
                "include_market_cap": "true",
            },
        )

    def search(self, query: str) -> dict:
        """Search coins by ticker/name. Returns the raw /search payload."""
        return self._get("/search", {"query": query})

    def trending(self) -> dict:
        return self._get("/search/trending")

    def coin_markets(self, coin_id: str) -> Optional[dict]:
        """One-row /coins/markets snapshot (price, mcap, volume, changes)."""
        rows = self._get(
            "/coins/markets",
            {
                "vs_currency": "usd",
                "ids": coin_id,
                "price_change_percentage": "1h,24h,7d,30d",
            },
        )
        return rows[0] if rows else None

    def coin_detail(self, coin_id: str) -> Optional[dict]:
        """Full /coins/{id} payload: market data, links, platforms, ATH/ATL."""
        return self._get(
            f"/coins/{coin_id}",
            {
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "false",
                "developer_data": "false",
                "sparkline": "false",
            },
        )

    def market_chart(self, coin_id: str, days: int = 30) -> dict:
        """Hourly/daily prices + market caps + volumes for the last N days."""
        return self._get(
            f"/coins/{coin_id}/market_chart",
            {"vs_currency": "usd", "days": days},
        )

    def tickers(self, coin_id: str, limit: int = 10) -> dict:
        return self._get(
            f"/coins/{coin_id}/tickers",
            {
                "order": "volume_desc",
                "depth": "false",
                "include_exchange_logo": "false",
            },
        ) or {"tickers": []}

    def coin_by_solana_mint(self, mint: str) -> Optional[dict]:
        """Resolve a Solana mint address to its CoinGecko coin (no key)."""
        return self._get(f"/coins/solana/contract/{mint}")

    # -- keyed tier: /onchain ------------------------------------------
    def onchain_token(self, mint: str) -> Optional[dict]:
        """Token data by address: price, FDV, reserves, holders, security.

        Needs an API key; returns None (and counts a skip) without one.
        """
        if not self.has_key:
            self.onchain_calls_skipped += 1
            return None
        try:
            data = self._get(f"/onchain/networks/{SOLANA_NETWORK}/tokens/{mint}")
        except OnchainUnavailable:
            self.onchain_calls_skipped += 1
            return None
        return (data or {}).get("data")

    def onchain_token_pools(self, mint: str, limit: int = 10) -> list[dict]:
        """Top DEX pools for a token, by liquidity. Keyed; [] without a key."""
        if not self.has_key:
            self.onchain_calls_skipped += 1
            return []
        try:
            data = self._get(
                f"/onchain/networks/{SOLANA_NETWORK}/tokens/{mint}/pools",
                {"page": 1},
            )
        except OnchainUnavailable:
            self.onchain_calls_skipped += 1
            return []
        return ((data or {}).get("data") or [])[:limit]

    def onchain_new_pools(self, limit: int = 20) -> list[dict]:
        """Newest Solana pools (megafilter). Keyed; [] without a key."""
        if not self.has_key:
            self.onchain_calls_skipped += 1
            return []
        try:
            data = self._get(
                f"/onchain/networks/{SOLANA_NETWORK}/new_pools",
                {"page": 1},
            )
        except OnchainUnavailable:
            self.onchain_calls_skipped += 1
            return []
        return ((data or {}).get("data") or [])[:limit]

    def onchain_pool_ohlcv(
        self, pool_address: str, timeframe: str = "day", limit: int = 30
    ) -> list[list]:
        """OHLCV candles for a pool. Keyed; [] without a key."""
        if not self.has_key:
            self.onchain_calls_skipped += 1
            return []
        try:
            data = self._get(
                f"/onchain/networks/{SOLANA_NETWORK}/pools/{pool_address}/ohlcv/{timeframe}",
                {"aggregate": 1, "limit": limit},
            )
        except OnchainUnavailable:
            self.onchain_calls_skipped += 1
            return []
        return ((data or {}).get("data") or {}).get("attributes", {}).get("ohlcv_list", [])
