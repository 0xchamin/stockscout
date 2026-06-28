"""Markdown report generation with static Matplotlib charts.

Per PRD US-02: Markdown report includes static Matplotlib charts suitable
for note-taking tools (Obsidian, Notion, GitHub). Includes macro context
header, separate Tier 1 and Tier 2 sections, and data provenance footer.
"""

from __future__ import annotations

import base64
import io
import json
import sqlite3
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend for server-side generation
import matplotlib.pyplot as plt
import numpy as np

from stockscout.db.queries import (
    get_latest_scores,
    get_company,
    get_watchlist,
    get_tier1_valuations,
    get_latest_macro_health,
)
from stockscout.integrity.macro_health import get_latest_assessment, format_macro_report
from stockscout.core.layers import LAYER_DEFINITIONS
from stockscout.core.models import SupplyChainLayer


def _chart_to_base64(fig: plt.Figure) -> str:
    """Convert a Matplotlib figure to a base64-encoded PNG string."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    buf.seek(0)
    img_str = base64.b64encode(buf.read()).decode()
    plt.close(fig)
    return img_str


def _score_distribution_chart(scores: list[sqlite3.Row]) -> str:
    """Generate a histogram of final scores across all candidates."""
    if not scores:
        return ""

    final_scores = [s["final_score"] or 0 for s in scores]

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.hist(final_scores, bins=20, color="#2196F3", edgecolor="white", alpha=0.8)
    ax.axvline(x=80, color="#4CAF50", linestyle="--", label="Strong (80)")
    ax.axvline(x=120, color="#FF9800", linestyle="--", label="Exceptional (120)")
    ax.set_xlabel("Final Score")
    ax.set_ylabel("Number of Companies")
    ax.set_title("Score Distribution — All Candidates")
    ax.legend()
    return f"![Score Distribution](data:image/png;base64,{_chart_to_base64(fig)})"


def _signal_breakdown_chart(scores: list[sqlite3.Row]) -> str:
    """Generate a stacked bar chart of signal components for top candidates."""
    if not scores:
        return ""

    # Top 15 candidates by final score
    top = sorted(scores, key=lambda s: s["final_score"] or 0, reverse=True)[:15]

    tickers = [s["ticker"] for s in top]
    revenue = [s["revenue_score"] or 0 for s in top]
    mention = [s["mention_score"] or 0 for s in top]
    graduation = [s["graduation_score"] or 0 for s in top]
    bottleneck = [s["bottleneck_score"] or 0 for s in top]
    strategic = [s["strategic_investment_bonus"] or 0 for s in top]

    fig, ax = plt.subplots(figsize=(12, 5))
    x = np.arange(len(tickers))
    width = 0.6

    ax.bar(x, revenue, width, label="Revenue", color="#2196F3")
    ax.bar(x, mention, width, bottom=revenue, label="Mention", color="#4CAF50")
    ax.bar(x, graduation, width,
           bottom=[r + m for r, m in zip(revenue, mention)],
           label="Graduation", color="#FF9800")
    ax.bar(x, bottleneck, width,
           bottom=[r + m + g for r, m, g in zip(revenue, mention, graduation)],
           label="Bottleneck", color="#9C27B0")
    ax.bar(x, strategic, width,
           bottom=[r + m + g + b for r, m, g, b in zip(revenue, mention, graduation, bottleneck)],
           label="Strategic", color="#F44336")

    ax.set_xlabel("Ticker")
    ax.set_ylabel("Score Components")
    ax.set_title("Signal Breakdown — Top 15 Candidates")
    ax.set_xticks(x)
    ax.set_xticklabels(tickers, rotation=45, ha="right")
    ax.legend(loc="upper right", fontsize=8)
    return f"![Signal Breakdown](data:image/png;base64,{_chart_to_base64(fig)})"


def _layer_heatmap_chart(scores: list[sqlite3.Row], conn: sqlite3.Connection) -> str:
    """Generate a heatmap of average scores by supply chain layer."""
    if not scores:
        return ""

    layer_scores: dict[str, list[float]] = {}
    for s in scores:
        company = get_company(conn, s["ticker"])
        if company:
            layer = company.layer.value
            layer_scores.setdefault(layer, []).append(s["final_score"] or 0)

    if not layer_scores:
        return ""

    layers = list(LAYER_DEFINITIONS.keys())
    avg_scores = [
        np.mean(layer_scores[l.value]) if l.value in layer_scores else 0
        for l in layers
    ]
    labels = [LAYER_DEFINITIONS[l]["name"] for l in layers]

    fig, ax = plt.subplots(figsize=(10, 3))
    colors = plt.cm.RdYlGn([min(s / 120, 1.0) for s in avg_scores])
    ax.barh(range(len(labels)), avg_scores, color=colors)
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_xlabel("Average Final Score")
    ax.set_title("Average Score by Supply Chain Layer")
    return f"![Layer Heatmap](data:image/png;base64,{_chart_to_base64(fig)})"


def _classification_label(score: float) -> str:
    """Map a final score to its classification label."""
    if score >= 120:
        return "🔴 Exceptional"
    elif score >= 80:
        return "🟢 Strong"
    elif score >= 50:
        return "🟡 Watchlist"
    elif score >= 25:
        return "🔵 Emerging"
    return "⚪ No Signal"


def generate_markdown_report(
    conn: sqlite3.Connection,
    output_path: str = "./reports",
) -> str:
    """Generate a full Markdown screening report.

    Returns the report content as a string and writes to output_path.
    """
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    scores = get_latest_scores(conn, min_score=0)
    watchlist = get_watchlist(conn)
    tier1_vals = get_tier1_valuations(conn)
    macro = get_latest_assessment(conn)

    # ── Header ─────────────────────────────────────────────────────────
    lines = [
        f"# StockScout Weekly Screening Report",
        f"",
        f"**Date:** {date_str}",
        f"**Pipeline:** StockScout v0.1",
        f"",
    ]

    # ── Macro Context ──────────────────────────────────────────────────
    lines.append("---")
    lines.append("")
    lines.append("## Macro Context")
    lines.append("")
    if macro:
        if macro.circuit_breaker_triggered:
            lines.append("> ⚠ **CIRCUIT BREAKER ACTIVE** — Aggregate hyperscaler capex "
                        f"dropped {macro.change_qoq_pct:+.1f}% QoQ")
            lines.append("> Review macro foundation before acting on stock signals.")
            lines.append("")
        lines.append(f"- **Thesis Status:** {macro.thesis_status.title()}")
        lines.append(f"- **Total Forward Capex:** ${macro.total_forward_capex_usd / 1e9:.1f}B")
        if macro.prior_quarter_capex_usd:
            lines.append(f"- **QoQ Change:** {macro.change_qoq_pct:+.1f}%")
    else:
        lines.append("_No macro thesis assessment available. Run pipeline first._")
    lines.append("")

    # ── Charts ─────────────────────────────────────────────────────────
    lines.append("---")
    lines.append("")
    lines.append("## Charts")
    lines.append("")
    score_chart = _score_distribution_chart(scores)
    if score_chart:
        lines.append(score_chart)
        lines.append("")
    signal_chart = _signal_breakdown_chart(scores)
    if signal_chart:
        lines.append(signal_chart)
        lines.append("")
    layer_chart = _layer_heatmap_chart(scores, conn)
    if layer_chart:
        lines.append(layer_chart)
        lines.append("")

    # ── Tier 2: Screening Candidates ───────────────────────────────────
    lines.append("---")
    lines.append("")
    lines.append("## Tier 2: Screening Candidates")
    lines.append("")
    if scores:
        lines.append("| Ticker | Final Score | Revenue | Mention | Graduation | Bottleneck | Strategic | Multiplier | Classification |")
        lines.append("|--------|-------------|---------|---------|------------|------------|-----------|------------|----------------|")
        for s in sorted(scores, key=lambda x: x["final_score"] or 0, reverse=True):
            final = s["final_score"] or 0
            company = get_company(conn, s["ticker"])
            name = company.name if company else ""
            lines.append(
                f"| {s['ticker']} | {final:.1f} | {s['revenue_score'] or 0:.0f} | "
                f"{s['mention_score'] or 0:.0f} | {s['graduation_score'] or 0:.0f} | "
                f"{s['bottleneck_score'] or 0:.0f} | {s['strategic_investment_bonus'] or 0:.0f} | "
                f"{s['credibility_multiplier'] or 1.0:.2f}x | {_classification_label(final)} |"
            )
    else:
        lines.append("_No candidates scored in this run._")
    lines.append("")

    # ── Watchlist ──────────────────────────────────────────────────────
    if watchlist:
        lines.append("### Watchlist")
        lines.append("")
        lines.append("| Ticker | Latest Score | Classification |")
        lines.append("|--------|-------------|----------------|")
        for ticker in watchlist:
            company = get_company(conn, ticker)
            name = company.name if company else ""
            # Find score from scores list
            score_row = next((s for s in scores if s["ticker"] == ticker), None)
            if score_row:
                final = score_row["final_score"] or 0
                lines.append(f"| {ticker} ({name}) | {final:.1f} | {_classification_label(final)} |")
            else:
                lines.append(f"| {ticker} ({name}) | — | Not scored |")
        lines.append("")

    # ── Tier 1: Established Leaders ────────────────────────────────────
    lines.append("---")
    lines.append("")
    lines.append("## Tier 1: Established Leaders")
    lines.append("")
    if tier1_vals:
        lines.append("| Ticker | P/E | P/S | 52w High Δ | Pullback Zone | Revenue Direction |")
        lines.append("|--------|-----|-----|------------|---------------|-------------------|")
        for v in tier1_vals:
            pe = f"{v['pe_current']:.1f}" if v["pe_current"] else "—"
            ps = f"{v['ps_current']:.1f}" if v["ps_current"] else "—"
            dist = f"{v['distance_from_52w_high_pct']:.0f}%" if v["distance_from_52w_high_pct"] else "—"
            zone = v["pullback_zone"] or "—"
            direction = v["revenue_growth_direction"] or "—"
            lines.append(f"| {v['ticker']} | {pe} | {ps} | {dist} | {zone} | {direction} |")
    else:
        lines.append("_No Tier 1 valuation data available._")
    lines.append("")

    # ── Data Provenance ────────────────────────────────────────────────
    lines.append("---")
    lines.append("")
    lines.append("## Data Provenance")
    lines.append("")
    lines.append(f"- **Report generated:** {now.isoformat()}")
    lines.append(f"- **Companies scored:** {len(scores)}")
    lines.append(f"- **Data sources:** yfinance, SEC EDGAR (10-Q, 10-K, 8-K, 13F, Form 4)")
    lines.append(f"- **Scoring formula:** (Revenue + Mention + Graduation + Bottleneck + Strategic) × Credibility Multiplier")
    lines.append(f"- **Macro assessment:** {'Available' if macro else 'Not available'}")
    lines.append("")

    report_content = "\n".join(lines)

    # Write to file
    output_dir = Path(output_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_file = output_dir / f"weekly_screen_{date_str}.md"
    report_file.write_text(report_content, encoding="utf-8")

    return report_content
