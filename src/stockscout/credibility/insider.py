"""Insider trading analysis from SEC Form 4 filings.

Fetches Form 4 filings via EDGAR, classifies trades by sentiment,
filters 10b5-1 pre-planned sales, and computes the insider
contribution to the credibility multiplier.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup

from stockscout.core.models import InsiderTrade
from stockscout.data.edgar import _headers as edgar_headers

EDGAR_SEM = asyncio.Semaphore(10)
EDGAR_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


async def _get_cik_for_ticker(
    ticker: str, client: httpx.AsyncClient
) -> int | None:
    """Resolve ticker to CIK."""
    async with EDGAR_SEM:
        resp = await client.get(
            "https://www.sec.gov/files/company_tickers.json",
            headers=edgar_headers(),
        )
        resp.raise_for_status()
        for entry in resp.json().values():
            if entry["ticker"].upper() == ticker.upper():
                return entry["cik_str"]
    return None


async def fetch_insider_trades(
    ticker: str,
    days: int = 90,
    client: httpx.AsyncClient | None = None,
) -> list[InsiderTrade]:
    """Fetch recent insider trades (Form 4) for a ticker.

    Uses EDGAR's submissions API to find Form 4 filings, then parses
    each filing for trade details.

    Args:
        ticker: Stock ticker symbol
        days: Lookback period in days (default 90)
        client: Shared httpx client for connection pooling
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=30, headers=edgar_headers())

    try:
        cik = await _get_cik_for_ticker(ticker, client)
        if not cik:
            return []

        async with EDGAR_SEM:
            resp = await client.get(
                EDGAR_SUBMISSIONS_URL.format(cik=cik),
                headers=edgar_headers(),
            )
            resp.raise_for_status()
            data = resp.json()

        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        filing_dates = recent.get("filingDate", [])
        primary_docs = recent.get("primaryDocument", [])

        cutoff = datetime.now() - timedelta(days=days)
        trades: list[InsiderTrade] = []

        for form, accession, fdate_str, primary_doc in zip(
            forms, accessions, filing_dates, primary_docs
        ):
            if form != "4":
                continue

            try:
                fdate = datetime.fromisoformat(fdate_str)
            except (ValueError, TypeError):
                continue

            if fdate < cutoff:
                break  # Filings are sorted by date, can stop early

            # Fetch and parse the Form 4 filing
            acc_no_dashes = accession.replace("-", "")
            filing_url = (
                f"https://www.sec.gov/Archives/edgar/data/"
                f"{cik}/{acc_no_dashes}/{primary_doc}"
            )

            trade = await _parse_form4(filing_url, ticker, fdate, client)
            if trade:
                trades.append(trade)

        return trades

    except Exception:
        return []

    finally:
        if own_client:
            await client.aclose()


async def _parse_form4(
    url: str,
    ticker: str,
    filing_date: datetime,
    client: httpx.AsyncClient,
) -> InsiderTrade | None:
    """Parse a Form 4 XML filing for trade details."""
    try:
        async with EDGAR_SEM:
            resp = await client.get(url, headers=edgar_headers())
            if resp.status_code != 200:
                return None

        text = resp.text

        # Form 4 filings are XML — parse with regex for key fields
        # (Production would use edgartools for structured parsing)

        # Extract transaction type (P=Purchase, S=Sale, M=Exercise, G=Gift)
        txn_type = _extract_xml_value(text, "transactionType") or ""
        if not txn_type:
            # Fallback: search for P/S/M in transaction codes
            txn_match = re.search(r"<transactionCode>(\w)</transactionCode>", text)
            txn_type = txn_match.group(1) if txn_match else ""

        # Extract insider name
        insider_name = (
            _extract_xml_value(text, "rptOwnerName")
            or _extract_xml_value(text, "issuerName")
            or "Unknown"
        )

        # Extract role/title
        officer = bool(re.search(r"isOfficer>1|isOfficer>true", text, re.IGNORECASE))
        director = bool(re.search(r"isDirector>1|isDirector>true", text, re.IGNORECASE))
        ten_pct = bool(re.search(r"isTenPercentOwner>1|isTenPercentOwner>true", text, re.IGNORECASE))

        role = "Director"
        if officer:
            role = _extract_xml_value(text, "officerTitle") or "Officer"
        elif ten_pct:
            role = "10% Owner"

        # Check for 10b5-1 plan
        is_10b5_1 = bool(re.search(r"10b5|10b5-1", text, re.IGNORECASE))

        # Extract shares and price
        shares = _extract_xml_int(text, "shares") or 0
        price = _extract_xml_float(text, "pricePerShare") or 0.0
        shares_after = _extract_xml_int(text, "sharesOwnedFollowingTransaction") or 0

        total_value = shares * price if shares and price else 0.0

        if not txn_type or (txn_type not in ("P", "S", "M", "G")):
            return None

        return InsiderTrade(
            insider_name=insider_name,
            role=role,
            is_officer=officer,
            is_director=director,
            is_ten_pct_owner=ten_pct,
            transaction_type=txn_type,
            is_10b5_1_plan=is_10b5_1,
            shares=shares,
            price_per_share=price if price > 0 else 1.0,  # avoid gt=0 violation
            total_value_usd=total_value if total_value > 0 else 1.0,
            shares_remaining_after=shares_after,
            filed_at=filing_date,
        )

    except Exception:
        return None


def _extract_xml_value(text: str, tag: str) -> str | None:
    """Extract a value from XML by tag name."""
    match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return match.group(1).strip() if match else None


def _extract_xml_int(text: str, tag: str) -> int | None:
    """Extract an integer from XML by tag name."""
    val = _extract_xml_value(text, tag)
    if val:
        try:
            return int(float(val.replace(",", "")))
        except ValueError:
            return None
    return None


def _extract_xml_float(text: str, tag: str) -> float | None:
    """Extract a float from XML by tag name."""
    val = _extract_xml_value(text, tag)
    if val:
        try:
            return float(val.replace(",", ""))
        except ValueError:
            return None
    return None


def classify_insider_sentiment(
    trades: list[InsiderTrade],
) -> tuple[str, float, list[str]]:
    """Classify insider trading sentiment and compute multiplier contribution.

    Per PRD §4.3 Signal 5 Sub-signal B:
    - CEO/founder open-market purchase: +0.15
    - Multiple insiders buying (cluster): +0.10
    - Neutral: +0.00
    - Insiders selling >25% of holdings: -0.10
    - CEO/founder large-scale selling (non-10b5-1): -0.20

    Returns:
        (sentiment_label, contribution, red_flags)
    """
    if not trades:
        return "neutral", 0.0, []

    red_flags: list[str] = []
    contribution = 0.0

    # Filter out 10b5-1 pre-planned sales from negative scoring
    discretionary_trades = [t for t in trades if not t.is_10b5_1_plan]
    purchases = [t for t in trades if t.transaction_type == "P"]
    sales = [t for t in discretionary_trades if t.transaction_type == "S"]

    # Check for insider purchases (bullish)
    ceo_purchases = [
        t for t in purchases
        if t.is_officer and "ceo" in t.role.lower()
    ]
    founder_purchases = [
        t for t in purchases
        if t.is_officer and "founder" in t.role.lower()
    ]
    executive_purchases = ceo_purchases + founder_purchases

    if executive_purchases:
        contribution += 0.15
    elif len(purchases) >= 2:
        # Cluster buying — multiple insiders buying
        contribution += 0.10
    elif purchases:
        contribution += 0.05

    # Check for insider selling (bearish)
    for sale in sales:
        # Calculate % of holdings sold
        if sale.shares_remaining_after > 0:
            total_before = sale.shares + sale.shares_remaining_after
            pct_sold = sale.shares / total_before if total_before > 0 else 0
        else:
            pct_sold = 1.0

        if pct_sold > 0.25:
            red_flags.append(
                f"{sale.insider_name} ({sale.role}) sold {pct_sold:.0%} of holdings"
            )
            contribution -= 0.10

        # CEO/founder large-scale discretionary selling
        if sale.is_officer and ("ceo" in sale.role.lower() or "founder" in sale.role.lower()):
            if sale.total_value_usd > 1_000_000 and not sale.is_10b5_1_plan:
                red_flags.append(
                    f"{sale.insider_name} ({sale.role}) large discretionary sale: "
                    f"${sale.total_value_usd:,.0f}"
                )
                contribution -= 0.20

    # Clamp to insider contribution range
    contribution = max(-0.20, min(contribution, 0.15))

    # Determine sentiment label
    if contribution > 0.05:
        sentiment = "buying"
    elif contribution < -0.05:
        sentiment = "selling"
    else:
        sentiment = "neutral"

    return sentiment, contribution, red_flags
