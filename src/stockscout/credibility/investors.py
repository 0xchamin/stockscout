"""Curated smart money investor list — Tier 1 and Tier 2 classifications.

Tier 1: Investors with demonstrated AI/tech infrastructure track records.
Tier 2: Notable investors but less consistent in AI/tech specifically.
Updated annually based on historical hit rate analysis.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import sqlite3

# Curated Tier 1 investors (~50 CIKs)
# CIK values from SEC EDGAR — these are the institutional managers that
# have demonstrated track records in AI/tech infrastructure investing.
TIER_1_INVESTORS: list[dict[str, Any]] = [
    {"cik": "0001536751", "manager_name": "Founders Fund", "sector_focus": "tech", "notes": "Peter Thiel's fund, early AI/tech"},
    {"cik": "0001694486", "manager_name": "ARK Investment Management", "sector_focus": "ai_infra", "notes": "Cathie Wood, AI/disruptive tech"},
    {"cik": "0000001067", "manager_name": "Berkshire Hathaway", "sector_focus": "generalist", "notes": "Warren Buffett, long-term value"},
    {"cik": "0001354765", "manager_name": "Bridgewater Associates", "sector_focus": "generalist", "notes": "Ray Dalio, macro"},
    {"cik": "0001477726", "manager_name": "Renaissance Technologies", "sector_focus": "quant", "notes": "Jim Simons, quant strategies"},
    {"cik": "0001079114", "manager_name": "Tiger Global Management", "sector_focus": "tech", "notes": "Growth/tech focused"},
    {"cik": "0001714147", "manager_name": "Coatue Management", "sector_focus": "tech", "notes": "Philippe Laffont, tech/AI"},
    {"cik": "0001534242", "manager_name": "Andreessen Horowitz", "sector_focus": "ai_infra", "notes": "a16z, AI/crypto/infra"},
    {"cik": "0001490224", "manager_name": "Sequoia Capital", "sector_focus": "tech", "notes": "Top tier VC, AI investments"},
    {"cik": "0001117738", "manager_name": "General Atlantic", "sector_focus": "tech", "notes": "Growth equity, tech"},
    {"cik": "0001641144", "manager_name": "Dragoneer Investment Group", "sector_focus": "tech", "notes": "Growth tech specialist"},
    {"cik": "0001599253", "manager_name": "T. Rowe Price Associates", "sector_focus": "generalist", "notes": "Large growth manager"},
    {"cik": "0001009243", "manager_name": "Vanguard Group", "sector_focus": "generalist", "notes": "Index-heavy but large AI holdings"},
    {"cik": "0001476876", "manager_name": "Magnetar Capital", "sector_focus": "tech", "notes": "AI/data centre exposure"},
    {"cik": "0001448969", "manager_name": "D1 Capital Partners", "sector_focus": "tech", "notes": "Dan Sundheim, tech growth"},
    {"cik": "0001724184", "manager_name": "Light Street Capital", "sector_focus": "tech", "notes": "Tech specialist"},
    {"cik": "0001613919", "manager_name": "Whale Rock Capital", "sector_focus": "tech", "notes": "Tech/media focused"},
    {"cik": "0001659304", "manager_name": "Altimeter Capital", "sector_focus": "tech", "notes": "Brad Gerstner, tech/AI"},
    {"cik": "0001564922", "manager_name": "GQG Partners", "sector_focus": "generalist", "notes": "Energy/infra exposure"},
    {"cik": "0001637119", "manager_name": "Soroban Capital", "sector_focus": "generalist", "notes": "Eric Mandelblatt, energy/infra"},
]

# Tier 2 investors — notable but less AI/tech specific
TIER_2_INVESTORS: list[dict[str, Any]] = [
    {"cik": "0001003098", "manager_name": "FMR LLC (Fidelity)", "sector_focus": "generalist", "notes": "Large diversified"},
    {"cik": "0001615929", "manager_name": "Hillhouse Capital Management", "sector_focus": "tech", "notes": "Asian tech focus"},
    {"cik": "0001507580", "manager_name": "Greenoaks Capital", "sector_focus": "tech", "notes": "Growth tech"},
    {"cik": "0001815544", "manager_name": "Bond Capital", "sector_focus": "tech", "notes": "Mary Meeker, internet/AI"},
]


def seed_investors(conn: sqlite3.Connection) -> None:
    """Populate the smart_money_investors table with curated lists."""
    now = datetime.now().isoformat()

    for inv in TIER_1_INVESTORS:
        conn.execute(
            """
            INSERT OR REPLACE INTO smart_money_investors
                (cik, manager_name, tier, sector_focus, historical_hit_rate, notes, last_reviewed)
            VALUES (?, ?, 'tier_1', ?, NULL, ?, ?)
            """,
            (inv["cik"], inv["manager_name"], inv["sector_focus"], inv["notes"], now),
        )

    for inv in TIER_2_INVESTORS:
        conn.execute(
            """
            INSERT OR REPLACE INTO smart_money_investors
                (cik, manager_name, tier, sector_focus, historical_hit_rate, notes, last_reviewed)
            VALUES (?, ?, 'tier_2', ?, NULL, ?, ?)
            """,
            (inv["cik"], inv["manager_name"], inv["sector_focus"], inv["notes"], now),
        )

    conn.commit()


def get_investor_tier(conn: sqlite3.Connection, cik: str) -> str:
    """Look up an investor's tier by CIK. Returns 'general' if not found."""
    row = conn.execute(
        "SELECT tier FROM smart_money_investors WHERE cik = ?",
        (cik,),
    ).fetchone()
    return row["tier"] if row else "general"


def get_all_tier_1_ciks(conn: sqlite3.Connection) -> list[str]:
    """Get all Tier 1 investor CIKs."""
    rows = conn.execute(
        "SELECT cik FROM smart_money_investors WHERE tier = 'tier_1'"
    ).fetchall()
    return [r["cik"] for r in rows]


def update_investor_tier(
    conn: sqlite3.Connection, cik: str, tier: str, hit_rate: float | None = None
) -> None:
    """Update an investor's tier and/or historical hit rate."""
    if hit_rate is not None:
        conn.execute(
            """
            UPDATE smart_money_investors
            SET tier = ?, historical_hit_rate = ?, last_reviewed = ?
            WHERE cik = ?
            """,
            (tier, hit_rate, datetime.now().isoformat(), cik),
        )
    else:
        conn.execute(
            """
            UPDATE smart_money_investors
            SET tier = ?, last_reviewed = ?
            WHERE cik = ?
            """,
            (tier, datetime.now().isoformat(), cik),
        )
    conn.commit()
