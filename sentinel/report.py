"""Report renderers: a Markdown research memo and a single-file HTML report.

Both renderers only print numbers that came from the memo dict — they never
invent figures. The HTML report embeds an SVG sparkline drawn from the real
/coingecko market_chart prices, and every section cites its source endpoint.
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone

ATTRIBUTION = "Market data powered by CoinGecko"
DISCLAIMER = (
    "Research signals only — not financial advice. Scores come from "
    "transparent rules over live CoinGecko and Solana data; do your own "
    "research before any trade."
)


def _fmt_price(value) -> str:
    """Price formatting that never falls back to scientific notation."""
    if value is None:
        return "n/a"
    if abs(value) >= 0.01:
        return _fmt_usd(value)
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return f"${text}"


def _fmt_usd(value, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 1_000_000_000:
        return f"${value/1e9:,.2f}B"
    if abs(value) >= 1_000_000:
        return f"${value/1e6:,.2f}M"
    if abs(value) >= 1_000:
        return f"${value:,.2f}"
    if abs(value) >= 0.01:
        return f"${value:,.4f}"
    return _fmt_price(value)


def _fmt_pct(value) -> str:
    return f"{value:+.1f}%" if value is not None else "n/a"


def _fmt_num(value) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 1e12:
        return f"{value/1e12:,.2f}T"
    if abs(value) >= 1e9:
        return f"{value/1e9:,.2f}B"
    if abs(value) >= 1e6:
        return f"{value/1e6:,.2f}M"
    return f"{value:,.0f}"


def _sparkline_svg(prices: list, width: int = 720, height: int = 180) -> str:
    """Minimal SVG line chart from a list of [timestamp_ms, price] pairs."""
    if len(prices) < 2:
        return ""
    xs = [p[0] for p in prices]
    ys = [p[1] for p in prices]
    lo, hi = min(ys), max(ys)
    span = (hi - lo) or 1
    pad = 8
    pts = []
    for i, (t, v) in enumerate(prices):
        x = pad + (t - xs[0]) / max(xs[-1] - xs[0], 1) * (width - 2 * pad)
        y = height - pad - (v - lo) / span * (height - 2 * pad)
        pts.append(f"{x:.1f},{y:.1f}")
    first, last = ys[0], ys[-1]
    color = "#16a34a" if last >= first else "#dc2626"
    change = (last / first - 1) * 100 if first else 0
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="Price chart, {change:+.1f}% over the period">'
        f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" '
        f'stroke-width="2"/></svg>'
    )


def render_markdown(memo: dict) -> str:
    token = memo["token"]
    market = memo["market"] or {}
    sc = memo["scorecard"]
    onchain = memo["onchain"]
    meta = memo["meta"]
    lines: list[str] = []
    lines.append(f"# Sentinel research memo — {token['name']} ({token['symbol']})")
    lines.append("")
    lines.append(f"**Score: {sc['score']:.0f}/100 — {sc['verdict']}**")
    lines.append("")
    lines.append(f"- Price: {_fmt_usd(market.get('current_price'))} "
                 f"({_fmt_pct(market.get('price_change_percentage_24h'))} / 24h, "
                 f"{_fmt_pct(market.get('price_change_percentage_7d_in_currency'))} / 7d)")
    lines.append(f"- Market cap: {_fmt_usd(market.get('market_cap'))} "
                 f"(rank #{memo['detail'].get('market_cap_rank') or 'n/a'}) · "
                 f"FDV {_fmt_usd(market.get('fully_diluted_valuation'))}")
    lines.append(f"- 24h volume: {_fmt_usd(market.get('total_volume'))} · "
                 f"24h range {_fmt_usd(market.get('low_24h'))} – {_fmt_usd(market.get('high_24h'))}")
    lines.append(f"- Circulating supply: {_fmt_num(market.get('circulating_supply'))} / "
                 f"{_fmt_num(market.get('total_supply'))} total")
    if token.get("mint"):
        lines.append(f"- Solana mint: `{token['mint']}`")
    lines.append("")
    lines.append("## Signals")
    lines.append("")
    lines.append("| Signal | Points | Direction | What the data says |")
    lines.append("|---|---|---|---|")
    for s in sc["signals"]:
        lines.append(f"| {s['name']} | {s['points']:.1f}/{s['max_points']:.0f} | "
                     f"{s['direction']} | {s['detail']} |")
    lines.append("")
    if memo["anomalies"]:
        lines.append("## Anomalies detected")
        lines.append("")
        for a in memo["anomalies"]:
            lines.append(f"- **{a['severity'].upper()}** — {a['message']}")
        lines.append("")
    lines.append("## Onchain verification (Solana RPC)")
    lines.append("")
    if onchain.get("exists") is True:
        lines.append(f"- Mint account exists; decimals {onchain.get('decimals')}; "
                     f"supply {_fmt_num(onchain.get('supply_ui'))}")
        lines.append(f"- Mint authority: {'STILL LIVE' if onchain.get('mint_authority_live') else 'revoked'}")
        lines.append(f"- Freeze authority: {'SET' if onchain.get('freeze_authority_set') else 'none'}")
        conc = onchain.get("concentration", {})
        if conc.get("available"):
            lines.append(f"- Top 10 holders: {conc['top10_share_pct']:.1f}% of supply "
                         f"(largest single holder {conc['top1_share_pct']:.1f}%)")
        else:
            lines.append("- Holder concentration: unavailable (RPC rate-limited at check time)")
    elif onchain.get("exists") is False:
        lines.append("- Mint account NOT FOUND on Solana.")
    else:
        lines.append(f"- Onchain check unavailable: {onchain.get('error', 'no mint address')}")
    lines.append("")
    if memo.get("pools"):
        lines.append("## Top DEX pools (CoinGecko onchain)")
        lines.append("")
        for p in memo["pools"]:
            attr = p.get("attributes", {})
            lines.append(f"- {attr.get('name', p.get('id'))}: "
                         f"price {_fmt_usd(attr.get('base_token_price_usd'))}, "
                         f"liquidity {_fmt_usd(attr.get('reserve_in_usd'))}, "
                         f"24h volume {_fmt_usd(attr.get('volume_usd', {}).get('h24'))}")
        lines.append("")
    elif token.get("mint") and not meta.get("onchain_api_key"):
        lines.append("> Pool-level data needs a CoinGecko API key "
                     "(set `COINGECKO_API_KEY`); the memo used market endpoints only.")
        lines.append("")
    if memo.get("tickers"):
        lines.append("## Most active markets")
        lines.append("")
        for t in memo["tickers"]:
            last = (t.get("converted_last") or {}).get("usd") or t.get("last")
            lines.append(f"- {t.get('market', {}).get('name')}: {t.get('base')}/{t.get('target')} — "
                         f"last {_fmt_usd(last)}, 24h volume {_fmt_usd(t.get('converted_volume', {}).get('usd'))}")
        lines.append("")
    lines.append("## Sources")
    lines.append("")
    for src in meta["sources"]:
        lines.append(f"- `{src}`")
    lines.append(f"- CoinGecko coin page: {meta['coingecko_coin_url']}")
    lines.append("")
    lines.append(f"_{ATTRIBUTION}. Generated {meta['generated_at_utc']} UTC in "
                 f"{meta['duration_s']}s ({meta['coingecko_calls']} CoinGecko calls)._")
    lines.append("")
    lines.append(f"_{DISCLAIMER}_")
    lines.append("")
    return "\n".join(lines)


def render_html(memo: dict) -> str:
    token = memo["token"]
    market = memo["market"] or {}
    sc = memo["scorecard"]
    onchain = memo["onchain"]
    meta = memo["meta"]
    prices = memo["history"].get("prices", [])
    esc = html.escape

    def verdict_class(v: str) -> str:
        return {
            "STRONG WATCH": "good",
            "WATCH": "good",
            "CAUTION": "warn",
            "AVOID": "bad",
        }.get(v, "warn")

    rows = ""
    for s in sc["signals"]:
        arrow = {"bullish": "▲", "bearish": "▼", "neutral": "●"}[s["direction"]]
        rows += (
            f"<tr><td>{esc(s['name'])}</td>"
            f"<td>{s['points']:.1f} / {s['max_points']:.0f}</td>"
            f"<td>{arrow} {s['direction']}</td>"
            f"<td>{esc(s['detail'])}</td>"
            f"<td><code>{esc(s['source'])}</code></td></tr>"
        )

    anomalies_html = ""
    if memo["anomalies"]:
        items = "".join(
            f"<li><strong>{esc(a['severity'].upper())}</strong> — {esc(a['message'])}</li>"
            for a in memo["anomalies"]
        )
        anomalies_html = f"<h2>Anomalies detected</h2><ul>{items}</ul>"

    if onchain.get("exists") is True:
        conc = onchain.get("concentration", {})
        conc_line = (
            f"Top 10 holders own {conc['top10_share_pct']:.1f}% of supply."
            if conc.get("available")
            else "Holder concentration unavailable (RPC rate-limited at check time)."
        )
        onchain_html = (
            f"<li>Mint account exists; decimals {onchain.get('decimals')}; "
            f"supply {_fmt_num(onchain.get('supply_ui'))}</li>"
            f"<li>Mint authority: <strong>{'STILL LIVE' if onchain.get('mint_authority_live') else 'revoked'}</strong></li>"
            f"<li>Freeze authority: <strong>{'SET' if onchain.get('freeze_authority_set') else 'none'}</strong></li>"
            f"<li>{esc(conc_line)}</li>"
        )
    elif onchain.get("exists") is False:
        onchain_html = "<li><strong>Mint account NOT FOUND on Solana.</strong></li>"
    else:
        onchain_html = f"<li>Onchain check unavailable: {esc(str(onchain.get('error', 'no mint address')))}</li>"

    pools_html = ""
    if memo.get("pools"):
        items = "".join(
            f"<li>{esc(p.get('attributes', {}).get('name', p.get('id', '')))}: "
            f"price {_fmt_usd(p.get('attributes', {}).get('base_token_price_usd'))}, "
            f"liquidity {_fmt_usd(p.get('attributes', {}).get('reserve_in_usd'))}</li>"
            for p in memo["pools"]
        )
        pools_html = f"<h2>Top DEX pools (CoinGecko onchain)</h2><ul>{items}</ul>"
    elif token.get("mint") and not meta.get("onchain_api_key"):
        pools_html = (
            "<p><em>Pool-level data needs a CoinGecko API key "
            "(set <code>COINGECKO_API_KEY</code>); this memo used market endpoints only.</em></p>"
        )

    sources = "".join(f"<li><code>{esc(s)}</code></li>" for s in meta["sources"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel — {esc(token['name'])} ({esc(token['symbol'])}) research memo</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; line-height: 1.5; }}
  .score {{ font-size: 1.6rem; font-weight: 700; padding: .4rem .8rem; border-radius: .5rem; display: inline-block; }}
  .good {{ background: #dcfce7; color: #166534; }} .warn {{ background: #fef9c3; color: #854d0e; }} .bad {{ background: #fee2e2; color: #991b1b; }}
  table {{ border-collapse: collapse; width: 100%; }} th, td {{ border: 1px solid #ddd; padding: .5rem; text-align: left; font-size: .92rem; vertical-align: top; }}
  th {{ background: #f3f4f6; }} code {{ background: #f3f4f6; padding: .1rem .3rem; border-radius: .25rem; }}
  .muted {{ color: #666; font-size: .9rem; }} .stats {{ display: flex; flex-wrap: wrap; gap: 1rem; }}
  .stat {{ background: #f9fafb; border: 1px solid #e5e7eb; border-radius: .5rem; padding: .6rem .9rem; }}
  .stat b {{ display: block; font-size: 1.15rem; }} .stat span {{ color: #666; font-size: .85rem; }}
</style>
</head>
<body>
<h1>Sentinel research memo — {esc(token['name'])} ({esc(token['symbol'])})</h1>
<p><span class="score {verdict_class(sc['verdict'])}">{sc['score']:.0f}/100 — {esc(sc['verdict'])}</span></p>
<div class="stats">
  <div class="stat"><b>{_fmt_usd(market.get('current_price'))}</b><span>price ({_fmt_pct(market.get('price_change_percentage_24h'))} / 24h)</span></div>
  <div class="stat"><b>{_fmt_usd(market.get('market_cap'))}</b><span>market cap (rank #{memo['detail'].get('market_cap_rank') or 'n/a'})</span></div>
  <div class="stat"><b>{_fmt_usd(market.get('total_volume'))}</b><span>24h volume</span></div>
  <div class="stat"><b>{_fmt_usd(market.get('fully_diluted_valuation'))}</b><span>fully diluted valuation</span></div>
</div>
<h2>Price — last 30 days</h2>
{_sparkline_svg(prices)}
<h2>Signals</h2>
<table><tr><th>Signal</th><th>Points</th><th>Direction</th><th>What the data says</th><th>Source</th></tr>{rows}</table>
{anomalies_html}
<h2>Onchain verification (Solana RPC)</h2>
<ul>{onchain_html}</ul>
{pools_html}
<h2>Sources</h2>
<ul>{sources}</ul>
<p><a href="{esc(meta['coingecko_coin_url'])}">CoinGecko coin page</a></p>
<p class="muted">{esc(ATTRIBUTION)}. Generated {esc(meta['generated_at_utc'])} UTC in {meta['duration_s']}s ({meta['coingecko_calls']} CoinGecko calls).</p>
<p class="muted">{esc(DISCLAIMER)}</p>
</body>
</html>
"""


def render_brief_markdown(brief: dict) -> str:
    lines = [
        f"# Sentinel daily brief — {brief['generated_at_utc'][:10]}",
        "",
        f"Generated {brief['generated_at_utc']} UTC. {ATTRIBUTION}.",
        "",
    ]
    for item in brief["items"]:
        entry, memo, err = item["entry"], item["memo"], item["error"]
        label = entry.get("label") or entry.get("mint") or entry.get("id") or entry.get("query")
        if err or not memo:
            lines.append(f"## {label}")
            lines.append("")
            lines.append(f"- Check failed: {err}")
            lines.append("")
            continue
        sc = memo["scorecard"]
        market = memo["market"] or {}
        lines.append(f"## {memo['token']['name']} ({memo['token']['symbol']}) — {sc['score']:.0f}/100 {sc['verdict']}")
        lines.append("")
        lines.append(f"- Price {_fmt_usd(market.get('current_price'))} "
                     f"({_fmt_pct(market.get('price_change_percentage_24h'))} / 24h)")
        for a in memo["anomalies"]:
            lines.append(f"- **{a['severity'].upper()} anomaly:** {a['message']}")
        worst = sorted(memo["scorecard"]["signals"], key=lambda s: s["points"] - s["max_points"])[:2]
        for s in worst:
            lines.append(f"- {s['name']}: {s['detail']}")
        lines.append("")
    lines.append(f"_{DISCLAIMER}_")
    lines.append("")
    return "\n".join(lines)
