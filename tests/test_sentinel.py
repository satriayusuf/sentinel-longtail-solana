"""Unit tests for Sentinel — no network, deterministic fixtures.

Run:  python -m unittest discover -s tests -v
Live smoke test (hits real CoinGecko + Solana RPC):
  SENTINEL_LIVE=1 python -m unittest tests.test_live -v
"""

import base64
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinel.coingecko import CoinGeckoClient
from sentinel.report import render_html, render_markdown
from sentinel.signals import detect_anomalies, realised_volatility, score_token, sma
from sentinel.solana_rpc import parse_mint_account


def make_mint_blob(
    mint_auth_live=True, freeze_set=False, decimals=6, supply_raw=1_000_000_000
):
    raw = bytearray(82)
    raw[0:4] = (1 if mint_auth_live else 0).to_bytes(4, "little")
    raw[4:36] = bytes(range(32))
    raw[36:44] = supply_raw.to_bytes(8, "little")
    raw[44] = decimals
    raw[45:49] = (1 if freeze_set else 0).to_bytes(4, "little")
    raw[49:81] = bytes(range(32, 64))
    return base64.b64encode(bytes(raw)).decode()


def make_market(**over):
    m = {
        "current_price": 0.001,
        "market_cap": 10_000_000,
        "fully_diluted_valuation": 12_000_000,
        "total_volume": 1_500_000,
        "price_change_percentage_24h": 3.0,
        "price_change_percentage_1h_in_currency": 0.5,
        "price_change_percentage_7d_in_currency": 12.0,
        "price_change_percentage_30d_in_currency": 25.0,
        "ath_change_percentage": -60.0,
        "circulating_supply": 900_000_000,
        "total_supply": 1_000_000_000,
        "low_24h": 0.00095,
        "high_24h": 0.00105,
    }
    m.update(over)
    return m


def make_history(n_days=30, start=0.0008, end=0.001, vol=1_000_000):
    import random

    rng = random.Random(42)
    prices, volumes = [], []
    for i in range(n_days * 24):
        t = 1_700_000_000_000 + i * 3_600_000
        p = start + (end - start) * i / max(1, n_days * 24 - 1)
        p *= 1 + rng.uniform(-0.01, 0.01)
        prices.append([t, p])
        volumes.append([t, vol * (1 + rng.uniform(-0.2, 0.2))])
    return {"prices": prices, "total_volumes": volumes}


SAFE_ONCHAIN = {
    "exists": True,
    "mint_authority_live": False,
    "freeze_authority_set": False,
    "decimals": 6,
    "supply_ui": 1_000_000_000,
    "concentration": {"available": True, "top10_share_pct": 22.0, "top1_share_pct": 5.0},
}

RISKY_ONCHAIN = {
    "exists": True,
    "mint_authority_live": True,
    "freeze_authority_set": True,
    "decimals": 6,
    "supply_ui": 1_000_000_000,
    "concentration": {"available": True, "top10_share_pct": 85.0, "top1_share_pct": 40.0},
}


class TestMintParsing(unittest.TestCase):
    def test_revoked_mint_and_no_freeze(self):
        info = parse_mint_account(make_mint_blob(False, False, 6, 123456))
        self.assertFalse(info["mint_authority_live"])
        self.assertFalse(info["freeze_authority_set"])
        self.assertEqual(info["decimals"], 6)
        self.assertEqual(info["supply_raw"], 123456)
        self.assertAlmostEqual(info["supply_ui"], 0.123456)

    def test_live_mint_and_freeze(self):
        info = parse_mint_account(make_mint_blob(True, True, 9, 10**12))
        self.assertTrue(info["mint_authority_live"])
        self.assertTrue(info["freeze_authority_set"])
        self.assertEqual(info["decimals"], 9)

    def test_short_blob_rejected(self):
        with self.assertRaises(ValueError):
            parse_mint_account(base64.b64encode(b"short").decode())


class TestIndicators(unittest.TestCase):
    def test_sma(self):
        self.assertAlmostEqual(sma([1, 2, 3, 4], 2), 3.5)
        self.assertIsNone(sma([1, 2], 5))

    def test_volatility_flat_series_near_zero(self):
        self.assertLess(realised_volatility([1.0] * 10), 0.01)

    def test_volatility_rising_series_positive(self):
        self.assertGreater(realised_volatility([1.0, 1.1, 1.2, 1.35, 1.5]), 0)


class TestScoring(unittest.TestCase):
    def test_healthy_token_scores_high(self):
        sc = score_token(make_market(), make_history(), SAFE_ONCHAIN)
        self.assertGreaterEqual(sc.score, 60)
        self.assertIn(sc.verdict, ("STRONG WATCH", "WATCH"))
        self.assertEqual(len(sc.signals), 5)
        self.assertAlmostEqual(sum(s.points for s in sc.signals), sc.score, places=1)

    def test_risky_token_scores_low(self):
        market = make_market(
            price_change_percentage_24h=-25.0,
            price_change_percentage_7d_in_currency=-45.0,
            price_change_percentage_30d_in_currency=-80.0,
            ath_change_percentage=-99.5,
            total_volume=10_000,
        )
        sc = score_token(market, make_history(start=0.01, end=0.001), RISKY_ONCHAIN)
        self.assertLess(sc.score, 45)
        self.assertIn(sc.verdict, ("CAUTION", "AVOID"))

    def test_missing_onchain_degrades_gracefully(self):
        sc = score_token(make_market(), make_history(), {"exists": None})
        self.assertTrue(0 <= sc.score <= 100)
        self.assertEqual(len(sc.signals), 5)

    def test_mint_not_found_scores_zero_onchain(self):
        sc = score_token(make_market(), make_history(), {"exists": False})
        onchain = [s for s in sc.signals if s.name == "Onchain safety"][0]
        self.assertEqual(onchain.points, 0)


class TestAnomalies(unittest.TestCase):
    def test_price_move_detected(self):
        found = detect_anomalies(make_market(price_change_percentage_24h=22.0), make_history())
        self.assertTrue(any(a["type"] == "price_move" for a in found))

    def test_calm_market_no_anomaly(self):
        found = detect_anomalies(make_market(), make_history())
        self.assertEqual(found, [])


class TestClientFallback(unittest.TestCase):
    def test_onchain_calls_skip_without_key(self):
        cg = CoinGeckoClient(api_key=None)
        self.assertFalse(cg.has_key)
        self.assertIsNone(cg.onchain_token("So11111111111111111111111111111111111111112"))
        self.assertEqual(cg.onchain_token_pools("So11111111111111111111111111111111111111112"), [])
        self.assertEqual(cg.onchain_new_pools(), [])
        self.assertEqual(cg.onchain_pool_ohlcv("abc"), [])
        self.assertGreater(cg.onchain_calls_skipped, 0)


class TestReports(unittest.TestCase):
    def _memo(self):
        market = make_market()
        sc = score_token(market, make_history(), SAFE_ONCHAIN)
        return {
            "token": {"id": "testcoin", "name": "Test Coin", "symbol": "TEST",
                      "mint": "So11111111111111111111111111111111111111112"},
            "market": market,
            "detail": {"categories": ["Meme"], "market_cap_rank": 1234},
            "history": make_history(),
            "tickers": [],
            "pools": [],
            "onchain_token": None,
            "onchain": SAFE_ONCHAIN,
            "scorecard": {
                "score": sc.score, "verdict": sc.verdict,
                "signals": [{"name": s.name, "direction": s.direction,
                             "severity": s.severity, "points": s.points,
                             "max_points": s.max_points, "detail": s.detail,
                             "source": s.source} for s in sc.signals],
            },
            "anomalies": [],
            "meta": {
                "generated_at_utc": "2026-12-05T00:00:00+00:00",
                "duration_s": 1.0, "coingecko_calls": 5,
                "onchain_api_key": False, "onchain_calls_skipped": 2,
                "coingecko_coin_url": "https://www.coingecko.com/en/coins/testcoin",
                "sources": ["GET /coins/markets"],
            },
        }

    def test_markdown_contains_score_sources_and_disclaimer(self):
        md = render_markdown(self._memo())
        self.assertIn("Test Coin", md)
        self.assertIn("not financial advice", md)
        self.assertIn("CoinGecko", md)
        self.assertIn("GET /coins/markets", md)

    def test_html_is_single_file_with_chart(self):
        html_doc = render_html(self._memo())
        self.assertIn("<svg", html_doc)
        self.assertIn("Test Coin", html_doc)
        self.assertIn("CoinGecko", html_doc)


if __name__ == "__main__":
    unittest.main()
