"""Credibility multiplier — combines institutional and insider contributions.

Per PRD §4.3 Signal 5:
    Multiplier = 1.0 + Institutional Contribution + Insider Contribution
    Clamped to [0.8, 1.5]
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from stockscout.core.models import CredibilityProfile, InstitutionalHolder, InsiderTrade
from stockscout.credibility.institutional import classify_institutional_contribution
from stockscout.credibility.insider import classify_insider_sentiment


def build_credibility_profile(
    ticker: str,
    holders: list[InstitutionalHolder],
    insider_trades: list[InsiderTrade],
) -> CredibilityProfile:
    """Build a full CredibilityProfile from raw 13F and Form 4 data.

    This is the main entry point for Signal 5 — takes institutional holders
    and insider trades, computes sub-signal contributions, and produces
    a CredibilityProfile with the final multiplier.
    """
    # Sub-signal A: Institutional ownership quality
    inst_contribution, tier_1_accumulating, tier_1_count, has_notable = (
        classify_institutional_contribution(holders)
    )

    # Sub-signal B: Insider trading sentiment
    sentiment, insider_contribution, red_flags = classify_insider_sentiment(insider_trades)

    # Combine into multiplier
    multiplier = 1.0 + inst_contribution + insider_contribution
    multiplier = max(0.8, min(1.5, multiplier))

    # Add red flags for institutional concerns
    if tier_1_count == 0:
        red_flags.append("No Tier 1 institutional ownership detected")

    return CredibilityProfile(
        ticker=ticker,
        institutional_holders=holders,
        insider_trades_90d=insider_trades,
        tier_1_holder_count=tier_1_count,
        tier_1_accumulating=tier_1_accumulating,
        insider_sentiment=sentiment,
        institutional_contribution=inst_contribution,
        insider_contribution=insider_contribution,
        credibility_multiplier=multiplier,
        red_flags=red_flags,
        assessed_at=datetime.now(),
    )


def get_credibility_multiplier(profile: CredibilityProfile) -> float:
    """Extract the credibility multiplier from a CredibilityProfile."""
    return profile.credibility_multiplier


def format_credibility_report(profile: CredibilityProfile) -> str:
    """Format a human-readable credibility report for CLI output."""
    lines = [
        f"Credibility Report: {profile.ticker}",
        f"{'=' * 40}",
        f"Multiplier: {profile.credibility_multiplier:.2f}x",
        f"",
        f"Institutional Ownership:",
        f"  Tier 1 holders: {profile.tier_1_holder_count}",
        f"  Accumulating: {'Yes' if profile.tier_1_accumulating else 'No'}",
        f"  Contribution: {'+' if profile.institutional_contribution >= 0 else ''}{profile.institutional_contribution:.2f}",
        f"",
        f"Insider Sentiment: {profile.insider_sentiment.title()}",
        f"  Contribution: {'+' if profile.insider_contribution >= 0 else ''}{profile.insider_contribution:.2f}",
        f"  Trades (90d): {len(profile.insider_trades_90d)}",
    ]

    if profile.red_flags:
        lines.append("")
        lines.append("Red Flags:")
        for flag in profile.red_flags:
            lines.append(f"  ⚠ {flag}")

    if profile.institutional_holders:
        lines.append("")
        lines.append("Top Holders:")
        for h in profile.institutional_holders[:5]:
            lines.append(f"  {h.manager_name} ({h.tier.value}) — ${h.value_usd:,.0f}")

    return "\n".join(lines)
