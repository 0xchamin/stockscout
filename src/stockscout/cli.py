"""StockScout CLI — entry point for all commands."""

import typer
from rich.console import Console

app = typer.Typer(
    name="stockscout",
    help="AI-powered stock screening for AI infrastructure investments.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def run():
    """Run the full pipeline: fetch → screen → score → report."""
    console.print("[bold green]StockScout pipeline starting...[/]")
    console.print("[yellow]Not yet implemented.[/]")


@app.command()
def screen():
    """Run screening only (no report generation)."""
    console.print("[yellow]Not yet implemented.[/]")


@app.command()
def report(
    fmt: str = typer.Option("md", "--format", help="Output format: html or md"),
    output: str = typer.Option("./reports", "--output", help="Output directory"),
):
    """Generate report from latest screening data."""
    console.print(f"[yellow]Report generation ({fmt}) not yet implemented.[/]")


@app.command()
def score(ticker: str = typer.Argument(..., help="Ticker symbol to score")):
    """Score a single company."""
    console.print(f"[yellow]Scoring {ticker} not yet implemented.[/]")


@app.command()
def credibility(ticker: str = typer.Argument(..., help="Ticker symbol")):
    """Smart money credibility report for a company."""
    console.print(f"[yellow]Credibility report for {ticker} not yet implemented.[/]")


@app.command()
def watch(
    action: str = typer.Argument(..., help="add, remove, or list"),
    ticker: str = typer.Argument(None, help="Ticker symbol (for add/remove)"),
):
    """Manage watchlist."""
    console.print(f"[yellow]Watchlist {action} not yet implemented.[/]")


@app.command()
def status():
    """Health check and data freshness report."""
    console.print(f"[bold]StockScout v0.1.0[/]")
    console.print("[yellow]Status check not yet implemented.[/]")


@app.command()
def mcp():
    """Start the MCP server (stdio transport)."""
    console.print("[yellow]MCP server not yet implemented.[/]")


@app.command()
def web(port: int = typer.Option(8000, "--port", help="Port number")):
    """Start the web dashboard."""
    console.print(f"[yellow]Web dashboard on port {port} not yet implemented.[/]")
