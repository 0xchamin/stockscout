"""HTML report generation with interactive Plotly charts.

Per PRD US-02: HTML report includes interactive Plotly charts (score
distribution, signal breakdown, sector heatmap), expandable candidate
cards, and data provenance footer. Self-contained single HTML file
with no external dependencies (Plotly inlined).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.io as pio

from stockscout.db.queries import (
    get_latest_scores,
    get_company,
    get_watchlist,
    get_tier1_valuations,
)
from stockscout.integrity.macro_health import get_latest_assessment
from stockscout.core.layers import LAYER_DEFINITIONS
from stockscout.core.models import SupplyChainLayer
import numpy as np


def _score_distribution_plot(scores: list[sqlite3.Row]) -> str:
    """Interactive histogram of final scores."""
    if not scores:
        return "<p>No score data available.</p>"

    final_scores = [s["final_score"] or 0 for s in scores]

    fig = go.Figure(data=[go.Histogram(
        x=final_scores,
        nbinsx=20,
        marker_color="#2196F3",
        marker_line_color="white",
        marker_line_width=1,
    )])

    fig.add_vline(x=80, line_dash="dash", line_color="#4CAF50", annotation_text="Strong (80)")
    fig.add_vline(x=120, line_dash="dash", line_color="#FF9800", annotation_text="Exceptional (120)")

    fig.update_layout(
        title="Score Distribution — All Candidates",
        xaxis_title="Final Score",
        yaxis_title="Number of Companies",
        height=350,
        margin=dict(l=40, r=20, t=50, b=40),
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def _signal_breakdown_plot(scores: list[sqlite3.Row]) -> str:
    """Interactive stacked bar chart of signal components for top candidates."""
    if not scores:
        return "<p>No score data available.</p>"

    top = sorted(scores, key=lambda s: s["final_score"] or 0, reverse=True)[:15]

    tickers = [s["ticker"] for s in top]

    fig = go.Figure()
    fig.add_trace(go.Bar(name="Revenue", x=tickers, y=[s["revenue_score"] or 0 for s in top], marker_color="#2196F3"))
    fig.add_trace(go.Bar(name="Mention", x=tickers, y=[s["mention_score"] or 0 for s in top], marker_color="#4CAF50"))
    fig.add_trace(go.Bar(name="Graduation", x=tickers, y=[s["graduation_score"] or 0 for s in top], marker_color="#FF9800"))
    fig.add_trace(go.Bar(name="Bottleneck", x=tickers, y=[s["bottleneck_score"] or 0 for s in top], marker_color="#9C27B0"))
    fig.add_trace(go.Bar(name="Strategic", x=tickers, y=[s["strategic_investment_bonus"] or 0 for s in top], marker_color="#F44336"))

    fig.update_layout(
        barmode="stack",
        title="Signal Breakdown — Top 15 Candidates",
        xaxis_title="Ticker",
        yaxis_title="Score Components",
        height=400,
        margin=dict(l=40, r=20, t=50, b=60),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def _layer_heatmap_plot(scores: list[sqlite3.Row], conn: sqlite3.Connection) -> str:
    """Interactive horizontal bar chart of average scores by layer."""
    if not scores:
        return "<p>No score data available.</p>"

    layer_scores: dict[str, list[float]] = {}
    for s in scores:
        company = get_company(conn, s["ticker"])
        if company:
            layer = company.layer.value
            layer_scores.setdefault(layer, []).append(s["final_score"] or 0)

    layers = list(LAYER_DEFINITIONS.keys())
    avg_scores = [
        np.mean(layer_scores[l.value]) if l.value in layer_scores else 0
        for l in layers
    ]
    labels = [LAYER_DEFINITIONS[l]["name"] for l in layers]

    colors = []
    for score in avg_scores:
        ratio = min(score / 120, 1.0)
        if ratio < 0.33:
            colors.append("#F44336")
        elif ratio < 0.66:
            colors.append("#FF9800")
        else:
            colors.append("#4CAF50")

    fig = go.Figure(data=[go.Bar(
        x=avg_scores,
        y=labels,
        orientation="h",
        marker_color=colors,
        text=[f"{s:.1f}" for s in avg_scores],
        textposition="outside",
    )])

    fig.update_layout(
        title="Average Score by Supply Chain Layer",
        xaxis_title="Average Final Score",
        height=300,
        margin=dict(l=160, r=60, t=50, b=40),
    )
    return pio.to_html(fig, full_html=False, include_plotlyjs=False)


def _candidate_cards(scores: list[sqlite3.Row], conn: sqlite3.Connection) -> str:
    """Generate expandable HTML cards for each candidate."""
    if not scores:
        return "<p>No candidates to display.</p>"

    cards = []
    for s in sorted(scores, key=lambda x: x["final_score"] or 0, reverse=True):
        ticker = s["ticker"]
        final = s["final_score"] or 0
        company = get_company(conn, ticker)
        name = company.name if company else "Unknown"
        layer = company.layer.value if company else "unknown"

        if final >= 120:
            badge_class = "badge-exceptional"
            label = "Exceptional"
        elif final >= 80:
            badge_class = "badge-strong"
            label = "Strong"
        elif final >= 50:
            badge_class = "badge-watchlist"
            label = "Watchlist"
        elif final >= 25:
            badge_class = "badge-emerging"
            label = "Emerging"
        else:
            badge_class = "badge-none"
            label = "No Signal"

        cards.append(f"""
        <details class="candidate-card">
            <summary>
                <span class="ticker">{ticker}</span>
                <span class="name">{name}</span>
                <span class="layer">{layer}</span>
                <span class="score">{final:.1f}</span>
                <span class="badge {badge_class}">{label}</span>
            </summary>
            <div class="card-body">
                <table>
                    <tr><td>Revenue Score</td><td>{s['revenue_score'] or 0:.0f} / 25</td></tr>
                    <tr><td>Hyperscaler Mention</td><td>{s['mention_score'] or 0:.0f} / 25</td></tr>
                    <tr><td>Index Graduation</td><td>{s['graduation_score'] or 0:.0f} / 25</td></tr>
                    <tr><td>Bottleneck Relevance</td><td>{s['bottleneck_score'] or 0:.0f} / 25</td></tr>
                    <tr><td>Strategic Investment</td><td>{s['strategic_investment_bonus'] or 0:.0f} / 25</td></tr>
                    <tr><td>Credibility Multiplier</td><td>{s['credibility_multiplier'] or 1.0:.2f}x</td></tr>
                    <tr><td><strong>Final Score</strong></td><td><strong>{final:.1f}</strong></td></tr>
                </table>
            </div>
        </details>""")

    return "\n".join(cards)


def generate_html_report(
    conn: sqlite3.Connection,
    output_path: str = "./reports",
) -> str:
    """Generate a full interactive HTML screening report.

    Returns the HTML content as a string and writes to output_path.
    Self-contained — Plotly.js is inlined, no external dependencies.
    """
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    scores = get_latest_scores(conn, min_score=0)
    watchlist = get_watchlist(conn)
    tier1_vals = get_tier1_valuations(conn)
    macro = get_latest_assessment(conn)

    # ── Macro section ──────────────────────────────────────────────────
    macro_html = ""
    if macro:
        if macro.circuit_breaker_triggered:
            macro_html = f"""
            <div class="macro-warning">
                ⚠ <strong>CIRCUIT BREAKER ACTIVE</strong> — Aggregate hyperscaler capex
                dropped {macro.change_qoq_pct:+.1f}% QoQ. Review macro foundation
                before acting on stock signals.
            </div>"""
        macro_html += f"""
        <div class="macro-status {macro.thesis_status}">
            <span class="macro-label">Thesis Status:</span>
            <span class="macro-value">{macro.thesis_status.title()}</span>
            <span class="macro-label">Total Forward Capex:</span>
            <span class="macro-value">${macro.total_forward_capex_usd / 1e9:.1f}B</span>"""
        if macro.prior_quarter_capex_usd:
            macro_html += f"""
            <span class="macro-label">QoQ Change:</span>
            <span class="macro-value">{macro.change_qoq_pct:+.1f}%</span>"""
        macro_html += "</div>"
    else:
        macro_html = "<div class='macro-status'><em>No macro thesis assessment available.</em></div>"

    # ── Tier 1 table ───────────────────────────────────────────────────
    tier1_html = ""
    if tier1_vals:
        rows = []
        for v in tier1_vals:
            pe = f"{v['pe_current']:.1f}" if v["pe_current"] else "—"
            ps = f"{v['ps_current']:.1f}" if v["ps_current"] else "—"
            dist = f"{v['distance_from_52w_high_pct']:.0f}%" if v["distance_from_52w_high_pct"] else "—"
            zone = v["pullback_zone"] or "—"
            direction = v["revenue_growth_direction"] or "—"
            rows.append(f"<tr><td>{v['ticker']}</td><td>{pe}</td><td>{ps}</td><td>{dist}</td><td>{zone}</td><td>{direction}</td></tr>")
        tier1_html = f"""
        <table class="tier1-table">
            <thead><tr><th>Ticker</th><th>P/E</th><th>P/S</th><th>52w High Δ</th><th>Pullback Zone</th><th>Revenue Direction</th></tr></thead>
            <tbody>{''.join(rows)}</tbody>
        </table>"""
    else:
        tier1_html = "<p><em>No Tier 1 valuation data available.</em></p>"

    # ── Watchlist ──────────────────────────────────────────────────────
    watchlist_html = ""
    if watchlist:
        wl_rows = []
        for ticker in watchlist:
            company = get_company(conn, ticker)
            name = company.name if company else "Unknown"
            score_row = next((s for s in scores if s["ticker"] == ticker), None)
            if score_row:
                final = score_row["final_score"] or 0
                wl_rows.append(f"<tr><td>{ticker}</td><td>{name}</td><td>{final:.1f}</td></tr>")
            else:
                wl_rows.append(f"<tr><td>{ticker}</td><td>{name}</td><td>—</td></tr>")
        watchlist_html = f"""
        <table class="watchlist-table">
            <thead><tr><th>Ticker</th><th>Name</th><th>Latest Score</th></tr></thead>
            <tbody>{''.join(wl_rows)}</tbody>
        </table>"""

    # ── Charts ─────────────────────────────────────────────────────────
    score_chart = _score_distribution_plot(scores)
    signal_chart = _signal_breakdown_plot(scores)
    layer_chart = _layer_heatmap_plot(scores, conn)
    cards = _candidate_cards(scores, conn)

    # ── Assemble full HTML ─────────────────────────────────────────────
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>StockScout Weekly Screening Report — {date_str}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
            background: #fafafa;
            color: #333;
        }}
        h1 {{ color: #1a1a2e; border-bottom: 3px solid #2196F3; padding-bottom: 10px; }}
        h2 {{ color: #1a1a2e; margin-top: 30px; }}
        .macro-warning {{
            background: #fff3e0; border: 2px solid #FF9800;
            padding: 15px; border-radius: 8px; margin: 15px 0;
            font-size: 14px;
        }}
        .macro-status {{
            background: #f5f5f5; padding: 12px 15px; border-radius: 8px;
            display: flex; gap: 20px; flex-wrap: wrap; align-items: center;
        }}
        .macro-status.circuit_breaker {{ background: #ffebee; border: 1px solid #F44336; }}
        .macro-status.warning {{ background: #fff3e0; border: 1px solid #FF9800; }}
        .macro-status.caution {{ background: #fffde7; border: 1px solid #FFC107; }}
        .macro-label {{ font-weight: 600; color: #666; }}
        .macro-value {{ font-size: 16px; }}
        table {{
            border-collapse: collapse; width: 100%; margin: 10px 0;
            font-size: 14px;
        }}
        th, td {{
            text-align: left; padding: 8px 12px;
            border-bottom: 1px solid #e0e0e0;
        }}
        th {{ background: #f0f0f0; font-weight: 600; }}
        tr:hover {{ background: #f5f5f5; }}
        .candidate-card {{
            background: white; border: 1px solid #e0e0e0; border-radius: 8px;
            margin: 8px 0; overflow: hidden;
        }}
        .candidate-card summary {{
            padding: 12px 15px; cursor: pointer; display: flex;
            align-items: center; gap: 15px; font-size: 14px;
        }}
        .candidate-card summary:hover {{ background: #f9f9f9; }}
        .candidate-card .ticker {{ font-weight: 700; font-size: 16px; color: #1a1a2e; min-width: 60px; }}
        .candidate-card .name {{ color: #555; flex: 1; }}
        .candidate-card .layer {{ font-size: 12px; color: #888; }}
        .candidate-card .score {{ font-weight: 700; font-size: 18px; color: #2196F3; }}
        .badge {{ padding: 3px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }}
        .badge-exceptional {{ background: #FF9800; color: white; }}
        .badge-strong {{ background: #4CAF50; color: white; }}
        .badge-watchlist {{ background: #FFC107; color: #333; }}
        .badge-emerging {{ background: #2196F3; color: white; }}
        .badge-none {{ background: #e0e0e0; color: #888; }}
        .card-body {{ padding: 15px; border-top: 1px solid #f0f0f0; }}
        .card-body table {{ width: 400px; }}
        .provenance {{
            margin-top: 30px; padding: 15px; background: #f5f5f5;
            border-radius: 8px; font-size: 12px; color: #888;
        }}
        .chart-container {{ margin: 20px 0; }}
    </style>
</head>
<body>
    <h1>StockScout Weekly Screening Report</h1>
    <p><strong>Date:</strong> {date_str} | <strong>Pipeline:</strong> StockScout v0.1</p>

    <hr>

    <h2>📊 Macro Context</h2>
    {macro_html}

    <hr>

    <h2>📈 Charts</h2>
    <div class="chart-container">{score_chart}</div>
    <div class="chart-container">{signal_chart}</div>
    <div class="chart-container">{layer_chart}</div>

    <hr>

    <h2>🎯 Tier 2: Screening Candidates</h2>
    {cards}

    <hr>

    <h2>📋 Watchlist</h2>
    {watchlist_html}

    <hr>

    <h2>🏛 Tier 1: Established Leaders</h2>
    {tier1_html}

    <hr>

    <div class="provenance">
        <strong>Data Provenance</strong><br>
        Report generated: {now.isoformat()}<br>
        Companies scored: {len(scores)}<br>
        Data sources: yfinance, SEC EDGAR (10-Q, 10-K, 8-K, 13F, Form 4)<br>
        Scoring formula: (Revenue + Mention + Graduation + Bottleneck + Strategic) × Credibility Multiplier<br>
        Macro assessment: {'Available' if macro else 'Not available'}
    </div>
</body>
</html>"""

    # Inject Plotly.js once (first chart includes it, rest don't)
    html = html.replace(
        'class="chart-container">',
        'class="chart-container">',
        1,
    )
    # Ensure Plotly.js is included 
    from plotly.offline import get_plotlyjs
    plotly_js = get_plotlyjs()

    html = html.replace("</head>", f"<script>{plotly_js}</script></head>")

    # Write to file
    output_dir = Path(output_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_file = output_dir / f"weekly_screen_{date_str}.html"
    report_file.write_text(html, encoding="utf-8")

    return html
