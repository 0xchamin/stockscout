"""Multi-source data reconciliation — EDGAR is authoritative.

Per US-14: yfinance and FMP are used for fast initial screening,
then reconciled against SEC EDGAR 10-Q when the filing is available.
If sources disagree by >5%, the data point is flagged for review
and the EDGAR value is used.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from stockscout.core.models import DataReconciliation
from stockscout.data.edgar import get_latest_revenue
from stockscout.data.yfinance_ import YFinanceData
from stockscout.db.queries import upsert_reconciliation, get_flagged_reconciliations


@dataclass
class ReconciledValue:
    """The result of reconciling a single metric across sources."""
    value: float
    source: str  # 'edgar', 'yfinance', 'fmp', 'best_available'
    is_reconciled: bool
    discrepancy_pct: float
    flagged: bool


def _calculate_discrepancy(values: list[float]) -> float:
    """Calculate max percentage deviation between sources.

    Returns the largest deviation from the mean as a percentage.
    """
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    if mean == 0:
        return 0.0
    max_dev = max(abs(v - mean) for v in values)
    return (max_dev / mean) * 100


def reconcile_metric(
    ticker: str,
    metric: str,
    period: str,
    edgar_value: float | None,
    yfinance_value: float | None,
    fmp_value: float | None,
    discrepancy_threshold: float = 5.0,
) -> ReconciledValue:
    """Reconcile a single metric across data sources.

    EDGAR is authoritative when available. If EDGAR is not yet filed,
    the best available source is used and flagged as unreconciled.

    Args:
        ticker: Stock ticker
        metric: Metric name ('revenue', 'market_cap', etc.)
        period: Fiscal period ('2026-Q1')
        edgar_value: Value from SEC EDGAR (authoritative)
        yfinance_value: Value from yfinance
        fmp_value: Value from FMP
        discrepancy_threshold: Flag if sources deviate more than this %
    """
    available: list[float] = []
    if edgar_value is not None:
        available.append(edgar_value)
    if yfinance_value is not None:
        available.append(yfinance_value)
    if fmp_value is not None:
        available.append(fmp_value)

    if not available:
        return ReconciledValue(
            value=0.0, source="none", is_reconciled=False,
            discrepancy_pct=0.0, flagged=True,
        )

    discrepancy = _calculate_discrepancy(available)
    flagged = discrepancy > discrepancy_threshold

    # EDGAR authoritative when available
    if edgar_value is not None:
        return ReconciledValue(
            value=edgar_value, source="edgar",
            is_reconciled=True, discrepancy_pct=discrepancy, flagged=flagged,
        )

    # Fall back to best available (prefer FMP over yfinance for financials)
    if fmp_value is not None:
        source = "fmp"
        value = fmp_value
    else:
        source = "yfinance"
        value = yfinance_value

    return ReconciledValue(
        value=value, source=source,
        is_reconciled=False, discrepancy_pct=discrepancy, flagged=flagged,
    )


async def reconcile_company_financials(
    ticker: str,
    yf_data: YFinanceData,
    period: str,
    conn: sqlite3.Connection,
    fmp_revenue: float | None = None,
) -> dict[str, ReconciledValue]:
    """Reconcile all financial metrics for a company.

    Fetches EDGAR revenue, compares against yfinance and FMP,
    stores reconciliation records in the database, and returns
    the reconciled values for use in scoring.

    Returns dict of {metric_name: ReconciledValue}.
    """
    # Fetch EDGAR revenue (authoritative)
    edgar_revenue, edgar_accession = await get_latest_revenue(ticker)

    # Reconcile revenue
    revenue_rec = reconcile_metric(
        ticker=ticker,
        metric="revenue",
        period=period,
        edgar_value=edgar_revenue,
        yfinance_value=yf_data.revenue_ttm_usd,
        fmp_value=fmp_revenue,
    )

    # Reconcile market cap (EDGAR doesn't provide this — yfinance/FMP only)
    market_cap_rec = reconcile_metric(
        ticker=ticker,
        metric="market_cap",
        period=period,
        edgar_value=None,  # EDGAR doesn't report market cap
        yfinance_value=yf_data.market_cap_usd,
        fmp_value=None,
    )

    # Store reconciliation records
    for metric, rec in [("revenue", revenue_rec), ("market_cap", market_cap_rec)]:
        upsert_reconciliation(conn, DataReconciliation(
            ticker=ticker,
            metric=metric,
            period=period,
            edgar_value=edgar_revenue if metric == "revenue" else None,
            yfinance_value=yf_data.revenue_ttm_usd
            if metric == "revenue"
            else yf_data.market_cap_usd,
            fmp_value=fmp_revenue if metric == "revenue" else None,
            reconciled_value=rec.value,
            discrepancy_pct=rec.discrepancy_pct,
            is_reconciled=rec.is_reconciled,
            flagged=rec.flagged,
        ))

    return {
        "revenue": revenue_rec,
        "market_cap": market_cap_rec,
    }


def get_flagged_metrics(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Get all metrics flagged for review (>5% source discrepancy)."""
    return get_flagged_reconciliations(conn)


def is_data_trustworthy(
    reconciled: dict[str, ReconciledValue],
    require_edgar: bool = False,
) -> bool:
    """Check if reconciled data is trustworthy enough for scoring.

    Args:
        reconciled: Output from reconcile_company_financials()
        require_edgar: If True, require EDGAR reconciliation for trust
    """
    for rec in reconciled.values():
        if rec.flagged:
            return False
        if require_edgar and not rec.is_reconciled:
            return False
    return True
