"""Corporate actions handling — splits, ADR currency normalisation.

Per US-17: All price data uses split-adjusted prices. When a split is
detected, historical entries in signal_log are retroactively adjusted.
ADR-listed companies have revenue normalised to USD.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from stockscout.core.models import CorporateAction


# ── Split Detection & Adjustment ───────────────────────────────────────

def detect_split(price_history: dict[str, float]) -> CorporateAction | None:
    """Detect a stock split from price history.

    A split is indicated by a large overnight price drop (>25%) that
    doesn't correspond to a market crash. We look for a single-day
    ratio change that matches common split ratios (2:1, 3:1, 4:1, 5:1,
    10:1, etc.).

    Args:
        price_history: {date_str: adjusted_close_price} sorted by date
    """
    if len(price_history) < 2:
        return None

    dates = sorted(price_history.keys())
    common_ratios = [2.0, 3.0, 4.0, 5.0, 10.0, 15.0, 20.0, 0.5, 0.25, 0.2]

    for i in range(1, len(dates)):
        prev_price = price_history[dates[i - 1]]
        curr_price = price_history[dates[i]]
        if prev_price <= 0 or curr_price <= 0:
            continue

        ratio = prev_price / curr_price

        # Check if ratio matches a common split ratio (within 2% tolerance)
        for expected in common_ratios:
            if abs(ratio - expected) / expected < 0.02:
                return CorporateAction(
                    ticker="",  # Set by caller
                    action_type="split" if expected > 1 else "reverse_split",
                    ratio=expected,
                    effective_date=datetime.fromisoformat(dates[i]),
                    adjustment_applied=False,
                )

    return None


def adjust_signal_log_prices(
    conn: sqlite3.Connection,
    ticker: str,
    split_ratio: float,
    effective_date: datetime,
) -> int:
    """Retroactively adjust signal_log prices for a stock split.

    All price entries before the split date are divided by the split ratio.
    Returns the number of rows updated.
    """
    date_str = effective_date.isoformat()
    rows = conn.execute(
        """
        UPDATE signal_log
        SET
            price_at_detection = price_at_detection / ?,
            price_1m_later = price_1m_later / ?,
            price_3m_later = price_3m_later / ?,
            price_6m_later = price_6m_later / ?
        WHERE ticker = ?
        AND detected_at < ?
        """,
        (
            split_ratio, split_ratio, split_ratio, split_ratio,
            ticker, date_str,
        ),
    )
    conn.commit()
    return rows.rowcount


def mark_adjustment_applied(
    conn: sqlite3.Connection,
    ticker: str,
    effective_date: datetime,
) -> None:
    """Mark a corporate action as having had its adjustments applied."""
    conn.execute(
        """
        UPDATE corporate_actions
        SET adjustment_applied = TRUE
        WHERE ticker = ? AND effective_date = ?
        """,
        (ticker, effective_date.isoformat()),
    )
    conn.commit()


def log_corporate_action(
    conn: sqlite3.Connection,
    action: CorporateAction,
) -> None:
    """Record a corporate action in the database."""
    conn.execute(
        """
        INSERT INTO corporate_actions (
            ticker, action_type, ratio, effective_date,
            adjustment_applied, spinoff_ticker, detected_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            action.ticker, action.action_type, action.ratio,
            action.effective_date.isoformat(), action.adjustment_applied,
            action.spinoff_ticker, datetime.now().isoformat(),
        ),
    )
    conn.commit()


# ── ADR Currency Normalisation ─────────────────────────────────────────

# Common ADR tickers and their reporting currencies
ADR_TICKERS: dict[str, str] = {
    "TSM": "TWD",   # Taiwan Semiconductor
    "ASML": "EUR",  # ASML Holding
    "STM": "EUR",   # STMicroelectronics
    "NPSNY": "ZAR", # Naspers
    "SNPS": "USD",  # Synopsys (already USD)
}

# Approximate FX rates to USD — in production these would be fetched live
# For v0.1 we use static rates with a flag for currency-driven growth
DEFAULT_FX_RATES: dict[str, float] = {
    "TWD": 1 / 32.0,   # 1 TWD ≈ $0.031
    "EUR": 1.08,       # 1 EUR ≈ $1.08
    "ZAR": 1 / 18.5,   # 1 ZAR ≈ $0.054
    "USD": 1.0,
}


def is_adr(ticker: str) -> bool:
    """Check if a ticker is a known ADR."""
    return ticker in ADR_TICKERS


def normalise_revenue_to_usd(
    ticker: str,
    revenue_local: float,
    reporting_currency: str,
    fx_rate: float | None = None,
) -> tuple[float, bool]:
    """Normalise revenue to USD for ADR companies.

    Returns (revenue_usd, is_currency_estimate).
    If fx_rate is None, uses a default static rate (flagged as estimate).
    """
    if reporting_currency == "USD":
        return revenue_local, False

    if fx_rate is None:
        fx_rate = DEFAULT_FX_RATES.get(reporting_currency, 1.0)
        is_estimate = True
    else:
        is_estimate = False

    return revenue_local * fx_rate, is_estimate


def calculate_currency_contribution(
    revenue_usd_current: float,
    revenue_usd_prior: float,
    revenue_local_current: float,
    revenue_local_prior: float,
) -> float:
    """Calculate how much of revenue growth is currency-driven vs organic.

    Returns the percentage of growth attributable to currency movements.
    >5% currency contribution should be flagged per US-17.

    Args:
        revenue_usd_current: Current period revenue in USD
        revenue_usd_prior: Prior period revenue in USD
        revenue_local_current: Current period revenue in local currency
        revenue_local_prior: Prior period revenue in local currency
    """
    if revenue_usd_prior == 0 or revenue_local_prior == 0:
        return 0.0

    usd_growth = (revenue_usd_current - revenue_usd_prior) / revenue_usd_prior * 100
    local_growth = (revenue_local_current - revenue_local_prior) / revenue_local_prior * 100

    if usd_growth == 0:
        return 0.0

    currency_contribution = abs(usd_growth - local_growth)
    return currency_contribution


def should_flag_currency_growth(currency_contribution_pct: float) -> bool:
    """Check if currency contribution exceeds the 5% flagging threshold."""
    return currency_contribution_pct > 5.0


# ── Spin-off Handling ──────────────────────────────────────────────────

def handle_spinoff(
    conn: sqlite3.Connection,
    parent_ticker: str,
    spinoff_ticker: str,
    effective_date: datetime,
    spinoff_name: str = "",
) -> None:
    """Record a spin-off and add the new entity to the universe.

    The spun-off entity enters as a Tier 3 company (discovery queue).
    """
    # Log the corporate action
    action = CorporateAction(
        ticker=parent_ticker,
        action_type="spinoff",
        ratio=None,
        effective_date=effective_date,
        adjustment_applied=False,
        spinoff_ticker=spinoff_ticker,
    )
    log_corporate_action(conn, action)

    # Insert spun-off company as Tier 3 if not already in universe
    existing = conn.execute(
        "SELECT ticker FROM companies WHERE ticker = ?", (spinoff_ticker,)
    ).fetchone()

    if not existing:
        conn.execute(
            """
            INSERT OR REPLACE INTO companies (
                ticker, name, tier, layer, last_updated
            ) VALUES (?, ?, 3, 'data_software', ?)
            """,
            (spinoff_ticker, spinoff_name, datetime.now().isoformat()),
        )
        conn.commit()
