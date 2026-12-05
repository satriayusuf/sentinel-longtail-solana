"""Solana JSON-RPC client for Sentinel (read-only).

Used to verify, onchain, what CoinGecko reports offchain:

* a token mint really exists, its decimals and total supply;
* whether the mint authority is still live (supply can be inflated) and
  whether a freeze authority is set (holders' tokens can be frozen);
* how concentrated the largest holders are;
* what SPL tokens a wallet holds, and how much of each (wallet command).

No key, no signing, no transactions — every call is a read. Public RPC
endpoints are rate-limited, so calls retry with backoff across two
endpoints and holder data is treated as best-effort: if the RPC refuses,
the memo records "unavailable" instead of failing the whole research run.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any, Optional

import requests

TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
DEFAULT_ENDPOINTS = [
    "https://api.mainnet-beta.solana.com",
    "https://solana-rpc.publicnode.com",
]

# Layout of a Solana SPL Token mint account (82 bytes):
#   0..4   mint_authority_option  (u32, 0 = none / revoked)
#   4..36  mint_authority         (pubkey, if option != 0)
#  36..44  supply                 (u64, raw units)
#  44      decimals               (u8)
#  45..49  freeze_authority_option (u32, 0 = none)
#  49..81  freeze_authority       (pubkey, if option != 0)
MINT_ACCOUNT_LEN = 82


def parse_mint_account(data_b64: str) -> dict:
    """Decode a base64 mint account blob into its onchain facts."""
    raw = base64.b64decode(data_b64)
    if len(raw) < MINT_ACCOUNT_LEN:
        raise ValueError(f"mint account is {len(raw)} bytes, expected 82")
    mint_auth_opt = int.from_bytes(raw[0:4], "little")
    freeze_auth_opt = int.from_bytes(raw[45:49], "little")
    supply_raw = int.from_bytes(raw[36:44], "little")
    decimals = raw[44]
    return {
        "mint_authority_live": mint_auth_opt != 0,
        "mint_authority": base64.b64encode(raw[4:36]).decode() if mint_auth_opt else None,
        "freeze_authority_set": freeze_auth_opt != 0,
        "freeze_authority": base64.b64encode(raw[49:81]).decode() if freeze_auth_opt else None,
        "supply_raw": supply_raw,
        "decimals": decimals,
        "supply_ui": supply_raw / (10**decimals) if decimals <= 18 else None,
    }


class SolanaRpcError(Exception):
    """Raised when the Solana RPC cannot serve a request."""


class SolanaRpc:
    """Minimal read-only Solana JSON-RPC client with endpoint fallback."""

    def __init__(
        self,
        endpoints: Optional[list[str]] = None,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.endpoints = endpoints or list(DEFAULT_ENDPOINTS)
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "User-Agent": "sentinel-longtail-agent/1.0",
            }
        )
        self._req_id = 0

    def _call(self, method: str, params: list, retries: int = 3) -> Any:
        """Call one RPC method, trying each endpoint with backoff."""
        last_err: Optional[str] = None
        for endpoint in self.endpoints:
            for attempt in range(retries):
                self._req_id += 1
                payload = {
                    "jsonrpc": "2.0",
                    "id": self._req_id,
                    "method": method,
                    "params": params,
                }
                try:
                    resp = self.session.post(endpoint, data=json.dumps(payload), timeout=30)
                except requests.RequestException as exc:
                    last_err = f"{endpoint}: {exc}"
                    time.sleep(2**attempt)
                    continue
                try:
                    body = resp.json()
                except ValueError:
                    last_err = f"{endpoint}: non-JSON response"
                    time.sleep(2**attempt)
                    continue
                if "error" in body:
                    err = body["error"]
                    # 429 / "could not find account" etc: retry briefly,
                    # then fall through to the next endpoint.
                    last_err = f"{endpoint}: {err.get('message', err)}"
                    time.sleep(1 + attempt)
                    continue
                return body.get("result")
        raise SolanaRpcError(f"{method} failed on all endpoints: {last_err}")

    # -- mint verification ----------------------------------------------
    def get_mint_info(self, mint: str) -> dict:
        """Onchain facts for a mint: authority flags, decimals, supply.

        Returns {"exists": False} when the mint account does not exist.
        """
        result = self._call("getAccountInfo", [mint, {"encoding": "base64"}])
        value = (result or {}).get("value")
        if not value:
            return {"exists": False, "mint": mint}
        data_b64 = value["data"][0]
        info = parse_mint_account(data_b64)
        info.update(
            {
                "exists": True,
                "mint": mint,
                "owner": value.get("owner"),
                "lamports": value.get("lamports"),
                "slot": (result or {}).get("context", {}).get("slot"),
            }
        )
        return info

    def get_token_supply(self, mint: str) -> Optional[dict]:
        result = self._call("getTokenSupply", [mint])
        return (result or {}).get("value")

    def get_largest_accounts(self, mint: str, limit: int = 20) -> list[dict]:
        """Largest token holders. Best-effort: [] when the RPC refuses.

        Note: the public mainnet-beta endpoint rate-limits this method
        aggressively, so we fail fast (one attempt per endpoint) instead of
        hammering it — a miss is reported as unavailable, never faked.
        """
        try:
            result = self._call("getTokenLargestAccounts", [mint], retries=1)
        except SolanaRpcError:
            return []
        return ((result or {}).get("value") or [])[:limit]

    def top_holder_concentration(self, mint: str) -> dict:
        """Share of supply held by the top 10 holders (best-effort)."""
        supply = self.get_token_supply(mint)
        if not supply:
            return {"available": False}
        total_raw = int(supply["amount"])
        holders = self.get_largest_accounts(mint, limit=10)
        if not holders or total_raw <= 0:
            return {"available": False}
        top10_raw = sum(int(h["amount"]) for h in holders)
        return {
            "available": True,
            "top10_share_pct": round(100.0 * top10_raw / total_raw, 2),
            "top1_share_pct": round(100.0 * int(holders[0]["amount"]) / total_raw, 2),
            "holders_sampled": len(holders),
            "total_supply_raw": total_raw,
        }

    # -- wallet (read-only) ---------------------------------------------
    def get_wallet_token_accounts(self, wallet: str) -> list[dict]:
        """All SPL token accounts owned by a wallet, with balances."""
        result = self._call(
            "getTokenAccountsByOwner",
            [
                wallet,
                {"programId": TOKEN_PROGRAM_ID},
                {"encoding": "jsonParsed"},
            ],
        )
        accounts = []
        for entry in (result or {}).get("value", []):
            info = entry["account"]["data"]["parsed"]["info"]
            amount = info["tokenAmount"]
            if float(amount.get("uiAmount") or 0) <= 0:
                continue
            accounts.append(
                {
                    "mint": info["mint"],
                    "ui_amount": float(amount["uiAmount"]),
                    "decimals": amount["decimals"],
                    "account": entry["pubkey"],
                }
            )
        return accounts
