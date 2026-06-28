"""Typed query functions for StockScout SQLite database.

All writes use upsert (INSERT OR REPLACE) to support pipeline idempotency.
All reads return Row objects that can be converted to Pydantic models.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Any

from stockscout.core.models import (
    CompanyProfile,
    CompanyTier,
    CompositeScore,
    CredibilityProfile,
    DataReconciliation,
    DiscoveryCandidate,
    EarningsEvent,
    InstitutionalHolder,
    InsiderTrade,
    MacroThesisHealth,
    Signal,
    SignalType,
    StrategicInvestment,
    SupplyChainLayer,
    Tier1Valuation,
)


# ── Helpers ────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().isoformat()


def _uuid() -> str:
    return str(uuid.uuid4())


# ── Companies ──────────────────────────────────────────────────────────

def upsert_company(conn: sqlite3.Connection, profile: CompanyProfile) -> None:
    """Insert or update a company profile."""
    conn.execute(
        """
        INSERT OR REPLACE INTO companies (
            ticker, name, tier, layer, secondary_layer, sector,
            market_cap_usd, reporting_currency, in_sp500, in_sp400,
            in_sp600, last_updated
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            profile.ticker, profile.name, profile.tier.value,
            profile.layer.value,
            profile.secondary_layer.value if profile.secondary_layer else None,
            profile.sector, profile.market_cap_usd,
            profile.reporting_currency, profile.in_sp500,
            profile.in_sp400, profile.in_sp600, _now(),
        ),
    )
    conn.commit()


def get_company(conn: sqlite3.Connection, ticker: str) -> CompanyProfile | None:
    """Fetch a single company by ticker."""
    row = conn.execute(
        "SELECT * FROM companies WHERE ticker = ?", (ticker,)
    ).fetchone()
    if not row:
        return None
    return _row_to_company(row)


def get_all_companies(conn: sqlite3.Connection) -> list[CompanyProfile]:
    """Fetch all companies in the universe."""
    rows = conn.execute("SELECT * FROM companies").fetchall()
    return [_row_to_company(r) for r in rows]


def get_companies_by_tier(
    conn: sqlite3.Connection, tier: CompanyTier
) -> list[CompanyProfile]:
    """Fetch all companies in a specific tier."""
    rows = conn.execute(
        "SELECT * FROM companies WHERE tier = ?", (tier.value,)
    ).fetchall()
    return [_row_to_company(r) for r in rows]


def _row_to_company(row: sqlite3.Row) -> CompanyProfile:
    return CompanyProfile(
        ticker=row["ticker"],
        name=row["name"],
        tier=CompanyTier(row["tier"]),
        layer=SupplyChainLayer(row["layer"]),
        secondary_layer=SupplyChainLayer(row["secondary_layer"])
        if row["secondary_layer"]
        else None,
        sector=row["sector"],
        market_cap_usd=row["market_cap_usd"],
        revenue_ttm_usd=0,  # Not stored on companies table; fetch from financials
        revenue_growth_yoy_pct=0,  # Same — populated from latest financial snapshot
        reporting_currency=row["reporting_currency"],
        in_sp500=bool(row["in_sp500"]),
        in_sp400=bool(row["in_sp400"]),
        in_sp600=bool(row["in_sp600"]),
        last_updated=datetime.fromisoformat(row["last_updated"]),
    )


# ── Financials ─────────────────────────────────────────────────────────

def upsert_financial(
    conn: sqlite3.Connection,
    ticker: str,
    period: str,
    source: str,
    revenue_usd: float,
    revenue_growth_yoy_pct: float,
    gross_margin_pct: float | None = None,
    market_cap_usd: float | None = None,
    pe_ratio: float | None = None,
    ps_ratio: float | None = None,
) -> None:
    """Insert or update a financial snapshot (upsert on ticker+period+source)."""
    conn.execute(
        """
        INSERT OR REPLACE INTO financials (
            ticker, period, source, revenue_usd, revenue_growth_yoy_pct,
            gross_margin_pct, market_cap_usd, pe_ratio, ps_ratio, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticker, period, source, revenue_usd, revenue_growth_yoy_pct,
            gross_margin_pct, market_cap_usd, pe_ratio, ps_ratio, _now(),
        ),
    )
    conn.commit()


def get_latest_financial(
    conn: sqlite3.Connection, ticker: str
) -> sqlite3.Row | None:
    """Get the most recent financial snapshot for a ticker."""
    return conn.execute(
        """
        SELECT * FROM financials
        WHERE ticker = ?
        ORDER BY period DESC, fetched_at DESC
        LIMIT 1
        """,
        (ticker,),
    ).fetchone()


def get_financial_history(
    conn: sqlite3.Connection, ticker: str, limit: int = 8
) -> list[sqlite3.Row]:
    """Get financial snapshots for a ticker, most recent first."""
    return conn.execute(
        """
        SELECT * FROM financials
        WHERE ticker = ?
        ORDER BY period DESC, fetched_at DESC
        LIMIT ?
        """,
        (ticker, limit),
    ).fetchall()


# ── Signals ────────────────────────────────────────────────────────────

def insert_signal(
    conn: sqlite3.Connection,
    signal: Signal,
    prompt_version: str | None = None,
) -> str:
    """Insert a signal. Deduplicates on (ticker, signal_type, source_document, period)."""
    signal_id = _uuid()
    conn.execute(
        """
        INSERT OR REPLACE INTO signals (
            id, signal_type, ticker, detected_at, source_document,
            source_excerpt, confidence, metadata_json, prompt_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            signal_id, signal.signal_type.value, signal.ticker,
            signal.detected_at.isoformat(), signal.source_document,
            signal.source_excerpt, signal.confidence,
            json.dumps(signal.metadata), prompt_version,
        ),
    )
    conn.commit()
    return signal_id


def get_signals_for_ticker(
    conn: sqlite3.Connection, ticker: str, days: int = 30
) -> list[sqlite3.Row]:
    """Get recent signals for a ticker."""
    return conn.execute(
        """
        SELECT * FROM signals
        WHERE ticker = ?
        AND detected_at >= datetime('now', ?)
        ORDER BY detected_at DESC
        """,
        (ticker, f"-{days} days"),
    ).fetchall()


def get_recent_signals(
    conn: sqlite3.Connection, signal_type: str | None = None, days: int = 30
) -> list[sqlite3.Row]:
    """Get recent signals, optionally filtered by type."""
    if signal_type:
        return conn.execute(
            """
            SELECT * FROM signals
            WHERE signal_type = ?
            AND detected_at >= datetime('now', ?)
            ORDER BY detected_at DESC
            """,
            (signal_type, f"-{days} days"),
        ).fetchall()
    return conn.execute(
        """
        SELECT * FROM signals
        WHERE detected_at >= datetime('now', ?)
        ORDER BY detected_at DESC
        """,
        (f"-{days} days",),
    ).fetchall()


# ── Scores ─────────────────────────────────────────────────────────────

def upsert_score(
    conn: sqlite3.Connection, run_id: str, score: CompositeScore
) -> None:
    """Upsert a composite score (dedup on run_id + ticker)."""
    conn.execute(
        """
        INSERT OR REPLACE INTO scores (
            run_id, ticker, revenue_score, mention_score,
            graduation_score, bottleneck_score,
            strategic_investment_bonus, credibility_multiplier,
            final_score, scored_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id, score.ticker,
            score.revenue_acceleration, score.hyperscaler_mention,
            score.index_graduation, score.bottleneck_relevance,
            score.strategic_investment_bonus, score.credibility_multiplier,
            score.final_score, score.scored_at.isoformat(),
        ),
    )
    conn.commit()


def get_latest_scores(
    conn: sqlite3.Connection, min_score: float = 0
) -> list[sqlite3.Row]:
    """Get the most recent scores for all tickers, above min_score."""
    return conn.execute(
        """
        SELECT s.* FROM scores s
        INNER JOIN (
            SELECT ticker, MAX(scored_at) as max_date
            FROM scores
            GROUP BY ticker
        ) latest ON s.ticker = latest.ticker AND s.scored_at = latest.max_date
        WHERE s.final_score >= ?
        ORDER BY s.final_score DESC
        """,
        (min_score,),
    ).fetchall()


def get_score_history(
    conn: sqlite3.Connection, ticker: str, limit: int = 10
) -> list[sqlite3.Row]:
    """Get score history for a ticker."""
    return conn.execute(
        """
        SELECT * FROM scores
        WHERE ticker = ?
        ORDER BY scored_at DESC
        LIMIT ?
        """,
        (ticker, limit),
    ).fetchall()


# ── Tier 1 Valuations ──────────────────────────────────────────────────

def upsert_tier1_valuation(
    conn: sqlite3.Connection, valuation: Tier1Valuation
) -> None:
    """Upsert a Tier 1 valuation snapshot."""
    conn.execute(
        """
        INSERT OR REPLACE INTO tier_1_valuations (
            ticker, pe_current, pe_3yr_avg, pe_percentile,
            ps_current, ps_3yr_avg, ps_percentile,
            price_current, price_52w_high,
            distance_from_52w_high_pct, pullback_zone,
            revenue_growth_direction, assessed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            valuation.ticker,
            valuation.pe_current, valuation.pe_3yr_avg, valuation.pe_percentile,
            valuation.ps_current, valuation.ps_3yr_avg, valuation.ps_percentile,
            None, None,  # price_current and price_52w_high not in model yet
            valuation.distance_from_52w_high_pct, valuation.pullback_zone,
            valuation.revenue_growth_direction, valuation.assessed_at.isoformat(),
        ),
    )
    conn.commit()


def get_tier1_valuations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Get latest Tier 1 valuation snapshots."""
    return conn.execute(
        """
        SELECT t.* FROM tier_1_valuations t
        INNER JOIN (
            SELECT ticker, MAX(assessed_at) as max_date
            FROM tier_1_valuations
            GROUP BY ticker
        ) latest ON t.ticker = latest.ticker AND t.assessed_at = latest.max_date
        """
    ).fetchall()


# ── Strategic Investments ─────────────────────────────────────────────

def insert_strategic_investment(
    conn: sqlite3.Connection, inv: StrategicInvestment
) -> None:
    """Insert a strategic investment record."""
    conn.execute(
        """
        INSERT OR REPLACE INTO strategic_investments (
            id, investor_ticker, target_ticker, target_name,
            investment_type, value_usd, stake_pct,
            source_filing, source_excerpt,
            announced_at, detected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            inv.id, inv.investor_ticker, inv.target_ticker, inv.target_name,
            inv.investment_type.value, inv.value_usd, inv.stake_pct,
            inv.source_filing, inv.source_excerpt,
            inv.announced_at.isoformat(), inv.detected_at.isoformat(),
        ),
    )
    conn.commit()


def get_strategic_investments_for_target(
    conn: sqlite3.Connection, target_ticker: str
) -> list[sqlite3.Row]:
    """Get all strategic investments where this ticker is the target."""
    return conn.execute(
        """
        SELECT * FROM strategic_investments
        WHERE target_ticker = ?
        ORDER BY announced_at DESC
        """,
        (target_ticker,),
    ).fetchall()


def get_strategic_investments_by_investor(
    conn: sqlite3.Connection, investor_ticker: str
) -> list[sqlite3.Row]:
    """Get all strategic investments made by a Tier 1 company."""
    return conn.execute(
        """
        SELECT * FROM strategic_investments
        WHERE investor_ticker = ?
        ORDER BY announced_at DESC
        """,
        (investor_ticker,),
    ).fetchall()


# ── Institutional Holdings (13F) ──────────────────────────────────────

def upsert_institutional_holding(
    conn: sqlite3.Connection,
    ticker: str,
    holder: InstitutionalHolder,
) -> None:
    """Upsert an institutional holding record."""
    conn.execute(
        """
        INSERT OR REPLACE INTO institutional_holdings (
            ticker, manager_name, manager_cik, investor_tier,
            shares_held, value_usd, pct_of_portfolio,
            quarter_change_pct, period, filing_date, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticker, holder.manager_name, holder.manager_cik,
            holder.tier.value, holder.shares_held, holder.value_usd,
            holder.pct_of_portfolio, holder.quarter_change_pct,
            holder.period, holder.filing_date.isoformat(), _now(),
        ),
    )
    conn.commit()


def get_institutional_holders(
    conn: sqlite3.Connection, ticker: str
) -> list[sqlite3.Row]:
    """Get latest institutional holders for a ticker."""
    return conn.execute(
        """
        SELECT * FROM institutional_holdings
        WHERE ticker = ?
        ORDER BY value_usd DESC
        """,
        (ticker,),
    ).fetchall()


# ── Insider Trades (Form 4) ───────────────────────────────────────────

def insert_insider_trade(
    conn: sqlite3.Connection, ticker: str, trade: InsiderTrade
) -> None:
    """Insert an insider trade record."""
    conn.execute(
        """
        INSERT INTO insider_trades (
            ticker, insider_name, role, is_officer, is_director,
            is_ten_pct_owner, transaction_type, is_10b5_1_plan,
            shares, price_per_share, total_value_usd,
            shares_remaining_after, transaction_date, filed_at, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticker, trade.insider_name, trade.role,
            trade.is_officer, trade.is_director, trade.is_ten_pct_owner,
            trade.transaction_type, trade.is_10b5_1_plan,
            trade.shares, trade.price_per_share, trade.total_value_usd,
            trade.shares_remaining_after,
            None,  # transaction_date not in model
            trade.filed_at.isoformat(), _now(),
        ),
    )
    conn.commit()


def get_insider_trades(
    conn: sqlite3.Connection, ticker: str, days: int = 90
) -> list[sqlite3.Row]:
    """Get recent insider trades for a ticker."""
    return conn.execute(
        """
        SELECT * FROM insider_trades
        WHERE ticker = ?
        AND filed_at >= datetime('now', ?)
        ORDER BY filed_at DESC
        """,
        (ticker, f"-{days} days"),
    ).fetchall()


# ── Watchlist ──────────────────────────────────────────────────────────

def add_to_watchlist(conn: sqlite3.Connection, ticker: str) -> None:
    """Add a ticker to the watchlist."""
    conn.execute(
        "INSERT OR REPLACE INTO watchlist (ticker, added_at) VALUES (?, ?)",
        (ticker, _now()),
    )
    conn.commit()


def remove_from_watchlist(conn: sqlite3.Connection, ticker: str) -> None:
    """Remove a ticker from the watchlist."""
    conn.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker,))
    conn.commit()


def get_watchlist(conn: sqlite3.Connection) -> list[str]:
    """Get all watchlist tickers."""
    rows = conn.execute("SELECT ticker FROM watchlist ORDER BY ticker").fetchall()
    return [r["ticker"] for r in rows]


# ── Earnings Calendar ──────────────────────────────────────────────────

def upsert_earnings_event(
    conn: sqlite3.Connection, event: EarningsEvent
) -> None:
    """Upsert an earnings calendar event (dedup on ticker + fiscal_quarter)."""
    conn.execute(
        """
        INSERT OR REPLACE INTO earnings_calendar (
            ticker, report_date, fiscal_quarter,
            transcript_available, transcript_analysed, analysed_at, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event.ticker, event.report_date.isoformat(),
            event.fiscal_quarter, event.transcript_available,
            event.transcript_analysed,
            event.analysed_at.isoformat() if event.analysed_at else None,
            _now(),
        ),
    )
    conn.commit()


def get_upcoming_earnings(
    conn: sqlite3.Connection, days_ahead: int = 7
) -> list[sqlite3.Row]:
    """Get companies reporting earnings in the next N days."""
    return conn.execute(
        """
        SELECT * FROM earnings_calendar
        WHERE report_date >= datetime('now')
        AND report_date <= datetime('now', ?)
        ORDER BY report_date
        """,
        (f"+{days_ahead} days",),
    ).fetchall()


def get_stale_transcripts(
    conn: sqlite3.Connection, max_age_days: int = 100
) -> list[sqlite3.Row]:
    """Get earnings events where transcript is stale."""
    return conn.execute(
        """
        SELECT * FROM earnings_calendar
        WHERE transcript_available = TRUE
        AND report_date < datetime('now', ?)
        AND transcript_analysed = FALSE
        ORDER BY report_date
        """,
        (f"-{max_age_days} days",),
    ).fetchall()


# ── Data Reconciliation ───────────────────────────────────────────────

def upsert_reconciliation(
    conn: sqlite3.Connection, rec: DataReconciliation
) -> None:
    """Upsert a data reconciliation record."""
    conn.execute(
        """
        INSERT OR REPLACE INTO data_reconciliation (
            ticker, metric, period, edgar_value, yfinance_value,
            fmp_value, reconciled_value, discrepancy_pct,
            is_reconciled, flagged, reconciled_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rec.ticker, rec.metric, rec.period,
            rec.edgar_value, rec.yfinance_value, rec.fmp_value,
            rec.reconciled_value, rec.discrepancy_pct,
            rec.is_reconciled, rec.flagged, _now(),
        ),
    )
    conn.commit()


def get_flagged_reconciliations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Get all flagged reconciliation records (>5% discrepancy)."""
    return conn.execute(
        "SELECT * FROM data_reconciliation WHERE flagged = TRUE"
    ).fetchall()


# ── Macro Thesis Health ───────────────────────────────────────────────

def insert_macro_health(
    conn: sqlite3.Connection, macro: MacroThesisHealth
) -> None:
    """Insert a macro thesis health snapshot."""
    conn.execute(
        """
        INSERT INTO macro_thesis_health (
            assessment_date, hyperscaler_capex_json,
            total_forward_capex_usd, prior_quarter_capex_usd,
            change_qoq_pct, thesis_status, circuit_breaker_triggered
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            macro.assessment_date.isoformat(),
            json.dumps(macro.hyperscaler_capex),
            macro.total_forward_capex_usd,
            macro.prior_quarter_capex_usd,
            macro.change_qoq_pct,
            macro.thesis_status,
            macro.circuit_breaker_triggered,
        ),
    )
    conn.commit()


def get_latest_macro_health(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Get the most recent macro thesis health snapshot."""
    return conn.execute(
        """
        SELECT * FROM macro_thesis_health
        ORDER BY assessment_date DESC
        LIMIT 1
        """
    ).fetchone()


# ── Discovery Queue ───────────────────────────────────────────────────

def insert_discovery_candidate(
    conn: sqlite3.Connection, candidate: DiscoveryCandidate
) -> None:
    """Insert a discovery queue candidate."""
    conn.execute(
        """
        INSERT INTO discovery_queue (
            ticker, name, discovered_via, discovery_detail,
            discovered_at, observation_ends_at,
            preliminary_layer, preliminary_market_cap,
            promoted, promoted_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            candidate.ticker, candidate.name,
            candidate.discovered_via.value, candidate.discovery_detail,
            candidate.discovered_at.isoformat(),
            candidate.observation_ends_at.isoformat(),
            candidate.preliminary_layer.value
            if candidate.preliminary_layer
            else None,
            candidate.preliminary_market_cap,
            candidate.promoted_to_universe,
            candidate.promoted_at.isoformat()
            if candidate.promoted_at
            else None,
        ),
    )
    conn.commit()


def get_discovery_queue(
    conn: sqlite3.Connection, promoted_only: bool = False
) -> list[sqlite3.Row]:
    """Get discovery queue entries."""
    if promoted_only:
        return conn.execute(
            "SELECT * FROM discovery_queue WHERE promoted = TRUE ORDER BY discovered_at DESC"
        ).fetchall()
    return conn.execute(
        "SELECT * FROM discovery_queue WHERE promoted = FALSE ORDER BY discovered_at DESC"
    ).fetchall()


def promote_discovery_candidate(
    conn: sqlite3.Connection, ticker: str
) -> None:
    """Promote a discovery queue candidate to the main universe."""
    conn.execute(
        """
        UPDATE discovery_queue
        SET promoted = TRUE, promoted_at = ?
        WHERE ticker = ?
        """,
        (_now(), ticker),
    )
    conn.commit()


# ── Pipeline Runs ──────────────────────────────────────────────────────

def log_pipeline_run(
    conn: sqlite3.Connection,
    run_id: str,
    duration_seconds: float,
    companies_screened: int,
    candidates_found: int,
    errors: list[str] | None = None,
    cost_usd: float = 0.0,
) -> None:
    """Log a completed pipeline run."""
    conn.execute(
        """
        INSERT INTO pipeline_runs (
            run_id, run_timestamp, duration_seconds,
            companies_screened, candidates_found, errors, cost_usd
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id, _now(), duration_seconds,
            companies_screened, candidates_found,
            json.dumps(errors or []), cost_usd,
        ),
    )
    conn.commit()


def get_latest_run(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Get the most recent pipeline run."""
    return conn.execute(
        "SELECT * FROM pipeline_runs ORDER BY run_timestamp DESC LIMIT 1"
    ).fetchone()


# ── LLM Calls ──────────────────────────────────────────────────────────

def log_llm_call(
    conn: sqlite3.Connection,
    model: str,
    provider: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: float,
    purpose: str,
    ticker: str | None = None,
    langfuse_trace_id: str | None = None,
) -> None:
    """Log an LLM call for cost tracking and audit."""
    conn.execute(
        """
        INSERT INTO llm_calls (
            call_timestamp, model, provider, prompt_tokens,
            completion_tokens, cost_usd, purpose, ticker, langfuse_trace_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _now(), model, provider, prompt_tokens,
            completion_tokens, cost_usd, purpose, ticker, langfuse_trace_id,
        ),
    )
    conn.commit()
