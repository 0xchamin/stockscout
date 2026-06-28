"""Tier 1 strategic investment tracking — Signal 6.

Monitors Tier 1 company SEC filings (8-K, 10-Q) for material agreements,
acquisitions, equity stakes, and strategic partnerships with smaller companies.
When detected, awards bonus points (0-25) to Tier 2 targets or fast-tracks
Tier 3 targets into the discovery queue.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from stockscout.core.models import StrategicInvestment, StrategicInvestmentType
from stockscout.data.edgar import _headers as edgar_headers, get_filings

EDGAR_SEM = asyncio.Semaphore(10)

# Keywords for detecting strategic investments in 8-K filings
INVESTMENT_KEYWORDS = {
    StrategicInvestmentType.EQUITY_STAKE: [
        r"acquired\s+(?:approximately\s+)?(\d+\.?\d*)\s*(?:percent|%)",
        r"equity\s+(?:investment|stake|position)",
        r"purchased\s+\$?[\d,.]+\s*(?:million|billion)?\s*(?:worth\s+of\s+)?(?:common\s+stock|shares)",
        r"Schedule\s+13D",
    ],
    StrategicInvestmentType.SUPPLY_AGREEMENT: [
        r"multi-year\s+supply\s+agreement",
        r"purchase\s+agreement\s+(?:valued|worth)\s+(?:at\s+)?\$?[\d,.]+\s*(?:million|billion)",
        r"strategic\s+supply\s+(?:agreement|partnership)",
    ],
    StrategicInvestmentType.PARTNERSHIP: [
        r"strategic\s+partnership",
        r"joint\s+venture",
        r"collaboration\s+agreement",
    ],
    StrategicInvestmentType.VENTURE_INVESTMENT: [
        r"venture\s+(?:investment|arm|capital)",
        r"NVentures",
        r"Google\s+Ventures",
        r"capital\s+investment\s+in",
    ],
    StrategicInvestmentType.ACQUISITION: [
        r"acquired\s+(?:all\s+(?:outstanding|common)\s+)?(?:shares|stock|equity)",
        r"completed\s+(?:the\s+)?acquisition\s+of",
        r"merger\s+agreement",
    ],
}

# 8-K items that indicate material agreements or acquisitions
RELEVANT_8K_ITEMS = ["1.01", "2.01"]


async def scan_tier1_strategic_activity(
    tier1_tickers: list[str],
    client: httpx.AsyncClient | None = None,
    lookback_days: int = 90,
) -> list[StrategicInvestment]:
    """Scan Tier 1 company 8-K filings for strategic investment activity.

    Args:
        tier1_tickers: List of Tier 1 company tickers to monitor
        client: Shared httpx client for connection pooling
        lookback_days: Only consider filings within this period
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=60, headers=edgar_headers())

    try:
        tasks = [
            _scan_one_company(ticker, client, lookback_days)
            for ticker in tier1_tickers
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        investments: list[StrategicInvestment] = []
        for r in results:
            if isinstance(r, list):
                investments.extend(r)

        return investments

    finally:
        if own_client:
            await client.aclose()


async def _scan_one_company(
    ticker: str,
    client: httpx.AsyncClient,
    lookback_days: int,
) -> list[StrategicInvestment]:
    """Scan one Tier 1 company's recent 8-K filings for investment activity."""
    filings = await get_filings(ticker, "8-K", limit=20, client=client)

    cutoff = datetime.now().timestamp() - (lookback_days * 86400)
    investments: list[StrategicInvestment] = []

    for filing in filings:
        if filing.filing_date.timestamp() < cutoff:
            break

        # Fetch the 8-K text
        text = await _fetch_filing_text(filing.url, client)
        if not text:
            continue

        # Check if this 8-K contains relevant items (1.01 or 2.01)
        if not _has_relevant_items(text):
            continue

        # Detect investment type and extract details
        detected = _detect_investment(text, ticker)
        for inv_type, excerpt, target_name, value, stake in detected:
            investments.append(StrategicInvestment(
                id=str(uuid.uuid4()),
                investor_ticker=ticker,
                target_ticker=None,  # Would resolve via fuzzy match in v0.2
                target_name=target_name,
                investment_type=inv_type,
                value_usd=value,
                stake_pct=stake,
                source_filing=filing.accession_number,
                source_excerpt=excerpt[:500],  # Truncate for storage
                announced_at=filing.filing_date,
                detected_at=datetime.now(),
            ))

    return investments


async def _fetch_filing_text(url: str, client: httpx.AsyncClient) -> str | None:
    """Fetch filing text, stripping HTML."""
    try:
        async with EDGAR_SEM:
            resp = await client.get(url, headers=edgar_headers())
            if resp.status_code != 200:
                return None
            text = resp.text

        if "<" in text:
            soup = BeautifulSoup(text, "html.parser")
            text = soup.get_text(separator=" ", strip=True)

        return text
    except Exception:
        return None


def _has_relevant_items(text: str) -> bool:
    """Check if an 8-K filing contains Item 1.01 or Item 2.01."""
    for item in RELEVANT_8K_ITEMS:
        if re.search(rf"Item\s+{item}", text, re.IGNORECASE):
            return True
    return False


def _detect_investment(
    text: str,
    investor_ticker: str,
) -> list[tuple[StrategicInvestmentType, str, str, float | None, float | None]]:
    """Detect investment type and extract details from filing text.

    Returns list of (investment_type, excerpt, target_name, value_usd, stake_pct).
    """
    results: list[tuple[StrategicInvestmentType, str, str, float | None, float | None]] = []

    for inv_type, patterns in INVESTMENT_KEYWORDS.items():
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                # Extract surrounding context as excerpt
                start = max(0, match.start() - 200)
                end = min(len(text), match.end() + 200)
                excerpt = text[start:end].strip()

                # Try to extract target company name
                target_name = _extract_target_name(text, match)

                # Try to extract deal value
                value = _extract_deal_value(text, match)

                # Try to extract stake percentage
                stake = _extract_stake_pct(text, match)

                results.append((inv_type, excerpt, target_name, value, stake))
                break  # One match per investment type is enough

    return results


def _extract_target_name(text: str, match: re.Match) -> str:
    """Attempt to extract the target company name from context."""
    # Look for "in <Company Name>" or "acquired <Company Name>" patterns
    context = text[max(0, match.start() - 300):match.end() + 300]

    patterns = [
        r"(?:acquired|invested\s+in|partnership\s+with|agreement\s+with)\s+([A-Z][a-zA-Z\s&]+?)(?:[,\.]|(?:'s)|\s+(?:for|in|at|to|worth|valued))",
        r"(?:completed\s+(?:the\s+)?acquisition\s+of)\s+([A-Z][a-zA-Z\s&]+?)(?:[,\.]|(?:'s))",
    ]

    for pattern in patterns:
        name_match = re.search(pattern, context)
        if name_match:
            name = name_match.group(1).strip()
            # Filter out common false positives
            if len(name) > 2 and name not in ("The", "This", "Our", "Its"):
                return name

    return "Unknown"


def _extract_deal_value(text: str, match: re.Match) -> float | None:
    """Attempt to extract deal value from filing text."""
    context = text[max(0, match.start() - 300):match.end() + 300]

    # Match $X million/billion patterns
    value_match = re.search(
        r"\$?([\d,.]+)\s*(million|billion|MM|B)",
        context,
        re.IGNORECASE,
    )
    if value_match:
        raw = float(value_match.group(1).replace(",", ""))
        unit = value_match.group(2).lower()
        if unit in ("billion", "b"):
            return raw * 1_000_000_000
        elif unit in ("million", "mm"):
            return raw * 1_000_000
    return None


def _extract_stake_pct(text: str, match: re.Match) -> float | None:
    """Attempt to extract ownership stake percentage."""
    context = text[max(0, match.start() - 200):match.end() + 200]

    pct_match = re.search(r"(\d+\.?\d*)\s*(?:percent|%)", context, re.IGNORECASE)
    if pct_match:
        pct = float(pct_match.group(1))
        if 0 < pct <= 100:
            return pct
    return None


def filter_investments_for_target(
    investments: list[StrategicInvestment],
    target_ticker: str,
    target_name: str | None = None,
) -> list[StrategicInvestment]:
    """Filter strategic investments that target a specific company.

    Uses ticker match first, falls back to fuzzy name match if provided.
    """
    result: list[StrategicInvestment] = []

    for inv in investments:
        if inv.target_ticker and inv.target_ticker.upper() == target_ticker.upper():
            result.append(inv)
        elif target_name and inv.target_name:
            # Simple substring match — v0.2 uses fuzzy matching
            if target_name.lower() in inv.target_name.lower() or \
               inv.target_name.lower() in target_name.lower():
                result.append(inv)

    return result
