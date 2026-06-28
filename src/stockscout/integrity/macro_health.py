"""Macro thesis circuit breaker — aggregate hyperscaler capex tracking.

Per US-16: Pipeline tracks aggregate forward capex guidance from the
6 monitored hyperscalers (Nvidia, Microsoft, Amazon, Alphabet, Meta, Oracle).
If combined capex guidance drops >15% QoQ, all reports are flagged with
a prominent macro warning. Individual stock scores are annotated but
NOT suppressed — the user decides.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from stockscout.core.models import MacroThesisHealth
from stockscout.db.queries import insert_macro_health, get_latest_macro_health


# The 6 monitored hyperscalers whose capex guidance drives the macro thesis
HYPERSCALERS = ["NVDA", "MSFT", "AMZN", "GOOGL", "META", "ORCL"]

# Thresholds per PRD §4.3 and US-16
CIRCUIT_BREAKER_THRESHOLD = -15.0   # >15% QoQ drop = circuit breaker
WARNING_THRESHOLD = -5.0            # >5% QoQ drop = warning
CAUTION_THRESHOLD = 0.0             # Any decline = caution


def assess_thesis_health(
    current_capex: dict[str, float],
    prior_quarter_capex: dict[str, float] | None = None,
    prior_total: float | None = None,
) -> MacroThesisHealth:
    """Assess macro thesis health from aggregate hyperscaler capex guidance.

    Args:
        current_capex: {ticker: forward_capex_usd} for current quarter
        prior_quarter_capex: {ticker: capex_usd} from prior quarter (optional)
        prior_total: Total prior quarter capex (alternative to prior_quarter_capex)
    """
    total_current = sum(current_capex.values())

    if prior_quarter_capex is not None:
        total_prior = sum(prior_quarter_capex.values())
    elif prior_total is not None:
        total_prior = prior_total
    else:
        # No prior data — can't compute change, assume healthy
        total_prior = total_current

    if total_prior > 0:
        change_pct = ((total_current - total_prior) / total_prior) * 100
    else:
        change_pct = 0.0

    status = _compute_status(change_pct)
    circuit_breaker = change_pct <= CIRCUIT_BREAKER_THRESHOLD

    return MacroThesisHealth(
        assessment_date=datetime.now(),
        hyperscaler_capex=current_capex,
        total_forward_capex_usd=total_current,
        prior_quarter_capex_usd=total_prior,
        change_qoq_pct=round(change_pct, 2),
        thesis_status=status,
        circuit_breaker_triggered=circuit_breaker,
    )


def _compute_status(change_pct: float) -> str:
    """Map QoQ change percentage to thesis status label."""
    if change_pct <= CIRCUIT_BREAKER_THRESHOLD:
        return "circuit_breaker"
    elif change_pct <= WARNING_THRESHOLD:
        return "warning"
    elif change_pct <= CAUTION_THRESHOLD:
        return "caution"
    return "healthy"


def should_annotate_scores(macro: MacroThesisHealth) -> bool:
    """Check if individual stock scores should be annotated with macro risk.

    Returns True when thesis is deteriorating (warning or worse).
    Scores are annotated, never suppressed.
    """
    return macro.thesis_status in ("warning", "circuit_breaker")


def format_macro_report(macro: MacroThesisHealth) -> str:
    """Format a human-readable macro thesis health report."""
    lines = [
        f"Macro Thesis Health Report",
        f"{'=' * 40}",
        f"Status: {_status_label(macro.thesis_status)}",
        f"Total Forward Capex: ${macro.total_forward_capex_usd / 1e9:.1f}B",
    ]

    if macro.prior_quarter_capex_usd is not None:
        lines.append(f"Prior Quarter Capex: ${macro.prior_quarter_capex_usd / 1e9:.1f}B")
        lines.append(f"QoQ Change: {macro.change_qoq_pct:+.1f}%")

    if macro.circuit_breaker_triggered:
        lines.append("")
        lines.append("⚠ CIRCUIT BREAKER ACTIVE")
        lines.append("  Aggregate hyperscaler capex guidance dropped >15% QoQ.")
        lines.append("  Individual stock scores are annotated with macro risk.")
        lines.append("  Review macro foundation before acting on stock signals.")

    if macro.hyperscaler_capex:
        lines.append("")
        lines.append("Per-Hyperscaler Breakdown:")
        for ticker, capex in sorted(
            macro.hyperscaler_capex.items(), key=lambda x: x[1], reverse=True
        ):
            lines.append(f"  {ticker}: ${capex / 1e9:.1f}B")

    return "\n".join(lines)


def _status_label(status: str) -> str:
    """Human-readable status label with emoji."""
    labels = {
        "healthy": "🟢 Healthy",
        "caution": "🟡 Caution",
        "warning": "🟠 Warning",
        "circuit_breaker": "🔴 Circuit Breaker",
    }
    return labels.get(status, status)


def save_assessment(
    conn: sqlite3.Connection,
    macro: MacroThesisHealth,
) -> None:
    """Persist a macro thesis health assessment to the database."""
    insert_macro_health(conn, macro)


def get_latest_assessment(conn: sqlite3.Connection) -> MacroThesisHealth | None:
    """Get the most recent macro thesis health snapshot from DB."""
    row = get_latest_macro_health(conn)
    if not row:
        return None

    import json
    return MacroThesisHealth(
        assessment_date=datetime.fromisoformat(row["assessment_date"]),
        hyperscaler_capex=json.loads(row["hyperscaler_capex_json"]),
        total_forward_capex_usd=row["total_forward_capex_usd"],
        prior_quarter_capex_usd=row["prior_quarter_capex_usd"],
        change_qoq_pct=row["change_qoq_pct"],
        thesis_status=row["thesis_status"],
        circuit_breaker_triggered=bool(row["circuit_breaker_triggered"]),
    )
