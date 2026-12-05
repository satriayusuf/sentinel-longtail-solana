"""Live smoke test — hits the real CoinGecko API and Solana RPC.

Run:  SENTINEL_LIVE=1 python -m unittest tests.test_live -v
Skipped by default so the offline suite stays hermetic.
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinel.coingecko import CoinGeckoClient
from sentinel.research import research_token
from sentinel.solana_rpc import SolanaRpc

LIVE = os.environ.get("SENTINEL_LIVE") == "1"
BONK_MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"


@unittest.skipUnless(LIVE, "set SENTINEL_LIVE=1 to run live checks")
class TestLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cg = CoinGeckoClient()
        cls.rpc = SolanaRpc()

    def test_ping(self):
        self.assertIn("gecko_says", self.cg.ping())

    def test_search_and_markets(self):
        results = self.cg.search("bonk")["coins"]
        self.assertTrue(any(c["id"] == "bonk" for c in results))
        row = self.cg.coin_markets("bonk")
        self.assertIsNotNone(row)
        self.assertGreater(row["current_price"], 0)
        self.assertGreater(row["market_cap"], 0)

    def test_mint_resolution(self):
        coin = self.cg.coin_by_solana_mint(BONK_MINT)
        self.assertIsNotNone(coin)
        self.assertEqual(coin["id"], "bonk")

    def test_solana_mint_verification(self):
        info = self.rpc.get_mint_info(BONK_MINT)
        self.assertTrue(info["exists"])
        self.assertEqual(info["decimals"], 5)
        self.assertFalse(info["mint_authority_live"])  # BONK mint is revoked

    def test_full_research_bonk(self):
        memo = research_token(self.cg, self.rpc, "BONK", history_days=7)
        self.assertEqual(memo["token"]["id"], "bonk")
        self.assertTrue(0 <= memo["scorecard"]["score"] <= 100)
        self.assertEqual(len(memo["scorecard"]["signals"]), 5)
        self.assertTrue(memo["onchain"]["exists"])
        self.assertIn("GET /coins/markets", memo["meta"]["sources"])


if __name__ == "__main__":
    unittest.main()
