"""yfinance data fetcher — fundamentals, prices, earnings dates.

yfinance is synchronous, so calls are wrapped for use in the async pipeline
via asyncio.to_thread().
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

import yfinance as yf


@dataclass
class YFinanceData:
    """Raw data fetched from yfinance for a single ticker."""
    ticker: str
    name: str
    market_cap_usd: float | None
    revenue_ttm_usd: float | None
    revenue_growth_yoy_pct: float | None
    pe_ratio: float | None
    ps_ratio: float | None
    gross_margin_pct: float | None
    in_sp500: bool
    in_sp400: bool
    in_sp600: bool
    price_current: float | None
    price_52w_high: float | None
    earnings_date: datetime | None
    sector: str | None
    industry: str | None
    currency: str
    fetched_at: datetime


def _fetch_sync(ticker: str) -> YFinanceData | None:
    """Synchronous yfinance fetch — runs in a thread."""
    try:
        info = yf.Ticker(ticker).get_info()
        if not info:
            return None
    except Exception:
        return None

    # Earnings date
    earnings_date = None
    try:
        cal = yf.Ticker(ticker).get_earnings_dates(limit=1)
        if cal is not None and not cal.empty:
            earnings_date = datetime.fromisoformat(
                str(cal.iloc[0]["Earnings Date"])
            )
    except Exception:
        pass

    # Index membership
    in_sp500 = False
    in_sp400 = False
    in_sp600 = False
    try:
        sandp_sector = info.get("sector", "")
        # yfinance doesn't directly expose index membership;
        # approximate via market cap thresholds (refined in reconciliation)
    except Exception:
        pass

    return YFinanceData(
        ticker=ticker,
        name=info.get("longName") or info.get("shortName") or ticker,
        market_cap_usd=info.get("marketCap"),
        revenue_ttm_usd=info.get("totalRevenue"),
        revenue_growth_yoy_pct=info.get("revenueGrowth", 0) * 100
        if info.get("revenueGrowth")
        else None,
        pe_ratio=info.get("trailingPE"),
        ps_ratio=info.get("priceToSalesTrailing12Months"),
        gross_margin_pct=info.get("grossMargins", 0) * 100
        if info.get("grossMargins")
        else None,
        in_sp500=in_sp500,
        in_sp400=in_sp400,
        in_sp600=in_sp600,
        price_current=info.get("currentPrice") or info.get("regularMarketPrice"),
        price_52w_high=info.get("fiftyTwoWeekHigh"),
        earnings_date=earnings_date,
        sector=info.get("sector"),
        industry=info.get("industry"),
        currency=info.get("currency", "USD"),
        fetched_at=datetime.now(),
    )


async def fetch_yfinance(ticker: str) -> YFinanceData | None:
    """Async wrapper around yfinance fetch."""
    return await asyncio.to_thread(_fetch_sync, ticker)


async def fetch_price_history(
    ticker: str, period: str = "3y"
) -> dict[str, float] | None:
    """Fetch historical adjusted close prices as {date_str: price}."""
    def _fetch():
        try:
            hist = yf.Ticker(ticker).history(period=period)
            if hist.empty:
                return None
            return {
                str(d.date()): float(p)
                for d, p in hist["Close"].items()
            }
        except Exception:
            return None

    return await asyncio.to_thread(_fetch)


async def fetch_earnings_dates(
    ticker: str, limit: int = 4
) -> list[datetime] | None:
    """Fetch upcoming earnings dates for a ticker."""
    def _fetch():
        try:
            cal = yf.Ticker(ticker).get_earnings_dates(limit=limit)
            if cal is None or cal.empty:
                return None
            return [datetime.fromisoformat(str(d)) for d in cal["Earnings Date"]]
        except Exception:
            return None

    return await asyncio.to_thread(_fetch)
    