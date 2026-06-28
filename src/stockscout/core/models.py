"""Pydantic schemas — the single source of truth for StockScout.

All scoring, screening, DB schema, MCP tool descriptions, and MCP resources
derive from these models. Changes here propagate everywhere.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


# ── Enums ──────────────────────────────────────────────────────────────

class SupplyChainLayer(str, Enum):
    """The 8 AI infrastructure supply chain layers."""
    CHIPS = "chips_compute"
    MEMORY = "memory_packaging"
    CONNECTIVITY = "connectivity_optical"
    POWER = "power_energy"
    COOLING = "cooling_thermal"
    INFRASTRUCTURE = "physical_infrastructure"
    SOFTWARE = "data_software"
    INFERENCE = "inference_hardware"


class CompanyTier(int, Enum):
    """Three company tiers with distinct screening approaches."""
    TIER_1 = 1  # Established leaders (>$15B) — signal source + entry point monitoring
    TIER_2 = 2  # Growth inflection ($1B–$15B) — primary screening tier
    TIER_3 = 3  # Discovery queue (<$1B or newly detected) — observation only


class SignalType(str, Enum):
    """Types of signals the pipeline can detect."""
    REVENUE_ACCELERATION = "revenue_acceleration"
    HYPERSCALER_MENTION = "hyperscaler_mention"
    BOTTLENECK_DETECTED = "bottleneck_detected"
    INDEX_GRADUATION = "index_graduation"
    CAPEX_SIGNAL = "capex_signal"
    SMART_MONEY_ACCUMULATION = "smart_money_accumulation"
    INSIDER_PURCHASE = "insider_purchase"
    INSIDER_SELLING = "insider_selling"
    STRATEGIC_INVESTMENT = "strategic_investment"
    STRATEGIC_PARTNERSHIP = "strategic_partnership"
    STRATEGIC_ACQUISITION = "strategic_acquisition"


class StrategicInvestmentType(str, Enum):
    """How a Tier 1 company engages with a smaller company."""
    EQUITY_STAKE = "equity_stake"
    SUPPLY_AGREEMENT = "supply_agreement"
    PARTNERSHIP = "partnership"
    VENTURE_INVESTMENT = "venture_investment"
    ACQUISITION = "acquisition"


class InvestorTier(str, Enum):
    """Smart money investor classification."""
    TIER_1 = "tier_1"   # Proven track record (Founders Fund, ARK, Berkshire, etc.)
    TIER_2 = "tier_2"   # Notable but less consistent
    GENERAL = "general"  # Other 13F filers


class DiscoverySource(str, Enum):
    """How a company entered the discovery queue."""
    DELTA_13F = "13f_delta_scan"
    MARKET_SWEEP = "broad_market_sweep"
    EARNINGS_ENTITY = "earnings_entity_extraction"
    IPO_MONITOR = "ipo_s1_filing"
    TIER_1_STRATEGIC = "tier_1_strategic_investment"
    MANUAL = "manual_addition"

# ── Company & Financials ───────────────────────────────────────────────

class CompanyProfile(BaseModel):
    """A tracked company in the StockScout universe."""
    ticker: str = Field(..., pattern=r'^[A-Z]{1,5}$')
    name: str
    tier: CompanyTier
    layer: SupplyChainLayer
    secondary_layer: SupplyChainLayer | None = None
    sector: str | None = None
    market_cap_usd: float = Field(..., gt=0)
    revenue_ttm_usd: float = Field(..., ge=0)
    revenue_growth_yoy_pct: float = Field(..., ge=-100, le=10000)
    reporting_currency: str = Field(default="USD")
    in_sp500: bool = False
    in_sp400: bool = False
    in_sp600: bool = False
    last_updated: datetime

    @field_validator('market_cap_usd')
    @classmethod
    def market_cap_plausible(cls, v: float) -> float:
        if v > 5e12:
            raise ValueError(f'Market cap {v} exceeds plausibility threshold ($5T)')
        return v

    @property
    def computed_tier(self) -> CompanyTier:
        """Auto-classify tier based on market cap."""
        if self.market_cap_usd >= 15e9:
            return CompanyTier.TIER_1
        elif self.market_cap_usd >= 1e9:
            return CompanyTier.TIER_2
        return CompanyTier.TIER_3


class FinancialSnapshot(BaseModel):
    """One quarter of financial data for a company."""
    ticker: str
    period: str  # '2026-Q1'
    revenue_usd: float = Field(..., ge=0)
    revenue_growth_yoy_pct: float = Field(..., ge=-100, le=10000)
    gross_margin_pct: float | None = None
    market_cap_usd: float | None = None
    pe_ratio: float | None = None
    ps_ratio: float | None = None
    fetched_at: datetime
    source: str  # 'yfinance', 'fmp', 'edgar'


# ── Signals ────────────────────────────────────────────────────────────

class Signal(BaseModel):
    """A single signal detected by the pipeline."""
    signal_type: SignalType
    ticker: str
    detected_at: datetime
    source_document: str
    source_excerpt: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    metadata: dict = Field(default_factory=dict)

# ── Scoring ────────────────────────────────────────────────────────────

class CompositeScore(BaseModel):
    """Tier 2 composite scoring — the core screening output.

    Formula (Option A):
        fundamentals = revenue + mention + graduation + bottleneck  (0–100)
        base = fundamentals + strategic_bonus                        (0–125)
        final = base × credibility_multiplier                        (0–187.5)
    """
    ticker: str
    revenue_acceleration: float = Field(..., ge=0, le=25)
    hyperscaler_mention: float = Field(..., ge=0, le=25)
    index_graduation: float = Field(..., ge=0, le=25)
    bottleneck_relevance: float = Field(..., ge=0, le=25)
    strategic_investment_bonus: float = Field(0, ge=0, le=25)
    credibility_multiplier: float = Field(1.0, ge=0.8, le=1.5)
    scored_at: datetime
    signals_used: list[str] = Field(default_factory=list)

    @property
    def fundamentals(self) -> float:
        """Sum of the four core signals (0–100)."""
        return (
            self.revenue_acceleration
            + self.hyperscaler_mention
            + self.index_graduation
            + self.bottleneck_relevance
        )

    @property
    def base_score(self) -> float:
        """Fundamentals + strategic bonus (0–125)."""
        return self.fundamentals + self.strategic_investment_bonus

    @property
    def final_score(self) -> float:
        """Base score × credibility multiplier (0–187.5)."""
        return round(self.base_score * self.credibility_multiplier, 2)

    @property
    def classification(self) -> str:
        """Human-readable score classification."""
        s = self.final_score
        if s >= 120:
            return "exceptional"
        elif s >= 80:
            return "strong"
        elif s >= 50:
            return "watchlist"
        elif s >= 25:
            return "emerging"
        return "no_signal"


# ── Credibility (Signal 5) ─────────────────────────────────────────────

class InstitutionalHolder(BaseModel):
    """An institutional holder from SEC 13F filings."""
    manager_name: str
    manager_cik: str
    tier: InvestorTier
    shares_held: int = Field(..., ge=0)
    value_usd: float = Field(..., ge=0)
    pct_of_portfolio: float = Field(..., ge=0, le=100)
    quarter_change_pct: float  # +20% = accumulating, -20% = reducing
    period: str  # '2025-Q4'
    filing_date: datetime


class InsiderTrade(BaseModel):
    """An insider trade from SEC Form 4."""
    insider_name: str
    role: str  # 'CEO', 'CFO', 'Director', '10% Owner'
    is_officer: bool = False
    is_director: bool = False
    is_ten_pct_owner: bool = False
    transaction_type: str  # 'P' = purchase, 'S' = sale, 'M' = exercise
    is_10b5_1_plan: bool = False
    shares: int
    price_per_share: float = Field(..., gt=0)
    total_value_usd: float = Field(..., gt=0)
    shares_remaining_after: int = Field(..., ge=0)
    filed_at: datetime


class CredibilityProfile(BaseModel):
    """Smart money credibility assessment for a Tier 2 company."""
    ticker: str
    institutional_holders: list[InstitutionalHolder] = Field(default_factory=list)
    insider_trades_90d: list[InsiderTrade] = Field(default_factory=list)
    tier_1_holder_count: int = Field(0, ge=0)
    tier_1_accumulating: bool = False
    insider_sentiment: str = "neutral"  # 'buying', 'neutral', 'selling'
    institutional_contribution: float = Field(0.0, ge=-0.20, le=0.50)
    insider_contribution: float = Field(0.0, ge=-0.20, le=0.15)
    credibility_multiplier: float = Field(1.0, ge=0.8, le=1.5)
    red_flags: list[str] = Field(default_factory=list)
    assessed_at: datetime


# ── Tier 1 Valuation ───────────────────────────────────────────────────

class Tier1Valuation(BaseModel):
    """Entry point monitoring for Tier 1 established leaders."""
    ticker: str
    pe_current: float | None = None
    pe_3yr_avg: float | None = None
    pe_percentile: float | None = Field(None, ge=0, le=100)
    ps_current: float | None = None
    ps_3yr_avg: float | None = None
    ps_percentile: float | None = Field(None, ge=0, le=100)
    distance_from_52w_high_pct: float  # -30% = 30% below high
    pullback_zone: str  # 'deep_value', 'pullback', 'near_high'
    revenue_growth_direction: str  # 'accelerating', 'stable', 'decelerating'
    capex_guidance_change: str | None = None  # 'increasing', 'stable', 'decreasing'
    strategic_investments_12m: list[str] = Field(default_factory=list)
    supply_chain_mentions: list[str] = Field(default_factory=list)
    assessed_at: datetime


# ── Strategic Investments (Signal 6) ───────────────────────────────────

class StrategicInvestment(BaseModel):
    """A Tier 1 company investing in / acquiring / partnering with a smaller company."""
    id: str  # UUID
    investor_ticker: str  # Tier 1 company (e.g. NVDA, MSFT)
    target_ticker: str | None = None  # Tier 2/3 company (None if private/unknown)
    target_name: str
    investment_type: StrategicInvestmentType
    value_usd: float | None = None
    stake_pct: float | None = Field(None, ge=0, le=100)
    source_filing: str
    source_excerpt: str
    announced_at: datetime
    detected_at: datetime


# ── Data Integrity ─────────────────────────────────────────────────────

class DataReconciliation(BaseModel):
    """Tracks discrepancies between data sources for the same metric."""
    ticker: str
    metric: str  # 'revenue', 'market_cap', 'shares_outstanding'
    period: str  # '2026-Q1'
    edgar_value: float | None = None
    yfinance_value: float | None = None
    fmp_value: float | None = None
    reconciled_value: float
    discrepancy_pct: float
    is_reconciled: bool = False
    flagged: bool = False


class MacroThesisHealth(BaseModel):
    """Framework-level circuit breaker based on aggregate hyperscaler capex."""
    assessment_date: datetime
    hyperscaler_capex: dict[str, float] = Field(default_factory=dict)
    total_forward_capex_usd: float = Field(..., ge=0)
    prior_quarter_capex_usd: float | None = None
    change_qoq_pct: float = 0.0
    thesis_status: str = "healthy"
    circuit_breaker_triggered: bool = False


class CorporateAction(BaseModel):
    """Stock splits, reverse splits, and spin-offs affecting price data."""
    ticker: str
    action_type: str  # 'split', 'reverse_split', 'spinoff'
    ratio: float | None = None
    effective_date: datetime
    adjustment_applied: bool = False
    spinoff_ticker: str | None = None


class EarningsEvent(BaseModel):
    """Tracks when companies report earnings to schedule NLP analysis."""
    ticker: str
    report_date: datetime
    fiscal_quarter: str  # '2026-Q2'
    transcript_available: bool = False
    transcript_analysed: bool = False
    analysed_at: datetime | None = None


# ── Discovery ──────────────────────────────────────────────────────────

class DiscoveryCandidate(BaseModel):
    """A company in the discovery queue awaiting full scoring."""
    ticker: str = Field(..., pattern=r'^[A-Z]{1,5}$')
    name: str
    discovered_via: DiscoverySource
    discovery_detail: str
    discovered_at: datetime
    observation_ends_at: datetime
    preliminary_layer: SupplyChainLayer | None = None
    preliminary_market_cap: float | None = None
    promoted_to_universe: bool = False
    promoted_at: datetime | None = None


# ── CLI Intent (v0.2) ──────────────────────────────────────────────────

class CLIIntent(BaseModel):
    """Resolved intent from natural language CLI input."""
    command: str  # 'score', 'credibility', 'screen', etc.
    tickers: list[str] = Field(default_factory=list)
    parameters: dict = Field(default_factory=dict)
    raw_query: str
    resolution_method: str  # 'fuzzy_match', 'llm', 'exact'
    confidence: float = Field(..., ge=0.0, le=1.0)


# ── Pipeline Result ────────────────────────────────────────────────────

class ScreeningResult(BaseModel):
    """The output of a full pipeline run."""
    run_id: str
    run_timestamp: datetime
    candidates: list[CompanyProfile] = Field(default_factory=list)
    signals_detected: list[Signal] = Field(default_factory=list)
    scores: list[CompositeScore] = Field(default_factory=list)
    tier_1_valuations: list[Tier1Valuation] = Field(default_factory=list)
    credibility_profiles: list[CredibilityProfile] = Field(default_factory=list)
    strategic_investments: list[StrategicInvestment] = Field(default_factory=list)
    macro_health: MacroThesisHealth | None = None
    data_sources_used: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
