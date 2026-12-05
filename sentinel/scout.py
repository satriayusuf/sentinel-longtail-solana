"""New-pool scout: screen the newest Solana pools against safety rules.

Keyed path (``COINGECKO_API_KEY`` set): pulls the newest pools from the
CoinGecko onchain megafilter endpoint, then for each pool checks the base
token's mint on Solana RPC (mint authority live? freeze authority set?)
and drops pools that fail the rules. Survivors get a one-line brief with
their reasons.

No-key path: the megafilter endpoint requires a key, so the scout says so
plainly and exits — it never invents pool data from another source.
"""

from __future__ import annotations

from .coingecko import CoinGeckoClient
from .solana_rpc import SolanaRpc, SolanaRpcError

MIN_LIQUIDITY_USD = 5_000.0


def screen_pool(cg: CoinGeckoClient, rpc: SolanaRpc, pool: dict) -> dict:
    """Apply the scout rules to one /onchain new-pool entry."""
    attr = pool.get("attributes", {})
    rel = pool.get("relationships", {})
    base_token = (rel.get("base_token") or {}).get("data", {})
    mint = base_token.get("id", "").replace("solana_", "")
    name = attr.get("name", "?")
    liquidity = attr.get("reserve_in_usd")
    reasons: list[str] = []
    passed = True

    if liquidity is None or float(liquidity) < MIN_LIQUIDITY_USD:
        passed = False
        reasons.append(f"liquidity ${float(liquidity or 0):,.0f} < ${MIN_LIQUIDITY_USD:,.0f} minimum")
    if not mint:
        passed = False
        reasons.append("no base-token mint in pool data")
        return {"name": name, "mint": mint, "passed": passed, "reasons": reasons,
                "liquidity_usd": liquidity, "pool_address": pool.get("id")}
    try:
        info = rpc.get_mint_info(mint)
    except SolanaRpcError as exc:
        return {"name": name, "mint": mint, "passed": False,
                "reasons": [f"Solana RPC check failed: {exc}"],
                "liquidity_usd": liquidity, "pool_address": pool.get("id")}
    if not info.get("exists"):
        passed = False
        reasons.append("mint account not found on Solana")
    else:
        if info.get("mint_authority_live"):
            passed = False
            reasons.append("mint authority still LIVE")
        if info.get("freeze_authority_set"):
            reasons.append("freeze authority set (caution, not a fail)")
    if passed and not reasons:
        reasons.append("mint authority revoked; liquidity above minimum")
    return {
        "name": name,
        "mint": mint,
        "passed": passed,
        "reasons": reasons,
        "liquidity_usd": liquidity,
        "pool_address": pool.get("id"),
        "price_usd": attr.get("base_token_price_usd"),
        "fdv_usd": attr.get("fdv_usd"),
    }


def scout_new_pools(cg: CoinGeckoClient, rpc: SolanaRpc, limit: int = 20) -> dict:
    if not cg.has_key:
        return {
            "available": False,
            "reason": (
                "The new-pools megafilter endpoint needs a CoinGecko API key. "
                "Set COINGECKO_API_KEY (the complimentary Analyst key from the "
                "hackathon access form) and re-run."
            ),
            "passed": [],
            "dropped": [],
        }
    pools = cg.onchain_new_pools(limit=limit)
    passed, dropped = [], []
    for pool in pools:
        verdict = screen_pool(cg, rpc, pool)
        (passed if verdict["passed"] else dropped).append(verdict)
    return {"available": True, "passed": passed, "dropped": dropped}
