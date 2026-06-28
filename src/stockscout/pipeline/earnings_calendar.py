"""Earnings calendar management — schedules NLP analysis on fresh transcripts.

Per US-13: Pipeline maintains an earnings calendar for all companies,
checks which have reported since last run, only analyses newly-filed
transcripts, flags upcoming reports, and warns on stale transcripts.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta
from dataclasses import dataclass

from stockscout.data.yfinance_ import fetch_earnings_dates
from stockscout.db.queries import upsert_earnings_event, get_upcoming_earnings, get_stale_transcripts


STALE_THRESHOLD_DAYS = 100


@dataclass
class EarningsSchedule:
    """Result of checking earnings calendar for a company."""
    ticker: str
    has_upcoming: bool
    report_date: datetime | None
    fiscal_quarter: str | None
    needs_analysis: bool
    is_stale: bool
    days_since_report: int | None


def _fiscal_quarter_from_date(dt: datetime) -> str:
    """Approximate fiscal quarter from a calendar date.

    Most companies align fiscal quarters to calendar quarters.
    Adjustments for non-calendar fiscal years happen in reconciliation.
    """
    year = dt.year
    month = dt.month
    if month <= 3:
        q = "Q1"
    elif month <= 6:
        q = "Q2"
    elif month <= 9:
        q = "Q3"
    else:
        q = "Q4"
    return f"{year}-{q}"


async def update_earnings_calendar(
    ticker: str,
    conn: sqlite3.Connection,
) -> EarningsSchedule:
    """Fetch earnings dates for a ticker and update the calendar.

    Determines if a new transcript needs analysis based on whether
    the company has reported since the last analysis.
    """
    dates = await fetch_earnings_dates(ticker, limit=4)

    # Check for existing earnings events in DB
    existing = conn.execute(
        """
        SELECT * FROM earnings_calendar
        WHERE ticker = ?
        ORDER BY report_date DESC
        LIMIT 1
        """,
        (ticker,),
    ).fetchone()

    needs_analysis = False
    is_stale = False
    days_since_report = None
    report_date = None
    fiscal_quarter = None
    has_upcoming = False

    now = datetime.now()

    if dates:
        next_date = dates[0]
        has_upcoming = next_date > now
        report_date = next_date
        fiscal_quarter = _fiscal_quarter_from_date(next_date)

        # Check if this is a new report not yet in the calendar
        fq = _fiscal_quarter_from_date(next_date)
        already_logged = conn.execute(
            """
            SELECT 1 FROM earnings_calendar
            WHERE ticker = ? AND fiscal_quarter = ?
            """,
            (ticker, fq),
        ).fetchone()

        if not already_logged:
            needs_analysis = True

        # Update calendar
        upsert_earnings_event(conn, __import__(
            "stockscout.core.models", fromlist=["EarningsEvent"]
        ).EarningsEvent(
            ticker=ticker,
            report_date=next_date,
            fiscal_quarter=fq,
            transcript_available=False,
            transcript_analysed=False,
        ))

    # Check staleness of last analysed transcript
    if existing:
        last_report = datetime.fromisoformat(existing["report_date"])
        days_since = (now - last_report).days
        days_since_report = days_since

        if days_since > STALE_THRESHOLD_DAYS and not existing["transcript_analysed"]:
            is_stale = True

    return EarningsSchedule(
        ticker=ticker,
        has_upcoming=has_upcoming,
        report_date=report_date,
        fiscal_quarter=fiscal_quarter,
        needs_analysis=needs_analysis,
        is_stale=is_stale,
        days_since_report=days_since_report,
    )


async def update_calendar_batch(
    tickers: list[str],
    conn: sqlite3.Connection,
    concurrency: int = 10,
) -> list[EarningsSchedule]:
    """Update earnings calendar for multiple tickers concurrently."""
    sem = asyncio.Semaphore(concurrency)

    async def _wrapped(ticker: str) -> EarningsSchedule:
        async with sem:
            return await update_earnings_calendar(ticker, conn)

    results = await asyncio.gather(
        *[_wrapped(t) for t in tickers], return_exceptions=True
    )
    return [r for r in results if isinstance(r, EarningsSchedule)]


def get_companies_needing_analysis(conn: sqlite3.Connection) -> list[str]:
    """Get tickers that have reported earnings but haven't been analysed yet."""
    rows = conn.execute(
        """
        SELECT ticker FROM earnings_calendar
        WHERE transcript_available = FALSE
        AND transcript_analysed = FALSE
        AND report_date < datetime('now')
        ORDER BY report_date DESC
        """
    ).fetchall()
    return [r["ticker"] for r in rows]


def mark_transcript_analysed(
    conn: sqlite3.Connection,
    ticker: str,
    fiscal_quarter: str,
) -> None:
    """Mark a transcript as analysed after NLP processing."""
    conn.execute(
        """
        UPDATE earnings_calendar
        SET transcript_analysed = TRUE, analysed_at = ?
        WHERE ticker = ? AND fiscal_quarter = ?
        """,
        (datetime.now().isoformat(), ticker, fiscal_quarter),
    )
    conn.commit()


def get_freshness_report(conn: sqlite3.Connection) -> dict:
    """Generate a data freshness summary for the status command.

    Returns a dict with counts of fresh, stale, and upcoming earnings.
    """
    upcoming = get_upcoming_earnings(conn, days_ahead=7)
    stale = get_stale_transcripts(conn, max_age_days=STALE_THRESHOLD_DAYS)

    total = conn.execute(
        "SELECT COUNT(*) as c FROM earnings_calendar"
    ).fetchone()["c"]

    analysed = conn.execute(
        "SELECT COUNT(*) as c FROM earnings_calendar WHERE transcript_analysed = TRUE"
    ).fetchone()["c"]

    return {
        "total_events": total,
        "transcripts_analysed": analysed,
        "upcoming_this_week": len(upcoming),
        "stale_transcripts": len(stale),
        "stale_threshold_days": STALE_THRESHOLD_DAYS,
        "stale_tickers": [r["ticker"] for r in stale],
        "upcoming_tickers": [r["ticker"] for r in upcoming],
    }
