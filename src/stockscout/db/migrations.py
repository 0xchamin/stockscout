"""Schema migrations for StockScout SQLite database.

Run `init_db()` on first launch to create all tables.
"""

from __future__ import annotations

import sqlite3

SCHEMA_VERSION = 1

SCHEMA_SQL = """
-- Universe of tracked companies
CREATE TABLE IF NOT EXISTS companies (
    ticker TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tier INTEGER NOT NULL DEFAULT 2,
    layer TEXT NOT NULL,
    secondary_layer TEXT,
    sector TEXT,
    market_cap_usd REAL,
    reporting_currency TEXT DEFAULT 'USD',
    in_sp500 BOOLEAN DEFAULT FALSE,
    in_sp400 BOOLEAN DEFAULT FALSE,
    in_sp600 BOOLEAN DEFAULT FALSE,
    last_updated TIMESTAMP
);

-- Financial snapshots (one row per ticker per quarter per source)
CREATE TABLE IF NOT EXISTS financials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    period TEXT NOT NULL,
    revenue_usd REAL,
    revenue_growth_yoy_pct REAL,
    gross_margin_pct REAL,
    market_cap_usd REAL,
    pe_ratio REAL,
    ps_ratio REAL,
    fetched_at TIMESTAMP,
    source TEXT,
    FOREIGN KEY (ticker) REFERENCES companies(ticker),
    UNIQUE(ticker, period, source)
);

-- Signals detected by the pipeline
CREATE TABLE IF NOT EXISTS signals (
    id TEXT PRIMARY KEY,
    signal_type TEXT NOT NULL,
    ticker TEXT NOT NULL,
    detected_at TIMESTAMP NOT NULL,
    source_document TEXT,
    source_excerpt TEXT,
    confidence REAL CHECK(confidence BETWEEN 0 AND 1),
    metadata_json TEXT,
    prompt_version TEXT,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Composite scores (one per ticker per run, Tier 2 only)
CREATE TABLE IF NOT EXISTS scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    ticker TEXT NOT NULL,
    revenue_score REAL,
    mention_score REAL,
    graduation_score REAL,
    bottleneck_score REAL,
    strategic_investment_bonus REAL DEFAULT 0,
    credibility_multiplier REAL DEFAULT 1.0,
    final_score REAL,
    scored_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Tier 1 valuation snapshots
CREATE TABLE IF NOT EXISTS tier_1_valuations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    pe_current REAL,
    pe_3yr_avg REAL,
    pe_percentile REAL,
    ps_current REAL,
    ps_3yr_avg REAL,
    ps_percentile REAL,
    price_current REAL,
    price_52w_high REAL,
    distance_from_52w_high_pct REAL,
    pullback_zone TEXT,
    revenue_growth_direction TEXT,
    assessed_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Strategic investments by Tier 1 companies
CREATE TABLE IF NOT EXISTS strategic_investments (
    id TEXT PRIMARY KEY,
    investor_ticker TEXT NOT NULL,
    target_ticker TEXT,
    target_name TEXT NOT NULL,
    investment_type TEXT NOT NULL,
    value_usd REAL,
    stake_pct REAL,
    source_filing TEXT,
    source_excerpt TEXT,
    announced_at TIMESTAMP,
    detected_at TIMESTAMP NOT NULL,
    FOREIGN KEY (investor_ticker) REFERENCES companies(ticker)
);

-- Institutional holdings from 13F filings
CREATE TABLE IF NOT EXISTS institutional_holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    manager_name TEXT NOT NULL,
    manager_cik TEXT NOT NULL,
    investor_tier TEXT NOT NULL,
    shares_held INTEGER,
    value_usd REAL,
    pct_of_portfolio REAL,
    quarter_change_pct REAL,
    period TEXT NOT NULL,
    filing_date TIMESTAMP,
    fetched_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Insider trades from Form 4 filings
CREATE TABLE IF NOT EXISTS insider_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    insider_name TEXT NOT NULL,
    role TEXT NOT NULL,
    is_officer BOOLEAN,
    is_director BOOLEAN,
    is_ten_pct_owner BOOLEAN,
    transaction_type TEXT NOT NULL,
    is_10b5_1_plan BOOLEAN DEFAULT FALSE,
    shares INTEGER,
    price_per_share REAL,
    total_value_usd REAL,
    shares_remaining_after INTEGER,
    transaction_date TIMESTAMP,
    filed_at TIMESTAMP,
    fetched_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Curated smart money investor list
CREATE TABLE IF NOT EXISTS smart_money_investors (
    cik TEXT PRIMARY KEY,
    manager_name TEXT NOT NULL,
    tier TEXT NOT NULL,
    sector_focus TEXT,
    historical_hit_rate REAL,
    notes TEXT,
    last_reviewed TIMESTAMP
);

-- Discovery queue
CREATE TABLE IF NOT EXISTS discovery_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    name TEXT NOT NULL,
    discovered_via TEXT NOT NULL,
    discovery_detail TEXT,
    discovered_at TIMESTAMP NOT NULL,
    observation_ends_at TIMESTAMP NOT NULL,
    preliminary_layer TEXT,
    preliminary_market_cap REAL,
    promoted BOOLEAN DEFAULT FALSE,
    promoted_at TIMESTAMP,
    dismissed BOOLEAN DEFAULT FALSE,
    dismissed_reason TEXT
);

-- Natural language CLI query log (v0.2)
CREATE TABLE IF NOT EXISTS cli_queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_query TEXT NOT NULL,
    resolved_command TEXT,
    resolved_tickers TEXT,
    resolution_method TEXT,
    confidence REAL,
    query_timestamp TIMESTAMP
);

-- Earnings calendar
CREATE TABLE IF NOT EXISTS earnings_calendar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    report_date TIMESTAMP NOT NULL,
    fiscal_quarter TEXT NOT NULL,
    transcript_available BOOLEAN DEFAULT FALSE,
    transcript_analysed BOOLEAN DEFAULT FALSE,
    analysed_at TIMESTAMP,
    fetched_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker),
    UNIQUE(ticker, fiscal_quarter)
);

-- Data reconciliation log
CREATE TABLE IF NOT EXISTS data_reconciliation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    metric TEXT NOT NULL,
    period TEXT NOT NULL,
    edgar_value REAL,
    yfinance_value REAL,
    fmp_value REAL,
    reconciled_value REAL NOT NULL,
    discrepancy_pct REAL,
    is_reconciled BOOLEAN DEFAULT FALSE,
    flagged BOOLEAN DEFAULT FALSE,
    reconciled_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker),
    UNIQUE(ticker, metric, period)
);

-- Macro thesis health snapshots
CREATE TABLE IF NOT EXISTS macro_thesis_health (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_date TIMESTAMP NOT NULL,
    hyperscaler_capex_json TEXT NOT NULL,
    total_forward_capex_usd REAL NOT NULL,
    prior_quarter_capex_usd REAL,
    change_qoq_pct REAL,
    thesis_status TEXT NOT NULL,
    circuit_breaker_triggered BOOLEAN DEFAULT FALSE
);

-- Corporate actions log
CREATE TABLE IF NOT EXISTS corporate_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    action_type TEXT NOT NULL,
    ratio REAL,
    effective_date TIMESTAMP NOT NULL,
    adjustment_applied BOOLEAN DEFAULT FALSE,
    spinoff_ticker TEXT,
    detected_at TIMESTAMP,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Signal log for backtesting
CREATE TABLE IF NOT EXISTS signal_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id TEXT NOT NULL,
    ticker TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    detected_at TIMESTAMP NOT NULL,
    price_at_detection REAL,
    price_1m_later REAL,
    price_3m_later REAL,
    price_6m_later REAL,
    return_1m_pct REAL,
    return_3m_pct REAL,
    return_6m_pct REAL,
    FOREIGN KEY (signal_id) REFERENCES signals(id)
);

-- LLM call audit trail
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_timestamp TIMESTAMP,
    model TEXT,
    provider TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    cost_usd REAL,
    purpose TEXT,
    ticker TEXT,
    langfuse_trace_id TEXT
);

-- Watchlist
CREATE TABLE IF NOT EXISTS watchlist (
    ticker TEXT PRIMARY KEY,
    added_at TIMESTAMP NOT NULL,
    FOREIGN KEY (ticker) REFERENCES companies(ticker)
);

-- Pipeline run log
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    run_timestamp TIMESTAMP NOT NULL,
    duration_seconds REAL,
    companies_screened INTEGER,
    candidates_found INTEGER,
    errors TEXT,
    cost_usd REAL DEFAULT 0
);

-- Schema version tracking
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def init_db(conn: sqlite3.Connection) -> None:
    """Create all tables if they don't exist and record schema version."""
    conn.executescript(SCHEMA_SQL)
    conn.execute(
        "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
        ("schema_version", str(SCHEMA_VERSION)),
    )
    conn.commit()
