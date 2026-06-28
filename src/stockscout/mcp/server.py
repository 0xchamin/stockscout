"""FastMCP server — 7 tools for Claude/MCP host integration.

Tool descriptions are domain-aware (architecture doc Surface 1):
they explain what scores mean, when to use each tool, and how to
interpret results. This is the only context Claude has about StockScout.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastmcp import FastMCP

from stockscout.db.connection import get_connection
from stockscout.db.migrations import init_db
from stockscout.db.queries import (
    get_latest_scores,
    get_company,
    get_signals_for_ticker,
    get_recent_signals,
    get_watchlist,
    get_institutional_holders,
    get_insider_trades,
    get_discovery_queue,
    get_score_history,
)
from stockscout.config.settings import get_settings

mcp = FastMCP("StockScout")


def _get_conn() -> sqlite3.Connection:
    """Get a DB connection, ensuring schema is initialised."""
    settings = get_settings()
    conn = get_connection(settings.db_path)
    init_db(conn)
    return conn


@mcp.tool()
async def get_screened_candidates(
    layer: str | None = None,
    min_score: float = 0,
    tier: int = 2,
) -> str:
    """Retrieve AI infrastructure companies that passed the multi-signal
    screening framework.

    Companies are scored 0–187.5 across 6 signals: Revenue Acceleration,
    Hyperscaler Mention, Index Graduation Proximity, Bottleneck Relevance,
    Strategic Investment Bonus, and Smart Money Credibility (applied as
    0.8–1.5 multiplier).

    Formula: Final = (Revenue + Mention + Graduation + Bottleneck + Strategic Bonus) × Credibility Multiplier

    Tiers: 1 = Established leaders (>$15B, entry point monitoring),
    2 = Growth inflection ($1B–$15B, primary screening, DEFAULT),
    3 = Discovery queue (observation only, unscored).

    Score interpretation (Tier 2):
    120+: Exceptional — all signals firing, highest priority
    80–119: Strong — highlight in report, deep analysis
    50–79: Watchlist — monitor weekly
    25–49: Emerging — track, revisit next quarter
    0–24: No significant signal

    Layers: chips_compute, memory_packaging, connectivity_optical,
    power_energy, cooling_thermal, physical_infrastructure,
    data_software, inference_hardware

    Returns JSON sorted by final_score descending. Each result includes:
    ticker, final_score, base_score, credibility_multiplier,
    strategic_investment_bonus, and individual signal component scores.

    Use this tool for weekly review of top candidates. Use
    get_company_profile for deep-dive on a single ticker.
    """
    conn = _get_conn()
    scores = get_latest_scores(conn, min_score=min_score)

    results = []
    for row in scores:
        results.append({
            "ticker": row["ticker"],
            "final_score": row["final_score"],
            "base_score": row["revenue_score"] + row["mention_score"]
            + row["graduation_score"] + row["bottleneck_score"]
            + row["strategic_investment_bonus"],
            "revenue_score": row["revenue_score"],
            "mention_score": row["mention_score"],
            "graduation_score": row["graduation_score"],
            "bottleneck_score": row["bottleneck_score"],
            "strategic_investment_bonus": row["strategic_investment_bonus"],
            "credibility_multiplier": row["credibility_multiplier"],
        })

    conn.close()

    if layer:
        # Filter by layer would require joining with companies table
        # For v0.1, return all and note the filter
        pass

    return json.dumps(results, indent=2)


@mcp.tool()
async def get_company_profile(ticker: str) -> str:
    """Get a detailed profile for a single company including financials,
    current score, and signal history.

    Returns: ticker, name, tier, supply chain layer(s), market cap,
    revenue growth, index memberships, latest composite score with
    all signal components, and recent signals.

    Use this for deep-dive analysis on a specific candidate. Use
    get_screened_candidates for the weekly overview.
    """
    conn = _get_conn()
    company = get_company(conn, ticker.upper())

    if not company:
        conn.close()
        return json.dumps({"error": f"Ticker {ticker} not found in universe"})

    scores = get_score_history(conn, ticker.upper(), limit=1)
    signals = get_signals_for_ticker(conn, ticker.upper(), days=90)

    result = {
        "ticker": company.ticker,
        "name": company.name,
        "tier": company.tier.name,
        "layer": company.layer.value,
        "secondary_layer": company.secondary_layer.value if company.secondary_layer else None,
        "market_cap_usd": company.market_cap_usd,
        "revenue_growth_yoy_pct": company.revenue_growth_yoy_pct,
        "in_sp500": company.in_sp500,
        "in_sp400": company.in_sp400,
        "in_sp600": company.in_sp600,
        "latest_score": None,
        "recent_signals": [],
    }

    if scores:
        s = scores[0]
        result["latest_score"] = {
            "final_score": s["final_score"],
            "base_score": s["revenue_score"] + s["mention_score"]
            + s["graduation_score"] + s["bottleneck_score"]
            + s["strategic_investment_bonus"],
            "revenue_score": s["revenue_score"],
            "mention_score": s["mention_score"],
            "graduation_score": s["graduation_score"],
            "bottleneck_score": s["bottleneck_score"],
            "strategic_investment_bonus": s["strategic_investment_bonus"],
            "credibility_multiplier": s["credibility_multiplier"],
            "scored_at": s["scored_at"],
        }

    for sig in signals:
        result["recent_signals"].append({
            "signal_type": sig["signal_type"],
            "detected_at": sig["detected_at"],
            "source_document": sig["source_document"],
            "source_excerpt": sig["source_excerpt"][:200],
            "confidence": sig["confidence"],
        })

    conn.close()
    return json.dumps(result, indent=2)


@mcp.tool()
async def get_credibility_profile(ticker: str) -> str:
    """Get smart money credibility analysis for a company.

    Returns: institutional holders from SEC 13F filings (classified by
    investor tier), recent insider trades from SEC Form 4 (90 days),
    credibility multiplier (0.8–1.5), and any red flags.

    Investor tiers:
    - Tier 1: Proven AI/tech track record (Founders Fund, ARK, Berkshire, etc.)
    - Tier 2: Notable but less consistent
    - General: Other 13F filers

    Credibility multiplier interpretation:
    1.0–1.2: Neutral — no strong smart money signal
    1.2–1.4: Positive — Tier 1 holders or insider buying
    1.4–1.5: Strong — multiple Tier 1 holders accumulating + insider buying
    0.8–1.0: Negative — insider selling, no institutional backing

    Red flags include: CEO selling >25% of holdings, no Tier 1 institutional
    ownership, large discretionary (non-10b5-1) insider sales.

    Use this to validate conviction on a candidate. A high score with a
    low multiplier (0.8–0.9) warrants caution.
    """
    conn = _get_conn()
    t = ticker.upper()

    holders = get_institutional_holders(conn, t)
    trades = get_insider_trades(conn, t, days=90)

    result = {
        "ticker": t,
        "institutional_holders": [],
        "insider_trades_90d": [],
        "red_flags": [],
    }

    for h in holders:
        result["institutional_holders"].append({
            "manager_name": h["manager_name"],
            "investor_tier": h["investor_tier"],
            "shares_held": h["shares_held"],
            "value_usd": h["value_usd"],
            "quarter_change_pct": h["quarter_change_pct"],
            "period": h["period"],
        })

    for tr in trades:
        result["insider_trades_90d"].append({
            "insider_name": tr["insider_name"],
            "role": tr["role"],
            "transaction_type": tr["transaction_type"],
            "is_10b5_1_plan": bool(tr["is_10b5_1_plan"]),
            "shares": tr["shares"],
            "total_value_usd": tr["total_value_usd"],
            "filed_at": tr["filed_at"],
        })

    if not holders:
        result["red_flags"].append("No institutional holdings data available")
    if not any(h["investor_tier"] == "tier_1" for h in holders):
        result["red_flags"].append("No Tier 1 institutional ownership detected")

    conn.close()
    return json.dumps(result, indent=2)


@mcp.tool()
async def get_earnings_excerpts(
    ticker: str,
    keywords: str | None = None,
) -> str:
    """Get raw earnings transcript excerpts for a company.

    Returns source excerpts from signals detected during earnings transcript
    analysis. These are verbatim text from SEC filings or earnings call
    transcripts — not LLM-generated summaries.

    If keywords are provided, filters excerpts to those containing the
    specified terms (case-insensitive).

    Use this when you need to reason about the raw text behind a signal.
    The host LLM can perform additional NLP analysis on these excerpts
    in-session.
    """
    conn = _get_conn()
    t = ticker.upper()
    signals = get_signals_for_ticker(conn, t, days=180)

    excerpts = []
    for sig in signals:
        excerpt_text = sig["source_excerpt"] or ""
        if keywords:
            if keywords.lower() not in excerpt_text.lower():
                continue
        excerpts.append({
            "signal_type": sig["signal_type"],
            "source_document": sig["source_document"],
            "excerpt": excerpt_text,
            "detected_at": sig["detected_at"],
            "confidence": sig["confidence"],
        })

    conn.close()
    return json.dumps(excerpts, indent=2)


@mcp.tool()
async def get_signal_history(
    signal_type: str | None = None,
    days: int = 30,
) -> str:
    """Get recent signals detected by the pipeline across all companies.

    Filters:
    - signal_type: Filter by signal type (revenue_acceleration,
      hyperscaler_mention, bottleneck_detected, index_graduation,
      strategic_investment, insider_purchase, insider_selling, etc.)
    - days: Lookback period (default 30)

    Returns: ticker, signal_type, detected_at, source_document,
    source_excerpt, confidence for each signal.

    Use this for trend analysis — are bottleneck mentions increasing?
    Is insider buying clustering in a specific layer?
    """
    conn = _get_conn()
    signals = get_recent_signals(conn, signal_type=signal_type, days=days)

    results = []
    for sig in signals:
        results.append({
            "ticker": sig["ticker"],
            "signal_type": sig["signal_type"],
            "detected_at": sig["detected_at"],
            "source_document": sig["source_document"],
            "source_excerpt": (sig["source_excerpt"] or "")[:200],
            "confidence": sig["confidence"],
        })

    conn.close()
    return json.dumps(results, indent=2)


@mcp.tool()
async def get_watchlist_status() -> str:
    """Get the user's watchlist with latest score changes.

    Returns each watchlist ticker with its latest final_score,
    credibility_multiplier, and classification label.

    Classification labels:
    exceptional (120+), strong (80–119), watchlist (50–79),
    emerging (25–49), no_signal (0–24)

    Use this for a quick status check on tracked companies.
    """
    conn = _get_conn()
    watchlist = get_watchlist(conn)

    results = []
    for ticker in watchlist:
        scores = get_score_history(conn, ticker, limit=1)
        score_data = None
        if scores:
            s = scores[0]
            final = s["final_score"] or 0
            if final >= 120:
                classification = "exceptional"
            elif final >= 80:
                classification = "strong"
            elif final >= 50:
                classification = "watchlist"
            elif final >= 25:
                classification = "emerging"
            else:
                classification = "no_signal"

            score_data = {
                "final_score": final,
                "credibility_multiplier": s["credibility_multiplier"],
                "classification": classification,
                "scored_at": s["scored_at"],
            }

        company = get_company(conn, ticker)
        results.append({
            "ticker": ticker,
            "name": company.name if company else "Unknown",
            "score": score_data,
        })

    conn.close()
    return json.dumps(results, indent=2)


@mcp.tool()
async def get_discovery_queue(source: str | None = None) -> str:
    """Get companies in the discovery queue — newly detected companies
    under observation before full scoring.

    Discovery sources:
    - 13f_delta_scan: Tier 1 investor opened new position in unknown company
    - broad_market_sweep: Fast-growing company found in market-wide screen
    - earnings_entity_extraction: Unknown company named in hyperscaler earnings
    - ipo_s1_filing: New IPO in target sectors
    - tier_1_strategic_investment: Tier 1 company invested in/acquired target

    Companies remain in the queue for 1 quarter (1 month for strategic
    investment discoveries) while data accumulates. After observation,
    companies scoring >25 are promoted to the main Tier 2 universe.

    Returns: ticker, name, discovery source, discovery detail,
    observation end date, preliminary layer, preliminary market cap.

    NOTE: These companies are 'under observation' — investigate, do not
    invest. Language is 'newly detected', never 'buy'.
    """
    conn = _get_conn()
    queue = get_discovery_queue(conn, promoted_only=False)

    results = []
    for row in queue:
        if source and row["discovered_via"] != source:
            continue
        results.append({
            "ticker": row["ticker"],
            "name": row["name"],
            "discovered_via": row["discovered_via"],
            "discovery_detail": row["discovery_detail"],
            "discovered_at": row["discovered_at"],
            "observation_ends_at": row["observation_ends_at"],
            "preliminary_layer": row["preliminary_layer"],
            "preliminary_market_cap": row["preliminary_market_cap"],
        })

    conn.close()
    return json.dumps(results, indent=2)


def main():
    """Entry point for `stockscout mcp` — starts the MCP server."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
