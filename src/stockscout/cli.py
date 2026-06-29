"""StockScout CLI — entry point for all commands."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from stockscout.config.settings import get_settings
from stockscout.db.connection import get_connection
from stockscout.db.migrations import init_db
from stockscout.db.queries import (
    add_to_watchlist,
    remove_from_watchlist,
    get_watchlist,
    get_company,
    get_latest_scores,
    get_score_history,
    get_institutional_holders,
    get_insider_trades,
    get_latest_macro_health,
)
from stockscout.integrity.macro_health import get_latest_assessment, format_macro_report
from stockscout.pipeline.earnings_calendar import get_freshness_report
from stockscout.credibility.investors import seed_investors

app = typer.Typer(
    name="stockscout",
    help="AI-powered stock screening for AI infrastructure investments.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def run():
    """Run the full pipeline: fetch → screen → score → report."""
    from stockscout.pipeline.runner import run_pipeline
    result = asyncio.run(run_pipeline())
    if result["errors"]:
        console.print(f"\n[yellow]Completed with {len(result['errors'])} errors.[/]")


@app.command()
def screen():
    """Run screening only (no report generation)."""
    from stockscout.pipeline.runner import run_pipeline
    result = asyncio.run(run_pipeline())
    console.print(f"\nScreening complete. {result['companies_scored']} companies scored.")


@app.command()
def report(
    fmt: str = typer.Option("md", "--format", help="Output format: html or md"),
    output: str = typer.Option("./reports", "--output", help="Output directory"),
):
    """Generate report from latest screening data."""
    settings = get_settings()
    conn = get_connection(settings.db_path)

    if fmt == "html":
        from stockscout.reports.html import generate_html_report
        html = generate_html_report(conn, output_path=output)
        filename = f"weekly_screen_{datetime.now().strftime('%Y-%m-%d')}.html"
        console.print(f"[bold green]HTML report generated: {Path(output) / filename}[/]")
    else:
        from stockscout.reports.markdown import generate_markdown_report
        md = generate_markdown_report(conn, output_path=output)
        filename = f"weekly_screen_{datetime.now().strftime('%Y-%m-%d')}.md"
        console.print(f"[bold green]Markdown report generated: {Path(output) / filename}[/]")

    conn.close()


@app.command()
def score(ticker: str = typer.Argument(..., help="Ticker symbol to score")):
    """Score a single company."""
    from stockscout.core.scoring import score_company
    from stockscout.data.yfinance_ import fetch_yfinance
    from stockscout.core.models import CompanyProfile, CompanyTier, SupplyChainLayer

    settings = get_settings()
    conn = get_connection(settings.db_path)
    init_db(conn)

    t = ticker.upper()

    # Check if company is in universe
    company = get_company(conn, t)
    if not company:
        console.print(f"[red]Ticker {t} not found in universe.[/]")
        console.print("[dim]Run `stockscout run` first to populate the database.[/]")
        conn.close()
        return

    # Fetch fresh data
    yf_data = asyncio.run(fetch_yfinance(t))
    if not yf_data:
        console.print(f"[red]Could not fetch data for {t}.[/]")
        conn.close()
        return

    # Update profile with fresh data
    company.market_cap_usd = yf_data.market_cap_usd or company.market_cap_usd
    company.revenue_growth_yoy_pct = yf_data.revenue_growth_yoy_pct or 0
    company.last_updated = datetime.now()

    # Score
    result = score_company(profile=company)

    table = Table(title=f"Score Report: {t}", show_header=True)
    table.add_column("Signal", style="cyan")
    table.add_column("Score", justify="right", style="green")
    table.add_column("Max", justify="right", style="dim")
    table.add_row("Revenue Acceleration", f"{result.revenue_acceleration:.0f}", "25")
    table.add_row("Hyperscaler Mention", f"{result.hyperscaler_mention:.0f}", "25")
    table.add_row("Index Graduation", f"{result.index_graduation:.0f}", "25")
    table.add_row("Bottleneck Relevance", f"{result.bottleneck_relevance:.0f}", "25")
    table.add_row("Strategic Investment", f"{result.strategic_investment_bonus:.0f}", "25")
    table.add_row("[bold]Fundamentals[/]", f"[bold]{result.fundamentals:.0f}[/]", "[bold]100[/]")
    table.add_row("Credibility Multiplier", f"{result.credibility_multiplier:.2f}x", "1.5x")
    table.add_row("[bold green]Final Score[/]", f"[bold green]{result.final_score:.1f}[/]", "[bold]187.5[/]")
    table.add_row("Classification", result.classification, "")
    console.print(table)

    conn.close()


@app.command()
def credibility(ticker: str = typer.Argument(..., help="Ticker symbol")):
    """Smart money credibility report for a company."""
    settings = get_settings()
    conn = get_connection(settings.db_path)
    init_db(conn)

    t = ticker.upper()

    # Check if company exists
    company = get_company(conn, t)
    if not company:
        console.print(f"[red]Ticker {t} not found in universe.[/]")
        conn.close()
        return

    # Fetch holders and trades
    holders = get_institutional_holders(conn, t)
    trades = get_insider_trades(conn, t, days=90)

    if not holders and not trades:
        console.print(f"[yellow]No credibility data available for {t}.[/]")
        console.print("[dim]Run `stockscout run` first to fetch 13F and Form 4 data.[/]")
        conn.close()
        return

    # Build profile
    from stockscout.credibility.multiplier import build_credibility_profile, format_credibility_report
    from stockscout.core.models import InstitutionalHolder, InsiderTrade, InvestorTier

    inst_holders = []
    for h in holders:
        inst_holders.append(InstitutionalHolder(
            manager_name=h["manager_name"],
            manager_cik=h["manager_cik"],
            tier=InvestorTier(h["investor_tier"]),
            shares_held=h["shares_held"] or 0,
            value_usd=h["value_usd"] or 0,
            pct_of_portfolio=h["pct_of_portfolio"] or 0,
            quarter_change_pct=h["quarter_change_pct"] or 0,
            period=h["period"],
            filing_date=datetime.fromisoformat(h["filing_date"]) if h["filing_date"] else datetime.now(),
        ))

    insider_trades = []
    for tr in trades:
        insider_trades.append(InsiderTrade(
            insider_name=tr["insider_name"],
            role=tr["role"],
            is_officer=bool(tr["is_officer"]),
            is_director=bool(tr["is_director"]),
            is_ten_pct_owner=bool(tr["is_ten_pct_owner"]),
            transaction_type=tr["transaction_type"],
            is_10b5_1_plan=bool(tr["is_10b5_1_plan"]),
            shares=tr["shares"] or 0,
            price_per_share=tr["price_per_share"] or 1.0,
            total_value_usd=tr["total_value_usd"] or 1.0,
            shares_remaining_after=tr["shares_remaining_after"] or 0,
            filed_at=datetime.fromisoformat(tr["filed_at"]) if tr["filed_at"] else datetime.now(),
        ))

    profile = build_credibility_profile(t, inst_holders, insider_trades)
    report_text = format_credibility_report(profile)
    console.print(Panel(report_text, title=f"Credibility Report: {t}", border_style="blue"))

    conn.close()


@app.command()
def watch(
    action: str = typer.Argument(..., help="add, remove, or list"),
    ticker: str = typer.Argument(None, help="Ticker symbol (for add/remove)"),
):
    """Manage watchlist."""
    settings = get_settings()
    conn = get_connection(settings.db_path)
    init_db(conn)

    action = action.lower()

    if action == "add":
        if not ticker:
            console.print("[red]Please provide a ticker symbol.[/]")
            conn.close()
            return
        t = ticker.upper()
        company = get_company(conn, t)
        if not company:
            console.print(f"[yellow]Warning: {t} is not in the current universe.[/]")
            console.print("[dim]Added anyway — it will appear in reports once data is fetched.[/]")
        add_to_watchlist(conn, t)
        console.print(f"[bold green]Added {t} to watchlist.[/]")

    elif action == "remove":
        if not ticker:
            console.print("[red]Please provide a ticker symbol.[/]")
            conn.close()
            return
        t = ticker.upper()
        remove_from_watchlist(conn, t)
        console.print(f"[bold green]Removed {t} from watchlist.[/]")

    elif action == "list":
        watchlist = get_watchlist(conn)
        if not watchlist:
            console.print("[dim]Watchlist is empty.[/]")
        else:
            table = Table(title="Watchlist", show_header=True)
            table.add_column("Ticker", style="cyan")
            table.add_column("Name", style="white")
            table.add_column("Latest Score", justify="right", style="green")
            for t in watchlist:
                company = get_company(conn, t)
                name = company.name if company else "Unknown"
                scores = get_score_history(conn, t, limit=1)
                score_val = f"{scores[0]['final_score']:.1f}" if scores else "—"
                table.add_row(t, name, score_val)
            console.print(table)

    else:
        console.print(f"[red]Unknown action: {action}. Use add, remove, or list.[/]")

    conn.close()


@app.command()
def status():
    """Health check and data freshness report."""
    settings = get_settings()
    conn = get_connection(settings.db_path)
    init_db(conn)

    console.print("[bold]StockScout v0.1.0[/]\n")

    # Database status
    company_count = conn.execute("SELECT COUNT(*) as c FROM companies").fetchone()["c"]
    score_count = conn.execute("SELECT COUNT(*) as c FROM scores").fetchone()["c"]
    signal_count = conn.execute("SELECT COUNT(*) as c FROM signals").fetchone()["c"]
    run_count = conn.execute("SELECT COUNT(*) as c FROM pipeline_runs").fetchone()["c"]

    table = Table(title="Database Status", show_header=True)
    table.add_column("Metric", style="cyan")
    table.add_column("Count", justify="right", style="green")
    table.add_row("Companies in universe", str(company_count))
    table.add_row("Scores recorded", str(score_count))
    table.add_row("Signals detected", str(signal_count))
    table.add_row("Pipeline runs", str(run_count))
    console.print(table)

    # Data freshness
    console.print()
    freshness = get_freshness_report(conn)
    if freshness["total_events"] > 0:
        ft = Table(title="Data Freshness", show_header=True)
        ft.add_column("Metric", style="cyan")
        ft.add_column("Value", style="yellow")
        ft.add_row("Earnings events tracked", str(freshness["total_events"]))
        ft.add_row("Transcripts analysed", str(freshness["transcripts_analysed"]))
        ft.add_row("Upcoming this week", str(freshness["upcoming_this_week"]))
        ft.add_row("Stale transcripts", str(freshness["stale_transcripts"]))
        console.print(ft)

        if freshness["stale_transcripts"] > 0:
            console.print(f"[yellow]⚠ {freshness['stale_transcripts']} stale transcripts (>{freshness['stale_threshold_days']} days)[/]")
        if freshness["upcoming_this_week"] > 0:
            console.print(f"[blue]📅 {freshness['upcoming_this_week']} companies reporting this week: {', '.join(freshness['upcoming_tickers'][:5])}[/]")

    # Macro health
    console.print()
    macro = get_latest_assessment(conn)
    if macro:
        console.print(Panel(
            f"Status: {macro.thesis_status.title()} | "
            f"Total Capex: ${macro.total_forward_capex_usd / 1e9:.1f}B | "
            f"QoQ: {macro.change_qoq_pct:+.1f}%",
            title="Macro Thesis Health",
            border_style="blue",
        ))
        if macro.circuit_breaker_triggered:
            console.print("[bold red]⚠ CIRCUIT BREAKER ACTIVE[/]")

    # Last run
    console.print()
    last_run = conn.execute(
        "SELECT * FROM pipeline_runs ORDER BY run_timestamp DESC LIMIT 1"
    ).fetchone()
    if last_run:
        console.print(f"[dim]Last run: {last_run['run_id']} at {last_run['run_timestamp']} "
                       f"({last_run['duration_seconds']:.1f}s, {last_run['candidates_found']} candidates)[/]")

    # Config status
    console.print()
    console.print(f"[dim]FMP API key: {'✓ configured' if settings.fmp_api_key else '✗ not set'}[/]")
    console.print(f"[dim]Database: {settings.db_path}[/]")
    console.print(f"[dim]LLM model: {settings.llm.model} via {settings.llm.provider}[/]")

    conn.close()


@app.command()
def mcp():
    """Start the MCP server (stdio transport)."""
    from stockscout.mcp.server import main
    console.print("[dim]Starting MCP server on stdio...[/]")
    main()


@app.command()
def web(
    port: int = typer.Option(8000, "--port", help="Port number"),
):
    """Start the web dashboard."""
    console.print(f"[yellow]Web dashboard not yet implemented (planned for v0.3).[/]")
    console.print(f"[dim]Would serve on port {port}.[/]")


@app.command()
def init():
    """First-run setup — create config directory and seed database."""
    settings = get_settings()

    # Create config directory
    config_dir = Path.home() / ".stockscout"
    config_dir.mkdir(parents=True, exist_ok=True)

    # Initialize database
    conn = get_connection(settings.db_path)
    init_db(conn)

    # Seed smart money investors
    seed_investors(conn)

    # Seed curated universe
    from stockscout.data.universe import CURATED_UNIVERSE
    from stockscout.core.models import CompanyProfile
    from stockscout.db.queries import upsert_company

    seeded = 0
    for ticker, name, layer, secondary, tier in CURATED_UNIVERSE:
        profile = CompanyProfile(
            ticker=ticker,
            name=name,
            tier=tier,
            layer=layer,
            secondary_layer=secondary,
            market_cap_usd=1e9,  # placeholder — updated on first pipeline run
            revenue_ttm_usd=0,
            revenue_growth_yoy_pct=0,
            last_updated=datetime.now(),
        )
        upsert_company(conn, profile)
        seeded += 1

    conn.close()

    console.print(f"[bold green]StockScout initialized![/]")
    console.print(f"  Config dir: {config_dir}")
    console.print(f"  Database: {settings.db_path}")
    console.print(f"  Companies seeded: {seeded}")
    console.print(f"  Smart money investors: {len(CURATED_UNIVERSE)}")
    console.print(f"\n[dim]Next: Run `stockscout run` to fetch data and score companies.[/]")
