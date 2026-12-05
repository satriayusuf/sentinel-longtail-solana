"""Transparent, rule-based signal engine.

Every signal is a plain rule over fetched data — no black box, no LLM
invention. Each signal carries the numbers behind it and the source that
produced them, so a judge can trace every claim in the memo back to a
CoinGecko endpoint or a Solana RPC call.

Scoring (0-100, higher = more interesting / lower risk):
  trend        25 pts  — 7d/30d change, price vs 7-day moving average
  momentum     20 pts  — 24h change, volume vs market cap, volume trend
  volatility   20 pts  — 7d realised volatility, drawdown from 7d high
  valuation    15 pts  — distance from ATH, market-cap / FDV, circulating %
  onchain      20 pts  — mint authority, freeze authority, holder spread,
                         onchain supply vs CoinGecko supply agreement

Verdicts are research signals, NOT financial advice:
  >= 70  STRONG WATCH   — worth a closer look this week
   45-69 WATCH          — interesting, with open questions
   25-44 CAUTION        — material risks, needs a reason to proceed
   < 25  AVOID          — risk flags dominate; walk away unless you can
                          explain every flag
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Signal:
    name: str
    direction: str  # "bullish" | "bearish" | "neutral"
    severity: str  # "info" | "watch" | "risk"
    points: float  # contribution to the 0-100 score (can be negative)
    max_points: float
    detail: str  # plain-language explanation with the numbers
    source: str  # where the numbers came from (endpoint / RPC method)


@dataclass
class Scorecard:
    score: float
    verdict: str
    signals: list[Signal] = field(default_factory=list)

    def summary(self) -> str:
        return f"{self.score:.0f}/100 — {self.verdict}"


def verdict_for(score: float) -> str:
    if score >= 70:
        return "STRONG WATCH"
    if score >= 45:
        return "WATCH"
    if score >= 25:
        return "CAUTION"
    return "AVOID"


def _fmt_price(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 0.01:
        return f"{value:,.4f}"
    return f"{value:.10f}".rstrip("0").rstrip(".")


def _pct(value: Optional[float]) -> str:
    return f"{value:+.1f}%" if value is not None else "n/a"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def sma(values: list[float], window: int) -> Optional[float]:
    if len(values) < window:
        return None
    return sum(values[-window:]) / window


def realised_volatility(prices: list[float]) -> Optional[float]:
    """Annualised-ish 7d volatility from daily log returns (as %/day)."""
    if len(prices) < 3:
        return None
    rets = [
        math.log(prices[i] / prices[i - 1])
        for i in range(1, len(prices))
        if prices[i - 1] > 0 and prices[i] > 0
    ]
    if len(rets) < 2:
        return None
    return statistics.pstdev(rets) * 100.0


def score_token(market: dict, history: dict, onchain: dict) -> Scorecard:
    """Score one token from CoinGecko market data + history + Solana facts.

    ``market``: one /coins/markets row (or /coins/{id} market_data mapped
    to the same keys). ``history``: /coins/{id}/market_chart payload.
    ``onchain``: dict from SolanaRpc.get_mint_info / top_holder_concentration.
    Missing pieces degrade gracefully — a signal simply scores neutral.
    """
    signals: list[Signal] = []
    md = market.get("market_data", market)  # accept both shapes
    prices: list[float] = [p[1] for p in history.get("prices", [])]
    volumes: list[float] = [v[1] for v in history.get("total_volumes", [])]

    chg_1h = md.get("price_change_percentage_1h_in_currency")
    chg_24h = md.get("price_change_percentage_24h")
    chg_7d = md.get("price_change_percentage_7d_in_currency", md.get("price_change_percentage_7d"))
    chg_30d = md.get("price_change_percentage_30d_in_currency", md.get("price_change_percentage_30d"))
    price = md.get("current_price")
    if isinstance(price, dict):
        price = price.get("usd")
    mcap = md.get("market_cap")
    if isinstance(mcap, dict):
        mcap = mcap.get("usd")
    fdv = md.get("fully_diluted_valuation")
    if isinstance(fdv, dict):
        fdv = fdv.get("usd")
    vol24 = md.get("total_volume")
    if isinstance(vol24, dict):
        vol24 = vol24.get("usd")
    ath_chg = md.get("ath_change_percentage")
    if isinstance(ath_chg, dict):
        ath_chg = ath_chg.get("usd")
    circ = md.get("circulating_supply")
    total = md.get("total_supply")

    # ---- TREND (25) ---------------------------------------------------
    trend_pts = 12.5  # neutral start
    sma7 = sma(prices, 7 * 24) if len(prices) >= 24 else sma(prices, max(2, len(prices) // 2))
    above_sma = None
    if price and sma7:
        above_sma = price >= sma7
        trend_pts += 4 if above_sma else -4
    if chg_7d is not None:
        trend_pts += _clamp(chg_7d / 5.0, -4, 4)
    if chg_30d is not None:
        trend_pts += _clamp(chg_30d / 10.0, -4.5, 4.5)
    trend_pts = _clamp(trend_pts, 0, 25)
    signals.append(
        Signal(
            name="Trend (7d / 30d)",
            direction="bullish" if trend_pts >= 15 else ("bearish" if trend_pts <= 9 else "neutral"),
            severity="info",
            points=trend_pts,
            max_points=25,
            detail=(
                f"7d {_pct(chg_7d)}, 30d {_pct(chg_30d)}; "
                f"price {'above' if above_sma else ('below' if above_sma is not None else 'vs unknown')}"
                f" 7d average (${_fmt_price(sma7)} USD)" if sma7 else
                f"7d {_pct(chg_7d)}, 30d {_pct(chg_30d)}; not enough history for a moving average"
            ),
            source="GET /coins/markets + /coins/{id}/market_chart",
        )
    )

    # ---- MOMENTUM / VOLUME (20) ---------------------------------------
    mom_pts = 10.0
    vol_mcap = (vol24 / mcap * 100) if (vol24 and mcap) else None
    if chg_24h is not None:
        # A sharp 24h move in either direction is information, not a buy:
        # reward moderate positive momentum, penalise violent swings.
        mom_pts += _clamp(chg_24h / 4.0, -5, 5)
    if vol_mcap is not None:
        # Healthy long-tail trading: 2-30% of mcap turning over daily.
        if 2 <= vol_mcap <= 30:
            mom_pts += 4
        elif vol_mcap > 100:
            mom_pts -= 3  # wash-trading smell
        elif vol_mcap < 0.5:
            mom_pts -= 3  # illiquid
    if len(volumes) >= 48 and vol24:
        avg_vol_7d = sum(volumes[-7 * 24:]) / max(1, len(volumes[-7 * 24:]))
        if avg_vol_7d > 0:
            ratio = vol24 / avg_vol_7d
            if ratio >= 2:
                mom_pts += 2
                vol_note = f"24h volume {ratio:.1f}x its 7d average — attention is rising"
            elif ratio <= 0.5:
                mom_pts -= 2
                vol_note = f"24h volume {ratio:.1f}x its 7d average — attention is fading"
            else:
                vol_note = f"24h volume {ratio:.1f}x its 7d average"
        else:
            vol_note = "no volume history"
    else:
        vol_note = "no volume history"
    mom_pts = _clamp(mom_pts, 0, 20)
    signals.append(
        Signal(
            name="Momentum & volume",
            direction="bullish" if mom_pts >= 13 else ("bearish" if mom_pts <= 7 else "neutral"),
            severity="info",
            points=mom_pts,
            max_points=20,
            detail=(
                f"24h {_pct(chg_24h)} (1h {_pct(chg_1h)}); "
                f"24h volume ${vol24:,.0f}" + (f" = {vol_mcap:.1f}% of market cap" if vol_mcap else "") +
                f"; {vol_note}"
            ),
            source="GET /coins/markets + /coins/{id}/market_chart",
        )
    )

    # ---- VOLATILITY / DRAWDOWN (20) -----------------------------------
    vol_pts = 10.0
    daily_vol = realised_volatility(prices[::24] if len(prices) > 48 else prices)
    drawdown = None
    if prices:
        peak_7d = max(prices[-7 * 24:]) if len(prices) >= 24 else max(prices)
        if peak_7d > 0 and price:
            drawdown = (price / peak_7d - 1) * 100
    if daily_vol is not None:
        vol_pts += _clamp((8 - daily_vol) / 2.0, -6, 4)  # <8%/day is calmer
    if drawdown is not None:
        vol_pts += _clamp(drawdown / 5.0, -6, 0)  # deep drawdown costs points
    vol_pts = _clamp(vol_pts, 0, 20)
    signals.append(
        Signal(
            name="Volatility & drawdown",
            direction="bearish" if vol_pts <= 7 else "neutral",
            severity="watch" if vol_pts <= 7 else "info",
            points=vol_pts,
            max_points=20,
            detail=(
                f"daily volatility ~{daily_vol:.1f}%"
                if daily_vol is not None else "volatility unknown"
            )
            + (f"; {drawdown:+.1f}% below its 7d high" if drawdown is not None else ""),
            source="GET /coins/{id}/market_chart",
        )
    )

    # ---- VALUATION (15) ------------------------------------------------
    val_pts = 7.5
    mcap_fdv = (mcap / fdv) if (mcap and fdv) else None
    circ_pct = (circ / total * 100) if (circ and total) else None
    if ath_chg is not None:
        # Far below ATH can mean opportunity or a dead token; mild reward
        # for -50..-95%, penalty beyond -99% (likely abandoned).
        if -95 <= ath_chg <= -50:
            val_pts += 2.5
        elif ath_chg < -99:
            val_pts -= 3
    if mcap_fdv is not None:
        if mcap_fdv >= 0.8:
            val_pts += 2.5  # little unlock overhang
        elif mcap_fdv < 0.3:
            val_pts -= 2.5  # most supply still to come
    if circ_pct is not None and circ_pct >= 80:
        val_pts += 2.5
    val_pts = _clamp(val_pts, 0, 15)
    signals.append(
        Signal(
            name="Valuation",
            direction="bullish" if val_pts >= 10 else ("bearish" if val_pts <= 5 else "neutral"),
            severity="info",
            points=val_pts,
            max_points=15,
            detail=(
                f"{ath_chg:.1f}% below all-time high" if ath_chg is not None else "ATH distance unknown"
            )
            + (f"; market cap is {mcap_fdv*100:.0f}% of FDV" if mcap_fdv else "")
            + (f"; {circ_pct:.0f}% of supply circulating" if circ_pct else ""),
            source="GET /coins/{id}",
        )
    )

    # ---- ONCHAIN SAFETY (20) -------------------------------------------
    oc_pts = 10.0
    oc_notes: list[str] = []
    if onchain.get("exists") is False:
        oc_pts = 0
        oc_notes.append("mint account NOT FOUND on Solana — address may be wrong")
    else:
        if "mint_authority_live" in onchain:
            if onchain["mint_authority_live"]:
                oc_pts -= 8
                oc_notes.append("mint authority still LIVE — supply can be inflated")
            else:
                oc_pts += 5
                oc_notes.append("mint authority revoked — supply is fixed")
        if "freeze_authority_set" in onchain:
            if onchain["freeze_authority_set"]:
                oc_pts -= 4
                oc_notes.append("freeze authority is set — holders' tokens can be frozen")
            else:
                oc_pts += 2
                oc_notes.append("no freeze authority")
        conc = onchain.get("concentration", {})
        if conc.get("available"):
            top10 = conc["top10_share_pct"]
            if top10 <= 30:
                oc_pts += 3
                oc_notes.append(f"top 10 holders own {top10:.1f}% — reasonably spread")
            elif top10 >= 70:
                oc_pts -= 5
                oc_notes.append(f"top 10 holders own {top10:.1f}% — highly concentrated")
            else:
                oc_notes.append(f"top 10 holders own {top10:.1f}%")
        else:
            oc_notes.append("holder concentration unavailable (RPC rate-limited)")
        if onchain.get("supply_ui") and total:
            diff = abs(onchain["supply_ui"] - total) / max(total, 1) * 100
            if diff <= 1:
                oc_pts += 2
                oc_notes.append("onchain supply matches CoinGecko (±1%)")
            else:
                oc_pts -= 2
                oc_notes.append(f"onchain supply differs from CoinGecko by {diff:.1f}%")
    oc_pts = _clamp(oc_pts, 0, 20)
    signals.append(
        Signal(
            name="Onchain safety",
            direction="bearish" if oc_pts <= 7 else ("bullish" if oc_pts >= 15 else "neutral"),
            severity="risk" if oc_pts <= 7 else "info",
            points=oc_pts,
            max_points=20,
            detail="; ".join(oc_notes) if oc_notes else "no onchain data",
            source="Solana JSON-RPC: getAccountInfo, getTokenSupply, getTokenLargestAccounts",
        )
    )

    total_score = sum(s.points for s in signals)
    return Scorecard(score=round(total_score, 1), verdict=verdict_for(total_score), signals=signals)


def detect_anomalies(
    market: dict,
    history: dict,
    thresholds: Optional[dict] = None,
) -> list[dict]:
    """Rule-based anomaly detector for the watch mode.

    Returns a list of anomaly dicts (empty = nothing unusual). Thresholds:
    ``price_move_pct`` (24h move magnitude), ``volume_spike_x`` (24h volume
    vs 7d average), ``drawdown_pct`` (drop from 7d high).
    """
    t = {"price_move_pct": 15.0, "volume_spike_x": 3.0, "drawdown_pct": 20.0}
    if thresholds:
        t.update(thresholds)
    anomalies: list[dict] = []
    md = market.get("market_data", market)
    chg_24h = md.get("price_change_percentage_24h")
    if chg_24h is not None and abs(chg_24h) >= t["price_move_pct"]:
        anomalies.append(
            {
                "type": "price_move",
                "severity": "high" if abs(chg_24h) >= 30 else "medium",
                "message": f"24h price move {chg_24h:+.1f}% (threshold ±{t['price_move_pct']}%)",
                "value": chg_24h,
            }
        )
    prices: list[float] = [p[1] for p in history.get("prices", [])]
    volumes: list[float] = [v[1] for v in history.get("total_volumes", [])]
    vol24 = md.get("total_volume")
    if isinstance(vol24, dict):
        vol24 = vol24.get("usd")
    if volumes and vol24:
        avg_vol = sum(volumes[-7 * 24:]) / max(1, len(volumes[-7 * 24:]))
        if avg_vol > 0 and vol24 / avg_vol >= t["volume_spike_x"]:
            anomalies.append(
                {
                    "type": "volume_spike",
                    "severity": "medium",
                    "message": f"24h volume {vol24/avg_vol:.1f}x its 7d average",
                    "value": vol24 / avg_vol,
                }
            )
    price = md.get("current_price")
    if isinstance(price, dict):
        price = price.get("usd")
    if prices and price:
        peak = max(prices[-7 * 24:]) if len(prices) >= 24 else max(prices)
        dd = (price / peak - 1) * 100 if peak > 0 else 0
        if dd <= -t["drawdown_pct"]:
            anomalies.append(
                {
                    "type": "drawdown",
                    "severity": "high",
                    "message": f"{dd:+.1f}% below its 7d high",
                    "value": dd,
                }
            )
    return anomalies
