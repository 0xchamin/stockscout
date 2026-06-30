"""Batch pipeline runner — async orchestration with idempotency.

Execution flow (per architecture doc §6.3):
  Phase 1: Parallel data fetch (asyncio.gather + semaphores)
  Phase 2: Deterministic screening (single-threaded)
  Phase 3: Parallel NLP analysis (v0.2 — placeholder in v0.1)
  Phase 4: Scoring (single-threaded)
  Phase 5: Discovery research (v0.3 — skipped in v0.1)
  Phase 6: Report generation + DB persistence

Writes happen at phase boundaries to avoid SQLite write contention.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from datetime import datetime
from typing import Any
from dataclasses import dataclass


import httpx
from rich.console import Console
from rich.table import Table

from stockscout.core.models import (
    CompanyProfile,
    CompanyTier,
    CompositeScore,
    CredibilityProfile,
    SupplyChainLayer,
)
from stockscout.core.screening import filter_candidates, get_tier_1_companies
from stockscout.core.scoring import score_company
from stockscout.data.universe import CURATED_UNIVERSE
from stockscout.data.yfinance_ import fetch_yfinance, YFinanceData
from stockscout.data.edgar import get_latest_revenue
from stockscout.db.connection import get_connection
from stockscout.db.migrations import init_db
from stockscout.db.queries import (
    upsert_company,
    upsert_financial,
    upsert_score,
    get_watchlist,
    log_pipeline_run,
)
from stockscout.integrity.reconciliation import reconcile_company_financials
from stockscout.pipeline.idempotency import generate_run_id
from stockscout.config.settings import get_settings
from stockscout.data.edgar import _headers as edgar_headers

from stockscout.credibility.institutional import fetch_13f_holders
from stockscout.credibility.insider import fetch_insider_trades
from stockscout.credibility.multiplier import build_credibility_profile
from stockscout.integrity.macro_health import assess_thesis_health, save_assessment, HYPERSCALERS
from stockscout.db.queries import insert_macro_health

from stockscout.analysis.transcript import (
    analyze_transcripts_batch,
    get_mention_score,
    get_bottleneck_score,
    CostTracker,
)
from stockscout.data.edgar import get_filings, fetch_filing_text


console = Console()

# Semaphores per data source (per architecture doc §6.2)
YFINANCE_SEM = asyncio.Semaphore(20)
EDGAR_SEM = asyncio.Semaphore(10)


@dataclass
class CompanyData:
    """Aggregated data for a single company after fetch phase."""
    ticker: str
    name: str
    tier: CompanyTier
    layer: SupplyChainLayer
    secondary_layer: SupplyChainLayer | None
    yf_data: YFinanceData | None
    edgar_revenue: float | None
    fetch_error: str | None = None


async def _fetch_one(
    entry: tuple[str, str, SupplyChainLayer, SupplyChainLayer | None, CompanyTier],
    client: httpx.AsyncClient,
) -> CompanyData:
    """Fetch all data for one company concurrently."""
    ticker, name, layer, secondary, tier = entry

    # Fetch yfinance and EDGAR in parallel
    yf_task = asyncio.create_task(_fetch_yf(ticker))
    edgar_task = asyncio.create_task(_fetch_edgar(ticker, client))

    yf_data, edgar_revenue = await asyncio.gather(
        yf_task, edgar_task, return_exceptions=True
    )

    error = None
    if isinstance(yf_data, Exception):
        error = f"yfinance: {yf_data}"
        yf_data = None
    if isinstance(edgar_revenue, Exception):
        if error:
            error += f"; edgar: {edgar_revenue}"
        else:
            error = f"edgar: {edgar_revenue}"
        edgar_revenue = None

    return CompanyData(
        ticker=ticker,
        name=name,
        tier=tier,
        layer=layer,
        secondary_layer=secondary,
        yf_data=yf_data,
        edgar_revenue=edgar_revenue[0] if isinstance(edgar_revenue, tuple) else None,
        fetch_error=error,
    )


async def _fetch_yf(ticker: str) -> YFinanceData | None:
    """Fetch yfinance data with semaphore."""
    async with YFINANCE_SEM:
        return await fetch_yfinance(ticker)


async def _fetch_edgar(
    ticker: str, client: httpx.AsyncClient
) -> tuple[float | None, str]:
    """Fetch EDGAR revenue with semaphore."""
    async with EDGAR_SEM:
        return await get_latest_revenue(ticker, client=client)

async def _fetch_tier1_10q_filings(
    tier1_tickers: list[str],
    client: httpx.AsyncClient,
    limit_per_company: int = 1,
) -> list[tuple[str, str, str]]:
    """Fetch recent 10-Q filings for Tier 1 companies.

    10-Q MD&A sections contain supply chain discussion, customer mentions,
    and growth drivers — the raw material for Signal 2 & 4 extraction.

    Returns list of (ticker, filing_text, source_document).
    """
    filings_data: list[tuple[str, str, str]] = []

    for ticker in tier1_tickers:
        try:
            filings = await get_filings(ticker, "10-Q", limit=limit_per_company, client=client)
            for filing in filings:
                text = await fetch_filing_text(filing, client=client)
                if text and len(text) > 500:
                    filings_data.append((ticker, text, filing.accession_number))
        except Exception:
            pass

    return filings_data


async def _fetch_credibility(
    ticker: str,
    client: httpx.AsyncClient,
    conn: sqlite3.Connection,
) -> CredibilityProfile | None:
    """Fetch 13F holders and Form 4 trades, build credibility profile."""
    try:
        holders, trades = await asyncio.gather(
            fetch_13f_holders(ticker, client=client, conn=conn),
            fetch_insider_trades(ticker, client=client),
            return_exceptions=True,
        )
        if isinstance(holders, Exception):
            holders = []
        if isinstance(trades, Exception):
            trades = []
        if not holders and not trades:
            return None
        return build_credibility_profile(ticker, holders, trades)
    except Exception:
        return None


async def _fetch_all(
    universe: list[tuple],
) -> list[CompanyData]:
    """Phase 1: Fetch data for all companies concurrently."""
    async with httpx.AsyncClient(timeout=30,  headers=edgar_headers()) as client:
        tasks = [_fetch_one(entry, client) for entry in universe]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    company_data: list[CompanyData] = []
    for r in results:
        if isinstance(r, CompanyData):
            company_data.append(r)
        elif isinstance(r, Exception):
            console.print(f"[red]Fetch error: {r}[/]")
    return company_data


def _build_profile(data: CompanyData) -> CompanyProfile:
    """Build a CompanyProfile from fetched data."""
    yf = data.yf_data
    market_cap = yf.market_cap_usd if yf and yf.market_cap_usd else 0
    revenue = data.edgar_revenue or (yf.revenue_ttm_usd if yf else 0)
    revenue_growth = yf.revenue_growth_yoy_pct if yf and yf.revenue_growth_yoy_pct else 0.0

    # Auto-adjust tier based on actual market cap
    if market_cap and market_cap >= 15e9:
        tier = CompanyTier.TIER_1
    elif market_cap and market_cap >= 1e9:
        tier = CompanyTier.TIER_2
    else:
        tier = data.tier  # Fall back to curated tier

    return CompanyProfile(
        ticker=data.ticker,
        name=data.name,
        tier=tier,
        layer=data.layer,
        secondary_layer=data.secondary_layer,
        sector=yf.sector if yf else None,
        market_cap_usd=market_cap or 1.0,  # fallback to avoid gt=0 violation
        revenue_ttm_usd=revenue or 0,
        revenue_growth_yoy_pct=revenue_growth,
        reporting_currency=yf.currency if yf else "USD",
        in_sp500=False,  # populated by index tracker in v0.2
        in_sp400=False,
        in_sp600=False,
        last_updated=datetime.now(),
    )


def _persist_fetch_results(
    conn: sqlite3.Connection,
    company_data: list[CompanyData],
    profiles: list[CompanyProfile],
    run_id: str,
) -> None:
    """Write fetch results to DB (single-writer, batch at phase boundary)."""
    period = f"{datetime.now().year}-Q{(datetime.now().month - 1) // 3 + 1}"

    for data, profile in zip(company_data, profiles):
        # Upsert company
        upsert_company(conn, profile)

        # Upsert financial snapshot
        yf = data.yf_data
        source = "edgar" if data.edgar_revenue else "yfinance"
        revenue = data.edgar_revenue or (yf.revenue_ttm_usd if yf else 0)
        upsert_financial(
            conn,
            ticker=profile.ticker,
            period=period,
            source=source,
            revenue_usd=revenue or 0,
            revenue_growth_yoy_pct=profile.revenue_growth_yoy_pct,
            market_cap_usd=profile.market_cap_usd,
            pe_ratio=yf.pe_ratio if yf else None,
            ps_ratio=yf.ps_ratio if yf else None,
        )


def _score_candidates(
    profiles: list[CompanyProfile],
    watchlist: list[str],
    credibility_map: dict | None = None,
    signals_by_ticker: dict | None = None,
) -> list[CompositeScore]:
    """Phase 4: Score all Tier 2 candidates + watchlist overrides."""
    scores: list[CompositeScore] = []

    for profile in profiles:
        if profile.tier != CompanyTier.TIER_2 and profile.ticker not in watchlist:
            continue

        credibility = credibility_map.get(profile.ticker) if credibility_map else None
        ticker_signals = signals_by_ticker.get(profile.ticker, []) if signals_by_ticker else []

        mention_score = get_mention_score(ticker_signals)
        bottleneck_score = get_bottleneck_score(ticker_signals)

        

        # score = score_company(
        #     profile=profile,
        #     credibility=credibility,
        #     hyperscaler_mention_score=mention_score,
        #     bottleneck_keyword_hits=[s.source_excerpt for s in ticker_signals if s.signal_type == SignalType.BOTTLENECK_DETECTED] or None,
        # )

        from stockscout.core.models import SignalType

        bottleneck_hits = [
            s.source_excerpt for s in ticker_signals
            if s.signal_type == SignalType.BOTTLENECK_DETECTED
        ] or None

        print(f"  [{profile.ticker}] tier={profile.tier} mention={mention_score} bottleneck={bottleneck_score} hits={bottleneck_hits is not None} signals={len(ticker_signals)}")


        score = score_company(
            profile=profile,
            credibility=credibility,
            hyperscaler_mention_score=mention_score,
            bottleneck_keyword_hits=bottleneck_hits,
        )


        scores.append(score)

    return scores




async def run_pipeline(
    db_path: str | None = None,
    universe: list[tuple] | None = None,
) -> dict[str, Any]:
    """Execute the full StockScout pipeline.

    Args:
        db_path: Path to SQLite DB. Defaults to config setting.
        universe: Company universe tuples. Defaults to CURATED_UNIVERSE.

    Returns:
        Summary dict with run_id, duration, counts, and errors.
    """
    settings = get_settings()
    conn = get_connection(db_path or settings.db_path)
    init_db(conn)

    run_id = generate_run_id()
    start_time = time.time()
    errors: list[str] = []

    console.print(f"\n[bold cyan]StockScout Pipeline — Run {run_id}[/]")
    console.print(f"[dim]Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}[/]\n")

    company_list = universe or CURATED_UNIVERSE
    watchlist = get_watchlist(conn)

    # ── Phase 1: Parallel Data Fetch ───────────────────────────────────
    console.print("[bold]Phase 1: Data Fetch[/]")
    company_data = await _fetch_all(company_list)

    fetch_errors = [d for d in company_data if d.fetch_error]
    success_count = len(company_data) - len(fetch_errors)
    console.print(f"  Fetched: {success_count}/{len(company_list)} OK, {len(fetch_errors)} errors")

    for d in fetch_errors:
        errors.append(f"{d.ticker}: {d.fetch_error}")

    # Build profiles from fetched data
    profiles = [_build_profile(d) for d in company_data if d.yf_data]

    # ── Phase 2: Deterministic Screening ───────────────────────────────
    console.print("\n[bold]Phase 2: Screening[/]")
    tier1 = get_tier_1_companies(profiles)
    candidates = filter_candidates(profiles)

    # Watchlist companies always included
    watchlist_profiles = [
        p for p in profiles if p.ticker in watchlist and p not in candidates
    ]
    candidates.extend(watchlist_profiles)

    console.print(f"  Tier 1 (monitored): {len(tier1)}")
    console.print(f"  Tier 2 candidates: {len(candidates)}")

    # ── Phase 3: NLP Analysis ──────────────────────────────────────────
    console.print("\n[bold]Phase 3: NLP Analysis[/]")

    tier1_tickers = [p.ticker for p in tier1]
    nlp_signals: list = []
    cost_tracker = CostTracker()

    async with httpx.AsyncClient(timeout=60, headers=edgar_headers()) as nlp_client:
        
        all_tickers = tier1_tickers + [p.ticker for p in profiles if p.tier == CompanyTier.TIER_2]
        transcripts = await _fetch_tier1_10q_filings(all_tickers, nlp_client)

        console.print(f"  Transcripts fetched: {len(transcripts)}")

        if transcripts:
            nlp_signals = await analyze_transcripts_batch(transcripts, cost_tracker)
            console.print(f"  Signals extracted: {len(nlp_signals)}")
            console.print(f"  LLM cost: ${cost_tracker.total:.4f} ({cost_tracker.calls} calls)")

            # Persist signals
            from stockscout.pipeline.idempotency import upsert_signal as _upsert_sig
            for sig in nlp_signals:
                _upsert_sig(
                    conn,
                    signal_id=None,
                    signal_type=sig.signal_type.value,
                    ticker=sig.ticker,
                    source_document=sig.source_document,
                    source_excerpt=sig.source_excerpt,
                    confidence=sig.confidence,
                    metadata=sig.metadata, 
                    prompt_version=sig.metadata.get("prompt_version"),

                )
        else:
            console.print("  [dim]No transcripts available to analyze.[/]")

    # Build signal lookup by ticker for scoring
    signals_by_ticker: dict[str, list] = {}
    for sig in nlp_signals:
        signals_by_ticker.setdefault(sig.ticker, []).append(sig)

    for ticker, sigs in signals_by_ticker.items():
        print(f"  Signal map: {ticker} → {len(sigs)} signals")

    


    # ── Phase 3.5: Credibility Fetch (parallel for Tier 2) ────────────
    console.print("\n[bold]Phase 3.5: Credibility Fetch[/]")
    tier2_tickers = [p.ticker for p in profiles if p.tier == CompanyTier.TIER_2]
    credibility_map: dict[str, CredibilityProfile] = {}

    if tier2_tickers:
        async with httpx.AsyncClient(timeout=30, headers=edgar_headers()) as cred_client:
            cred_sem = asyncio.Semaphore(5)
            async def _wrapped_cred(ticker: str):
                async with cred_sem:
                    return ticker, await _fetch_credibility(ticker, cred_client, conn)
            cred_results = await asyncio.gather(
                *[_wrapped_cred(t) for t in tier2_tickers],
                return_exceptions=True,
            )
            for r in cred_results:
                if isinstance(r, tuple) and r[1] is not None:
                    credibility_map[r[0]] = r[1]
        console.print(f"  Credibility profiles: {len(credibility_map)}/{len(tier2_tickers)}")

    # ── Phase 4: Scoring ───────────────────────────────────────────────
    console.print("\n[bold]Phase 4: Scoring[/]")
    scores = _score_candidates(
        profiles, watchlist,
        credibility_map=credibility_map,
        signals_by_ticker=signals_by_ticker,
    )

    scored_count = len(scores)
    high_score = [s for s in scores if s.final_score >= 50]
    console.print(f"  Scored: {scored_count} companies")
    console.print(f"  High-score (≥50): {len(high_score)}")

    # ── Phase 4.5: Macro Thesis Health ────────────────────────────────
    console.print("\n[bold]Phase 4.5: Macro Thesis Health[/]")
    macro = assess_thesis_health(
        current_capex={t: 0 for t in HYPERSCALERS},  # Placeholder — v0.2 NLP extracts from filings
    )
    save_assessment(conn, macro)
    console.print(f"  Status: {macro.thesis_status}")
    if macro.circuit_breaker_triggered:
        console.print("  [bold red]⚠ CIRCUIT BREAKER ACTIVE[/]")

    

    # ── Phase 5: Discovery (placeholder — v0.3) ────────────────────────
    console.print("\n[bold]Phase 5: Discovery[/]")
    console.print("  [dim]Skipped — discovery pipeline available in v0.3[/]")

    # ── Phase 6: Persist Results ───────────────────────────────────────
    console.print("\n[bold]Phase 6: Persistence[/]")
    _persist_fetch_results(conn, company_data, profiles, run_id)

    for score in scores:
        upsert_score(conn, run_id, score)

    duration = time.time() - start_time
    log_pipeline_run(
        conn,
        run_id=run_id,
        duration_seconds=duration,
        companies_screened=len(profiles),
        candidates_found=len(high_score),
        errors=errors,
    )
    conn.close()

    # ── Summary ────────────────────────────────────────────────────────
    console.print(f"\n[bold green]Pipeline Complete[/]")
    console.print(f"  Run ID: {run_id}")
    console.print(f"  Duration: {duration:.1f}s")
    console.print(f"  Companies: {len(profiles)} fetched, {scored_count} scored")
    console.print(f"  Errors: {len(errors)}")

    if high_score:
        table = Table(title="Top Candidates", show_header=True)
        table.add_column("Ticker", style="cyan")
        table.add_column("Final Score", style="green", justify="right")
        table.add_column("Classification", style="yellow")
        for s in sorted(high_score, key=lambda x: x.final_score, reverse=True)[:10]:
            table.add_row(s.ticker, f"{s.final_score:.1f}", s.classification)
        console.print(table)

    return {
        "run_id": run_id,
        "duration_seconds": duration,
        "companies_fetched": len(profiles),
        "companies_scored": scored_count,
        "high_score_count": len(high_score),
        "errors": errors,
    }


if __name__ == "__main__":
    asyncio.run(run_pipeline())
