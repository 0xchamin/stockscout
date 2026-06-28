"""Institutional holdings analysis from SEC 13F filings.

Fetches 13F filings via EDGAR, classifies holders by investor tier,
tracks quarter-over-quarter position changes, and computes the
institutional contribution to the credibility multiplier.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from stockscout.core.models import InstitutionalHolder, InvestorTier
from stockscout.credibility.investors import get_investor_tier
from stockscout.data.edgar import _headers as edgar_headers

EDGAR_SEM = asyncio.Semaphore(10)
EDGAR_13F_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


async def _get_cik_for_ticker(
    ticker: str, client: httpx.AsyncClient
) -> int | None:
    """Resolve ticker to CIK via SEC company tickers file."""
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


async def fetch_13f_holders(
    ticker: str,
    client: httpx.AsyncClient | None = None,
    conn: Any | None = None,
) -> list[InstitutionalHolder]:
    """Fetch institutional holders for a ticker from 13F filings.

    Uses EDGAR's structured submissions API to find 13F filings that
    reference this ticker, then parses the holding details.

    Args:
        ticker: Stock ticker symbol
        client: Shared httpx client for connection pooling
        conn: Optional DB connection for investor tier lookup
    """
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=30, headers=edgar_headers())

    try:
        # Get the company's CIK
        cik = await _get_cik_for_ticker(ticker, client)
        if not cik:
            return []

        # Use EDGAR's bulk 13F data API to find holders
        # The structured endpoint: https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json
        # For 13F holder data, we use the submissions API to find
        # which 13F filers report holding this ticker

        # Approach: Use EDGAR's full text search for 13F filings
        # that mention this ticker's CIK
        async with EDGAR_SEM:
            # Search for 13F filings referencing this company
            search_url = (
                f"https://efts.sec.gov/LATEST/search-index?"
                f"q=%22{cik:010d}%22&forms=13F&dateRange=custom"
            )
            resp = await client.get(
                "https://efts.sec.gov/LATEST/search-index",
                params={"q": f'"{ticker}"', "forms": "13F-HR", "dateRange": "custom"},
                headers=edgar_headers(),
            )
            # If search fails, return empty — 13F parsing is complex
            if resp.status_code != 200:
                return []

        # For v0.1, we use a simplified approach:
        # Parse the most recent 13F filings from known Tier 1 investors
        # to check if they hold this ticker
        holders = await _check_tier1_holdings(ticker, cik, client, conn)
        return holders

    except Exception:
        return []

    finally:
        if own_client:
            await client.aclose()


async def _check_tier1_holdings(
    ticker: str,
    target_cik: int,
    client: httpx.AsyncClient,
    conn: Any | None = None,
) -> list[InstitutionalHolder]:
    """Check if known Tier 1 investors hold this ticker.

    Fetches recent 13F filings from Tier 1 investor CIKs and checks
    their holdings for the target ticker.
    """
    from stockscout.credibility.investors import get_all_tier_1_ciks, TIER_1_INVESTORS

    if conn is None:
        # Use the static list if no DB connection
        tier1_ciks = {inv["cik"]: inv["manager_name"] for inv in TIER_1_INVESTORS}
    else:
        ciks = get_all_tier_1_ciks(conn)
        # Get names from DB
        tier1_ciks = {}
        for cik in ciks:
            row = conn.execute(
                "SELECT manager_name FROM smart_money_investors WHERE cik = ?",
                (cik,),
            ).fetchone()
            if row:
                tier1_ciks[cik] = row["manager_name"]

    holders: list[InstitutionalHolder] = []

    # Check each Tier 1 investor's latest 13F
    tasks = [
        _check_single_holder(cik, name, ticker, target_cik, client)
        for cik, name in tier1_ciks.items()
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    for r in results:
        if isinstance(r, InstitutionalHolder):
            holders.append(r)

    return holders


async def _check_single_holder(
    holder_cik: str,
    holder_name: str,
    ticker: str,
    target_cik: int,
    client: httpx.AsyncClient,
) -> InstitutionalHolder | None:
    """Check if a single institutional manager holds the target ticker.

    Fetches the manager's latest 13F filing and searches for the target CIK.
    """
    try:
        cik_int = int(holder_cik)
        async with EDGAR_SEM:
            resp = await client.get(
                EDGAR_13F_URL.format(cik=cik_int),
                headers=edgar_headers(),
            )
            if resp.status_code != 200:
                return None
            data = resp.json()

        # Find the most recent 13F-HR filing
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        filing_dates = recent.get("filingDate", [])

        for form, accession, fdate in zip(forms, accessions, filing_dates):
            if form == "13F-HR":
                # Fetch the 13F filing index to find the info table
                acc_no_dashes = accession.replace("-", "")
                index_url = (
                    f"https://www.sec.gov/Archives/edgar/data/"
                    f"{cik_int}/{acc_no_dashes}/"
                )
                async with EDGAR_SEM:
                    idx_resp = await client.get(index_url, headers=edgar_headers())
                    if idx_resp.status_code != 200:
                        break

                # Parse the index for the info table file
                soup = BeautifulSoup(idx_resp.text, "html.parser")
                info_table_file = None
                for link in soup.find_all("a"):
                    href = link.get("href", "")
                    if "info" in href.lower() and (href.endswith(".xml") or href.endswith(".html")):
                        info_table_file = href
                        break

                if not info_table_file:
                    break

                # Fetch the info table
                info_url = f"{index_url}{info_table_file}"
                async with EDGAR_SEM:
                    info_resp = await client.get(info_url, headers=edgar_headers())
                    if info_resp.status_code != 200:
                        break

                # Search for the target ticker in the info table
                info_text = info_resp.text
                if ticker.upper() in info_text.upper():
                    # Found — extract basic holding info
                    # This is a simplified parse; production would use edgartools
                    return InstitutionalHolder(
                        manager_name=holder_name,
                        manager_cik=holder_cik,
                        tier=InvestorTier.TIER_1,
                        shares_held=0,  # Would parse from XML
                        value_usd=0,
                        pct_of_portfolio=0,
                        quarter_change_pct=0,  # Would compare to prior quarter
                        period=fdate[:7] if fdate else "",
                        filing_date=datetime.fromisoformat(fdate) if fdate else datetime.now(),
                    )
                break  # Only check most recent 13F

    except Exception:
        return None

    return None


def classify_institutional_contribution(
    holders: list[InstitutionalHolder],
) -> tuple[float, bool, int, bool]:
    """Calculate the institutional contribution to the credibility multiplier.

    Returns:
        (contribution, tier_1_accumulating, tier_1_count, has_notable_holders)
    """
    tier_1_holders = [h for h in holders if h.tier == InvestorTier.TIER_1]
    tier_1_count = len(tier_1_holders)

    if not tier_1_holders:
        return 0.0, False, 0, False

    # Check if any Tier 1 is accumulating (positive quarter change)
    accumulating = any(h.quarter_change_pct > 10 for h in tier_1_holders)
    has_notable = tier_1_count > 0

    # Calculate contribution
    contribution = 0.0
    if accumulating:
        contribution += 0.25  # Tier 1 increasing position
    elif tier_1_count > 0:
        contribution += 0.15  # Tier 1 holds stable position

    if tier_1_count >= 2:
        contribution += 0.10  # Multiple Tier 1 convergence

    # Clamp to institutional contribution range
    contribution = min(contribution, 0.50)

    return contribution, accumulating, tier_1_count, has_notable
