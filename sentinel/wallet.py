"""Wallet command: read-only exposure check for a Solana wallet.

Lists every SPL token account the wallet holds, resolves each mint to its
CoinGecko coin, prices it, and prints a holdings table plus a USD total.
Nothing is signed, nothing moves — pure reads via Solana JSON-RPC and the
CoinGecko public API.
"""

from __future__ import annotations

from .coingecko import CoinGeckoClient
from .solana_rpc import SolanaRpc


def wallet_exposure(cg: CoinGeckoClient, rpc: SolanaRpc, wallet: str) -> dict:
    accounts = rpc.get_wallet_token_accounts(wallet)
    rows = []
    total_usd = 0.0
    for acct in accounts:
        coin = cg.coin_by_solana_mint(acct["mint"])
        price_usd = None
        coin_id = None
        if coin:
            coin_id = coin["id"]
            markets = cg.coin_markets(coin_id)
            if markets:
                price_usd = markets.get("current_price")
        value_usd = price_usd * acct["ui_amount"] if price_usd else None
        if value_usd:
            total_usd += value_usd
        rows.append(
            {
                "mint": acct["mint"],
                "coin_id": coin_id,
                "symbol": (coin.get("symbol") or "?").upper() if coin else "?",
                "name": coin.get("name") if coin else "unknown (not on CoinGecko)",
                "amount": acct["ui_amount"],
                "price_usd": price_usd,
                "value_usd": value_usd,
            }
        )
    rows.sort(key=lambda r: (r["value_usd"] or -1), reverse=True)
    return {
        "wallet": wallet,
        "holdings": rows,
        "total_usd": round(total_usd, 2),
        "priced": sum(1 for r in rows if r["value_usd"] is not None),
        "unpriced": sum(1 for r in rows if r["value_usd"] is None),
    }
