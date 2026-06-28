"""MCP resources — structured reference context for Claude/MCP hosts.

Per architecture doc Surface 3: These resources tell Claude what the
framework means. Tool descriptions say what each tool does; resources
say what the entire domain model is.

Resources are derived from core/models.py and core/layers.py wherever
possible to prevent drift between what the code does and what Claude
thinks it does.
"""

from __future__ import annotations

from stockscout.mcp.server import mcp
from stockscout.core.layers import LAYER_DEFINITIONS, format_layers_for_resource
from stockscout.core.models import CompanyTier, InvestorTier, StrategicInvestmentType


@mcp.resource("stockscout://framework/layers")
async def get_layer_definitions() -> str:
    """The 8 AI infrastructure supply chain layers with definitions,
    example companies, and current bottleneck status.

    Companies are classified with a primary layer and optional secondary
    layer. Bottleneck detection checks both layers for multi-segment
    companies (e.g., Broadcom: chips + connectivity, Vertiv: cooling +
    infrastructure).
    """
    return format_layers_for_resource()


@mcp.resource("stockscout://framework/scoring")
async def get_scoring_rubric() -> str:
    """The 6-signal composite scoring formula, tier-specific scoring rules,
    credibility multiplier mechanics, and score interpretation guide.

    Scoring Formula (Tier 2 — primary screening tier):

        Fundamentals = Revenue(0–25) + Mention(0–25) + Graduation(0–25) + Bottleneck(0–25)
        Base = Fundamentals + Strategic Bonus(0–25)
        Final = Base × Credibility Multiplier(0.8–1.5)

        Maximum theoretical score: 125 × 1.5 = 187.5

    Signal 1: Revenue Acceleration (0–25, deterministic)
    - >50% YoY growth: 25 points
    - 30–50% YoY growth: 20 points
    - Accelerating QoQ (<30%): 15 points
    - 15–30% in target sector: 10 points
    - Below 15% or decelerating: 0 points

    Signal 2: Hyperscaler Capex Mention (0–25, LLM-powered)
    - Named as supplier: 25 points
    - Product category mentioned: 20 points
    - Sector-level mention: 15 points
    - Adjacent mention: 10 points
    - No mention: 0 points

    Signal 3: Index Graduation Proximity (0–25, deterministic)
    - MidCap 400 approaching S&P 500: 25 points
    - SmallCap 600 approaching MidCap 400: 20 points
    - Recently joined Nasdaq-100: 20 points
    - Market cap growing >50% YoY: 15 points
    - Already in S&P 500: 0 points

    Signal 4: Bottleneck Relevance (0–25, LLM-powered)
    - Specific product solves named bottleneck: 25 points
    - In layer with active bottleneck: 20 points
    - Sole-source/limited competition: 15 points
    - General sector tailwind: 10 points
    - No relevance: 0 points

    Signal 5: Smart Money Credibility (multiplier, deterministic)
    - Institutional: Tier 1 accumulating +0.25, stable +0.15, convergence +0.10
    - Insider: CEO/founder purchase +0.15, cluster buying +0.10
    - Insider selling: >25% holdings -0.10, CEO large discretionary sale -0.20
    - 10b5-1 pre-planned sales excluded from penalties
    - Multiplier = 1.0 + institutional + insider, clamped [0.8, 1.5]

    Signal 6: Strategic Investment Bonus (0–25, deterministic)
    - Tier 1 equity stake/acquisition: 25 points
    - Multi-year supply agreement >$100M: 20 points
    - Strategic partnership/JV: 15 points
    - Venture arm investment: 15 points
    - Multiple Tier 1 convergence: +5 bonus (stacks)

    Score Classification (Tier 2):
    120+: Exceptional — highest priority, immediate deep analysis
    80–119: Strong — highlight in report, deep analysis
    50–79: Watchlist — add to watchlist, monitor weekly
    25–49: Emerging — track, revisit next quarter
    0–24: No significant signal — exclude from report

    Tier 1 companies are NOT scored for discovery. They are monitored for:
    valuation vs 3-year history, pullback depth from 52-week high,
    revenue growth direction, capex guidance changes, and which Tier 2/3
    companies they signal through earnings mentions and strategic investments.

    Tier 3 companies are NOT scored. They are in the discovery queue under
    observation. Promotion to Tier 2 requires: market cap ≥$1B + 1 quarter
    of data + score >25.
    """
    return get_scoring_rubric.__doc__ or ""


@mcp.resource("stockscout://framework/tiers")
async def get_tier_definitions() -> str:
    """Three company tiers with distinct screening approaches.

    Tier 1: Established Leaders (market cap >$15B)
    - ~20–30 companies (NVDA, MSFT, AVGO, VRT, etc.)
    - NOT scored for discovery — everyone already knows them
    - Monitored for: valuation percentile vs 3-year history, pullback depth,
      revenue growth direction, capex guidance changes
    - Serve as signal sources: their earnings calls and filings generate
      signals pointing to Tier 2/3 companies
    - Strategic investment tracking: when a Tier 1 invests in or partners
      with a smaller company, that's a high-confidence discovery signal

    Tier 2: Growth Inflection ($1B–$15B market cap)
    - ~80–150 companies — the primary screening tier
    - Full 6-signal framework + credibility multiplier applies
    - This is where the highest risk-adjusted returns come from
    - Companies graduate through index tiers (SmallCap 600 → MidCap 400 →
      S&P 500) with largest gains occurring before inclusion

    Tier 3: Discovery Queue (<$1B or recently IPO'd or newly detected)
    - Variable count — companies under observation
    - NO composite score — data collection only
    - Promotion criteria:
      - Market cap reaches $1B + 1 quarter of data → auto-scored,
        promoted to Tier 2 if score >25
      - Discovered via Tier 1 strategic investment → fast-track
        (1 month observation instead of 1 quarter)
    - Discovery sources: 13F delta scan, broad market sweep, earnings
      entity extraction, IPO monitor, Tier 1 strategic investment

    Tier transitions are automatic based on market cap. A company's
    computed_tier is derived from market_cap_usd at pipeline run time,
    overriding the curated tier if market cap has moved significantly.
    """
    return get_tier_definitions.__doc__ or ""


@mcp.resource("stockscout://glossary")
async def get_glossary() -> str:
    """Domain glossary for StockScout — key terms and their relationships.

    Index Graduation: The process of a company moving from a lower S&P
    index tier to a higher one (SmallCap 600 → MidCap 400 → S&P 500).
    Historically, the largest stock gains occur BEFORE inclusion as
    institutional buyers front-run the forced buying from index funds.

    Bottleneck Relevance: Whether a company's product solves a specific
    supply chain constraint named in hyperscaler earnings calls (e.g.,
    "optical interconnect bottleneck" → Credo Technology). Checked
    against both primary and secondary supply chain layers.

    Credibility Multiplier: A 0.8–1.5 factor applied to the base score,
    derived from institutional ownership quality (Tier 1 smart money)
    and insider trading sentiment. A company scoring 60 on fundamentals
    can reach 90 with a 1.5 multiplier (Tier 1 accumulation + insider
    buying) or drop to 48 with a 0.8 multiplier (insider selling).

    Smart Money Tier: Classification of institutional investors by track
    record. Tier 1 = proven AI/tech infrastructure investors (Founders
    Fund, ARK, Berkshire, Renaissance, etc.). Tier 2 = notable but less
    consistent. General = other 13F filers.

    Strategic Investment Bonus: 0–25 bonus points added to the base
    score when a Tier 1 company (Nvidia, Microsoft, etc.) invests in,
    acquires, or partners with a Tier 2/3 company. Highest-confidence
    signal because Tier 1 companies have deep domain expertise and
    due diligence resources.

    Discovery Queue: A holding area for newly detected companies that
    don't yet have enough data for full scoring. Companies enter via
    13F delta scans, market sweeps, earnings entity extraction, IPO
    monitoring, or Tier 1 strategic investment tracking. After 1
    quarter of observation, companies are auto-scored and promoted
    to Tier 2 if score >25.

    Macro Thesis Circuit Breaker: A framework-level warning system that
    tracks aggregate forward capex guidance from 6 hyperscalers. If
    combined capex drops >15% QoQ, reports are flagged with a prominent
    warning. Individual scores are annotated with '⚠ macro risk' but
    NOT suppressed — the user decides whether to act.

    Data Reconciliation: Multi-source validation where SEC EDGAR is
    authoritative. yfinance and FMP provide fast initial screening
    data, which is reconciled against EDGAR 10-Q when the filing is
    available. Discrepancies >5% are flagged for review.

    Pipeline Idempotency: Safe re-running of the pipeline without
    duplicate data. Every run has a unique run_id. Signals deduplicate
    on (ticker, signal_type, source_document). Scores and financials
    are upserted. Running twice produces identical database state.
    """
    return get_glossary.__doc__ or ""
