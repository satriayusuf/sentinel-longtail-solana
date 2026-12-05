#!/usr/bin/env python3
"""Generate the README screenshots from LIVE data.

Renders, for each token in TOKENS:
  1. <slug>-price-chart.png — 30d price line + 7d moving average
     (matplotlib, real /coins/{id}/market_chart prices).
  2. <slug>-scorecard.png — horizontal bars of the five signal scores.
  3. <slug>-memo.png — the memo's headline as a terminal-style image (PIL).

Also saves the raw memo JSON next to the screenshots' source data
(examples/<slug>.json) so anyone can audit the numbers in the images.

Run:  python scripts/make_screenshots.py [--tokens BONK,PONKE]
Requires matplotlib + Pillow (dev-only; the agent itself needs neither).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

from sentinel.coingecko import CoinGeckoClient
from sentinel.report import _fmt_usd
from sentinel.research import research_token
from sentinel.solana_rpc import SolanaRpc

ROOT = Path(__file__).resolve().parent.parent


def _mono_font_path() -> str:
    for name in ("DejaVu Sans Mono", "DejaVuSansMono"):
        try:
            return font_manager.findfont(name, fallback_to_default=False)
        except Exception:
            continue
    return font_manager.findfont("DejaVu Sans", fallback_to_default=True)


def price_chart(memo: dict, out: Path) -> None:
    prices = memo["history"].get("prices", [])
    if len(prices) < 2:
        print(f"skip chart for {memo['token']['id']}: no history")
        return
    xs = [datetime.fromtimestamp(p[0] / 1000, tz=timezone.utc) for p in prices]
    ys = [p[1] for p in prices]
    window = 7 * 24
    sma = [
        sum(ys[max(0, i - window + 1):i + 1]) / len(ys[max(0, i - window + 1):i + 1])
        for i in range(len(ys))
    ]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.plot(xs, ys, linewidth=1.6, label="price (USD)")
    ax.plot(xs, sma, linewidth=1.2, linestyle="--", label="7d moving average")
    ax.set_title(
        f"{memo['token']['name']} ({memo['token']['symbol']}) — 30d price  •  "
        f"score {memo['scorecard']['score']:.0f}/100 {memo['scorecard']['verdict']}"
    )
    ax.set_ylabel("USD")
    ax.grid(alpha=0.25)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"wrote {out}")


def scorecard_chart(memo: dict, out: Path) -> None:
    signals = memo["scorecard"]["signals"]
    names = [s["name"] for s in signals]
    pts = [s["points"] for s in signals]
    maxs = [s["max_points"] for s in signals]
    colors = ["#16a34a" if p / m >= 0.6 else ("#ca8a04" if p / m >= 0.35 else "#dc2626")
              for p, m in zip(pts, maxs)]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    y = range(len(names))
    ax.barh(list(y), maxs, color="#e5e7eb")
    ax.barh(list(y), pts, color=colors)
    ax.set_yticks(list(y))
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    for i, (p, m) in enumerate(zip(pts, maxs)):
        ax.text(p + 0.4, i, f"{p:.1f}/{m:.0f}", va="center", fontsize=10)
    ax.set_xlim(0, max(maxs) + 6)
    ax.set_xlabel("points")
    ax.set_title(
        f"{memo['token']['name']} — signal scorecard  •  "
        f"{memo['scorecard']['score']:.0f}/100 {memo['scorecard']['verdict']}"
    )
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"wrote {out}")


def memo_image(memo: dict, out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    token = memo["token"]
    market = memo["market"] or {}
    sc = memo["scorecard"]
    lines = [
        f"$ python main.py research {token['symbol']}",
        "",
        f"# Sentinel research memo — {token['name']} ({token['symbol']})",
        "",
        f"Score: {sc['score']:.0f}/100 — {sc['verdict']}",
        f"Price: {_fmt_usd(market.get('current_price'))} "
        f"({market.get('price_change_percentage_24h'):+.1f}% / 24h)",
        f"Market cap: ${market.get('market_cap'):,.0f} "
        f"(rank #{memo['detail'].get('market_cap_rank') or 'n/a'})",
        "",
    ]
    for s in sc["signals"]:
        arrow = {"bullish": "▲", "bearish": "▼", "neutral": "●"}[s["direction"]]
        lines.append(f"{arrow} {s['name']:<24} {s['points']:>5.1f}/{s['max_points']:.0f}")
    lines += ["", "Market data powered by CoinGecko."]
    font = ImageFont.truetype(_mono_font_path(), 20)
    pad = 24
    widths = [font.getbbox(line)[2] for line in lines]
    height = len(lines) * 30 + pad * 2
    img = Image.new("RGB", (max(widths) + pad * 2, height), (17, 24, 39))
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        color = (74, 222, 128) if i == 0 else (226, 232, 240)
        if line.startswith("Score:"):
            color = (250, 204, 21)
        draw.text((pad, pad + i * 30), line, font=font, fill=color)
    img.save(out)
    print(f"wrote {out}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokens", default="BONK,PONKE")
    args = parser.parse_args()
    cg, rpc = CoinGeckoClient(), SolanaRpc()
    shots = ROOT / "screenshots"
    examples = ROOT / "examples"
    shots.mkdir(exist_ok=True)
    examples.mkdir(exist_ok=True)
    for query in [t.strip() for t in args.tokens.split(",") if t.strip()]:
        memo = research_token(cg, rpc, query, history_days=30)
        slug = memo["token"]["id"]
        (examples / f"{slug}.json").write_text(json.dumps(memo, indent=2))
        price_chart(memo, shots / f"{slug}-price-chart.png")
        scorecard_chart(memo, shots / f"{slug}-scorecard.png")
        memo_image(memo, shots / f"{slug}-memo.png")
    print("done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
