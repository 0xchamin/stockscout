"""Deterministic scoring functions for the StockScout multi-signal framework.

Signals 1 (revenue) and 3 (index graduation) are fully deterministic.
Signals 2 (hyperscaler mention) and 4 (bottleneck) are LLM-powered in v0.2;
v0.1 uses keyword matching placeholders.
Signal 5 (credibility) is a multiplier derived from CredibilityProfile.
Signal 6 (strategic investment) is deterministic from structured SEC data.
"""

from datetime import datetime

from stockscout.core.models import (
    CompanyProfile,
    CompositeScore,
    CredibilityProfile,
    StrategicInvestment,
    StrategicInvestmentType,
)
from stockscout.core.layers import LAYER_DEFINITIONS, SupplyChainLayer


# ── Signal 1: Revenue Acceleration (0–25) ──────────────────────────────

def score_revenue_acceleration(
    revenue_growth_yoy_pct: float,
    revenue_growth_qoq_pct: float | None = None,
    in_target_sector: bool = True,
) -> float:
    """Score revenue acceleration signal (deterministic).

    Args:
        revenue_growth_yoy_pct: Year-over-year revenue growth percentage.
        revenue_growth_qoq_pct: Quarter-over-quarter growth (for acceleration check).
        in_target_sector: Whether the company is in an AI infrastructure sector.
    """
    if revenue_growth_yoy_pct > 50:
        return 25.0
    if revenue_growth_yoy_pct >= 30:
        return 20.0
    if revenue_growth_qoq_pct is not None and revenue_growth_qoq_pct > 0:
        # Growth accelerating QoQ even if below 30% YoY
        return 15.0
    if in_target_sector and revenue_growth_yoy_pct >= 15:
        return 10.0
    return 0.0


# ── Signal 3: Index Graduation Proximity (0–25) ────────────────────────

def score_index_graduation(
    in_sp500: bool,
    in_sp400: bool,
    in_sp600: bool,
    market_cap_usd: float,
    market_cap_growth_yoy_pct: float | None = None,
    in_nasdaq100: bool = False,
) -> float:
    """Score index graduation proximity signal (deterministic).

    S&P 500 minimum inclusion threshold is ~$15B (approximate).
    S&P MidCap 400 minimum is ~$5B (approximate).
    """
    if in_sp500:
        return 0.0  # Already graduated — no alpha left in this signal

    if in_sp400 and market_cap_usd >= 12e9:
        # MidCap 400 approaching S&P 500 threshold
        return 25.0

    if in_sp600 and market_cap_usd >= 4e9:
        # SmallCap 600 approaching MidCap 400 threshold
        return 20.0

    if in_nasdaq100:
        # Recently joined Nasdaq-100 — S&P 500 candidate
        return 20.0

    if market_cap_growth_yoy_pct is not None and market_cap_growth_yoy_pct > 50:
        # Strong trajectory toward graduation
        return 15.0

    return 0.0


# ── Signal 4: Bottleneck Relevance (0–25) — v0.1 keyword placeholder ───

def score_bottleneck_relevance(
    layer: SupplyChainLayer,
    secondary_layer: SupplyChainLayer | None = None,
    sole_source: bool = False,
    keyword_hits: list[str] | None = None,
) -> float:
    """Score bottleneck relevance signal.

    v0.1: deterministic based on layer bottleneck status + keyword matching.
    v0.2: LLM-powered from earnings transcript analysis replaces this.
    """
    layers_to_check = [layer]
    if secondary_layer is not None:
        layers_to_check.append(secondary_layer)

    # Check if any of the company's layers has active bottlenecks
    has_active_bottleneck = any(
        bool(LAYER_DEFINITIONS[l]["current_bottlenecks"])
        for l in layers_to_check
    )

    if keyword_hits and sole_source:
        # Company's specific product solves a named bottleneck
        return 25.0
    if keyword_hits:
        # Company named in context of a bottleneck
        return 20.0
    if sole_source:
        # Sole-source or limited-competition position
        return 15.0
    if has_active_bottleneck:
        # Company is in a layer with active bottleneck mentions
        return 20.0
    return 0.0


# ── Signal 6: Strategic Investment Bonus (0–25) ───────────────────────

def score_strategic_investment_bonus(
    investments: list[StrategicInvestment],
) -> float:
    """Score strategic investment bonus from Tier 1 company engagements.

    Multiple Tier 1 companies investing in the same target adds +5 (stacks).
    """
    if not investments:
        return 0.0

    score = 0.0
    unique_investors: set[str] = set()

    for inv in investments:
        unique_investors.add(inv.investor_ticker)
        match inv.investment_type:
            case StrategicInvestmentType.EQUITY_STAKE | StrategicInvestmentType.ACQUISITION:
                score = max(score, 25.0)
            case StrategicInvestmentType.SUPPLY_AGREEMENT:
                score = max(score, 20.0)
            case StrategicInvestmentType.PARTNERSHIP | StrategicInvestmentType.VENTURE_INVESTMENT:
                score = max(score, 15.0)

    # Convergence bonus: multiple Tier 1 investors
    if len(unique_investors) >= 2:
        score = min(score + 5.0, 25.0)

    return score


# ── Signal 5: Credibility Multiplier ───────────────────────────────────

def calculate_credibility_multiplier(
    credibility: CredibilityProfile,
) -> float:
    """Calculate the credibility multiplier from a CredibilityProfile.

    Formula: 1.0 + institutional_contribution + insider_contribution
    Clamped to [0.8, 1.5].
    """
    multiplier = 1.0 + credibility.institutional_contribution + credibility.insider_contribution
    return max(0.8, min(1.5, multiplier))


# ── Composite Scoring ──────────────────────────────────────────────────

def score_company(
    profile: CompanyProfile,
    revenue_growth_qoq_pct: float | None = None,
    market_cap_growth_yoy_pct: float | None = None,
    hyperscaler_mention_score: float = 0.0,  # v0.1 placeholder, LLM in v0.2
    bottleneck_keyword_hits: list[str] | None = None,
    sole_source: bool = False,
    strategic_investments: list[StrategicInvestment] | None = None,
    credibility: CredibilityProfile | None = None,
    signals_used: list[str] | None = None,
) -> CompositeScore:
    """Compute the full composite score for a Tier 2 company.

    This is the main entry point for scoring. All signal sub-scores are
    computed deterministically except Signal 2 (hyperscaler mention) which
    is passed in from the NLP layer in v0.2.
    """
    # Signal 1: Revenue acceleration
    revenue_score = score_revenue_acceleration(
        revenue_growth_yoy_pct=profile.revenue_growth_yoy_pct,
        revenue_growth_qoq_pct=revenue_growth_qoq_pct,
        in_target_sector=True,  # All universe companies are in target sectors
    )

    # Signal 2: Hyperscaler mention (passed in from NLP or placeholder)
    mention_score = min(hyperscaler_mention_score, 25.0)

    # Signal 3: Index graduation
    graduation_score = score_index_graduation(
        in_sp500=profile.in_sp500,
        in_sp400=profile.in_sp400,
        in_sp600=profile.in_sp600,
        market_cap_usd=profile.market_cap_usd,
        market_cap_growth_yoy_pct=market_cap_growth_yoy_pct,
    )

    # Signal 4: Bottleneck relevance
    bottleneck_score = score_bottleneck_relevance(
        layer=profile.layer,
        secondary_layer=profile.secondary_layer,
        sole_source=sole_source,
        keyword_hits=bottleneck_keyword_hits,
    )

    # Signal 6: Strategic investment bonus
    bonus_score = score_strategic_investment_bonus(strategic_investments or [])

    # Signal 5: Credibility multiplier
    if credibility is not None:
        multiplier = calculate_credibility_multiplier(credibility)
    else:
        multiplier = 1.0

    return CompositeScore(
        ticker=profile.ticker,
        revenue_acceleration=revenue_score,
        hyperscaler_mention=mention_score,
        index_graduation=graduation_score,
        bottleneck_relevance=bottleneck_score,
        strategic_investment_bonus=bonus_score,
        credibility_multiplier=multiplier,
        scored_at=datetime.now(),
        signals_used=signals_used or [],
    )
