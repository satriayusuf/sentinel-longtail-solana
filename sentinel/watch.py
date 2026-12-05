"""Watch mode: poll a watchlist of Solana tokens and log anomalies.

State lives in a JSON file (default ``watch_state.json`` next to the
watchlist): last-seen prices, alert history. Each poll compares fresh
CoinGecko market data + 7d history against the thresholds in
``sentinel.signals.detect_anomalies`` and appends any hit to a JSONL alert
log. ``--once`` runs a single pass (good for cron); without it the agent
loops on its own until stopped — the autonomous part of the track.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .coingecko import CoinGeckoClient
from .research import research_token
from .signals import detect_anomalies
from .solana_rpc import SolanaRpc


def load_watchlist(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    if isinstance(data, list):
        return data
    return data.get("tokens", [])


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, indent=2))


def check_once(
    cg: CoinGeckoClient,
    rpc: SolanaRpc,
    entries: list[dict],
    state: dict,
    alert_log: Path,
    thresholds: Optional[dict] = None,
) -> list[dict]:
    """One poll over the watchlist. Returns the new alerts found."""
    alerts: list[dict] = []
    now = datetime.now(timezone.utc).isoformat()
    for entry in entries:
        query = entry.get("mint") or entry.get("id") or entry.get("query")
        label = entry.get("label") or query
        try:
            memo = research_token(cg, rpc, query, history_days=7)
        except Exception as exc:  # one token failing must not stop the watch
            print(f"[{now}] {label}: check failed — {exc}")
            continue
        found = memo["anomalies"]
        prev = state.get(query, {})
        state[query] = {
            "label": label,
            "last_price": (memo["market"] or {}).get("current_price"),
            "last_score": memo["scorecard"]["score"],
            "last_verdict": memo["scorecard"]["verdict"],
            "last_checked": now,
        }
        for a in found:
            alert = {
                "ts_utc": now,
                "token": label,
                "coin_id": memo["token"]["id"],
                "mint": memo["token"].get("mint"),
                "type": a["type"],
                "severity": a["severity"],
                "message": a["message"],
                "score": memo["scorecard"]["score"],
                "verdict": memo["scorecard"]["verdict"],
                "coin_url": memo["meta"]["coingecko_coin_url"],
            }
            alerts.append(alert)
            with alert_log.open("a") as fh:
                fh.write(json.dumps(alert) + "\n")
            print(f"[{now}] ALERT {label} [{a['severity'].upper()}] {a['message']} "
                  f"(score {memo['scorecard']['score']:.0f} {memo['scorecard']['verdict']})")
        if not found:
            print(f"[{now}] {label}: ok — "
                  f"score {memo['scorecard']['score']:.0f} {memo['scorecard']['verdict']}, "
                  f"no anomaly")
    return alerts


def run_watch(
    cg: CoinGeckoClient,
    rpc: SolanaRpc,
    watchlist_path: Path,
    state_path: Path,
    alert_log: Path,
    interval_s: int = 900,
    once: bool = False,
    thresholds: Optional[dict] = None,
) -> int:
    entries = load_watchlist(watchlist_path)
    if not entries:
        print(f"watchlist is empty: {watchlist_path}")
        return 1
    state = load_state(state_path)
    while True:
        check_once(cg, rpc, entries, state, alert_log, thresholds)
        save_state(state_path, state)
        if once:
            return 0
        print(f"Sleeping {interval_s}s until the next poll...")
        time.sleep(interval_s)
