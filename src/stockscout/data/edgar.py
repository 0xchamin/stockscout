"""SEC EDGAR fetcher — 10-K, 10-Q filings (authoritative financial data).

EDGAR is free with no API key. SEC requests a User-Agent header with
contact email. Rate limit: 10 requests/second.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime

import httpx
from bs4 import BeautifulSoup

EDGAR_BASE = "https://data.sec.gov"
EDGAR_SEARCH = "https://efts.sec.gov/LATEST/search-index?q="
USER_AGENT = "StockScout chamin@blackeaglelabs.ai"
RATE_LIMIT = asyncio.Semaphore(10)  # SEC allows 10 req/sec


def _headers() -> dict[str, str]:
    return {"User-Agent": USER_AGENT}


@dataclass
class EdgarFiling:
    """A fetched SEC filing."""
    ticker: str
    filing_type: str  # '10-K', '10-Q', '8-K'
    filing_date: datetime
    accession_number: str
    url: str
    raw_text: str | None = None


async def get_filings(
    ticker: str,
    filing_type: str = "10-Q",
    limit: int = 4,
    client: httpx.AsyncClient | None = None,
) -> list[EdgarFiling]:
    """Fetch recent filings for a ticker from EDGAR.

    Args:
        ticker: Stock ticker symbol (e.g. 'CRDO')
        filing_type: Filing type ('10-K', '10-Q', '8-K')
        limit: Maximum number of filings to return
        client: Optional shared httpx client for connection pooling
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=30, headers=_headers())

    try:
        # Get CIK from ticker using EDGAR's company tickers mapping
        cik = await _get_cik(ticker, client)
        if not cik:
            return []

        # Fetch filings list from submissions API
        async with RATE_LIMIT:
            resp = await client.get(
                f"{EDGAR_BASE}/submissions/CIK{cik:010d}.json",
                headers=_headers(),
            )
            resp.raise_for_status()
            data = resp.json()

        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        # In the recent filings extraction, also grab primaryDocument
        primary_docs = recent.get("primaryDocument", [])

        accessions = recent.get("accessionNumber", [])

        filings: list[EdgarFiling] = []
        #for form, date_str, accession in zip(forms, dates, accessions):
        for form, date_str, accession, primary_doc in zip(forms, dates, accessions, primary_docs):

            if form == filing_type:
                # Build filing URL
                acc_no_dashes = accession.replace("-", "")
                filing_url = (
                    
                    f"https://www.sec.gov/Archives/edgar/data/"
                    f"{cik}/{acc_no_dashes}/{accession}.txt"
                )
                filings.append(EdgarFiling(
                    ticker=ticker,
                    filing_type=form,
                    filing_date=datetime.fromisoformat(date_str),
                    accession_number=accession,
                    url=filing_url,
                ))
                if len(filings) >= limit:
                    break

        return filings

    finally:
        if own_client:
            await client.aclose()


async def fetch_filing_text(
    filing: EdgarFiling,
    client: httpx.AsyncClient | None = None,
) -> str:
    """Fetch the full text of a filing."""
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=60, headers=_headers())

    try:
        async with RATE_LIMIT:
            #ßresp = await client.get(filing.url)
            resp = await client.get(filing.url, headers=_headers())

            resp.raise_for_status()
            text = resp.text

        # Strip HTML tags if present
        if "<" in text:
            soup = BeautifulSoup(text, "html.parser")
            text = soup.get_text(separator=" ", strip=True)

        filing.raw_text = text
        return text

    finally:
        if own_client:
            await client.aclose()


async def _get_cik(ticker: str, client: httpx.AsyncClient) -> int | None:
    """Resolve a ticker symbol to a SEC CIK number."""
    async with RATE_LIMIT:
        resp = await client.get(
            f"https://www.sec.gov/files/company_tickers.json",
            headers=_headers(),
        )
        resp.raise_for_status()
        tickers_map = resp.json()

    for entry in tickers_map.values():
        if entry["ticker"].upper() == ticker.upper():
            return entry["cik_str"]
    return None


# ── Financial Data Extraction ──────────────────────────────────────────

def extract_revenue_from_10q(text: str) -> tuple[float | None, str]:
    """Extract revenue from a 10-Q filing text.

    Returns (revenue_usd, period_str) or (None, '') if not found.
    This is a basic regex-based extraction — v0.2 will use edgartools
    for structured parsing.
    """
    # Look for "Total revenues" or "Total net revenue" patterns
    patterns = [
        r"Total\s+revenues?\s+(?:\(in\s+(?:thousands|millions)\))?\s+\$?([\d,]+)",
        r"Total\s+net\s+revenue\s+(?:\(in\s+(?:thousands|millions)\))?\s+\$?([\d,]+)",
        r"Revenue[s]?\s+(?:\(in\s+(?:thousands|millions)\))?\s+\$?([\d,]+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(",", "")
            # Detect scale from context
            context = text[max(0, match.start() - 200):match.start()]
            value = float(raw)
            if "million" in context.lower():
                value *= 1_000_000
            elif "thousand" in context.lower():
                value *= 1_000
            else:
                # Default assumption for 10-Q: in thousands
                value *= 1_000
            return value, ""

    return None, ""


async def get_latest_revenue(
    ticker: str,
    client: httpx.AsyncClient | None = None,
) -> tuple[float | None, str]:
    """Get the most recent quarterly revenue from EDGAR 10-Q.

    Returns (revenue_usd, accession_number) or (None, '').
    """
    filings = await get_filings(ticker, "10-Q", limit=1, client=client)
    if not filings:
        return None, ""

    filing = filings[0]
    text = await fetch_filing_text(filing, client=client)
    revenue, _ = extract_revenue_from_10q(text)
    return revenue, filing.accession_number
