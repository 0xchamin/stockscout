"""Deterministic screening filters for StockScout.

These functions decide which companies enter the scoring pipeline.
All logic is deterministic — no LLM involvement.
"""

from stockscout.core.models import CompanyProfile, CompanyTier, SupplyChainLayer


# ── Thresholds ─────────────────────────────────────────────────────────

MIN_MARKET_CAP_TIER_2 = 1e9       # $1B
MAX_MARKET_CAP_TIER_2 = 15e9      # $15B
MIN_REVENUE_GROWTH_YOY = 15.0     # 15% — below this is not interesting
REVENUE_GROWTH_STRONG = 30.0      # 30% — primary screening threshold
MIN_MARKET_CAP_DISCOVERY = 300e6  # $300M — floor for broad market sweep


def passes_market_cap_filter(
    profile: CompanyProfile,
    tier: CompanyTier = CompanyTier.TIER_2,
) -> bool:
    """Check if a company's market cap is within the tier's range."""
    mc = profile.market_cap_usd
    match tier:
        case CompanyTier.TIER_1:
            return mc >= MAX_MARKET_CAP_TIER_2
        case CompanyTier.TIER_2:
            return MIN_MARKET_CAP_TIER_2 <= mc < MAX_MARKET_CAP_TIER_2
        case CompanyTier.TIER_3:
            return mc < MIN_MARKET_CAP_TIER_2
    return False


def passes_revenue_filter(
    profile: CompanyProfile,
    min_growth: float = MIN_REVENUE_GROWTH_YOY,
) -> bool:
    """Check if a company's revenue growth meets the threshold."""
    return profile.revenue_growth_yoy_pct >= min_growth


def passes_sector_filter(
    profile: CompanyProfile,
    allowed_layers: list[SupplyChainLayer] | None = None,
) -> bool:
    """Check if a company is in an allowed supply chain layer.

    If allowed_layers is None, all AI infrastructure layers are accepted.
    Checks both primary and secondary layers.
    """
    if allowed_layers is None:
        return True  # All layers in the universe are valid

    if profile.layer in allowed_layers:
        return True
    if profile.secondary_layer is not None and profile.secondary_layer in allowed_layers:
        return True
    return False


def is_screening_candidate(
    profile: CompanyProfile,
    min_revenue_growth: float = REVENUE_GROWTH_STRONG,
    allowed_layers: list[SupplyChainLayer] | None = None,
) -> bool:
    """Full screening filter for Tier 2 candidates.

    A company passes if:
    1. It's in the Tier 2 market cap range ($1B–$15B)
    2. Revenue growth ≥ threshold (default 30% YoY)
    3. It's in an allowed supply chain layer (if specified)
    """
    if profile.tier != CompanyTier.TIER_2:
        return False
    if not passes_market_cap_filter(profile, CompanyTier.TIER_2):
        return False
    if not passes_revenue_filter(profile, min_revenue_growth):
        return False
    if not passes_sector_filter(profile, allowed_layers):
        return False
    return True


def filter_candidates(
    profiles: list[CompanyProfile],
    min_revenue_growth: float = REVENUE_GROWTH_STRONG,
    allowed_layers: list[SupplyChainLayer] | None = None,
) -> list[CompanyProfile]:
    """Filter a list of company profiles to screening candidates."""
    return [
        p for p in profiles
        if is_screening_candidate(p, min_revenue_growth, allowed_layers)
    ]


def get_tier_1_companies(profiles: list[CompanyProfile]) -> list[CompanyProfile]:
    """Return all Tier 1 companies (for signal source monitoring)."""
    return [p for p in profiles if p.tier == CompanyTier.TIER_1]


def get_discovery_companies(profiles: list[CompanyProfile]) -> list[CompanyProfile]:
    """Return all Tier 3 companies (discovery queue, observation only)."""
    return [p for p in profiles if p.tier == CompanyTier.TIER_3]
