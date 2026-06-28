"""Pipeline idempotency — run_id deduplication and upsert logic.

Per US-15: Running `stockscout run` twice in succession produces
identical database state. Every run has a unique run_id, signals
are deduplicated on (ticker, signal_type, source_document, period),
and scores/financials are upserted.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime


def generate_run_id() -> str:
    """Generate a unique run ID (UUID + timestamp)."""
    return f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"


def signal_exists(
    conn: sqlite3.Connection,
    ticker: str,
    signal_type: str,
    source_document: str,
) -> str | None:
    """Check if a signal already exists for this ticker/type/source.

    Returns the existing signal ID if found, None otherwise.
    Used to convert duplicate inserts into updates.
    """
    row = conn.execute(
        """
        SELECT id FROM signals
        WHERE ticker = ? AND signal_type = ? AND source_document = ?
        LIMIT 1
        """,
        (ticker, signal_type, source_document),
    ).fetchone()
    return row["id"] if row else None


def upsert_signal(
    conn: sqlite3.Connection,
    signal_id: str | None,
    signal_type: str,
    ticker: str,
    source_document: str,
    source_excerpt: str,
    confidence: float,
    metadata: dict | None = None,
    prompt_version: str | None = None,
) -> str:
    """Insert a new signal or update an existing one.

    Deduplication key: (ticker, signal_type, source_document).
    If a signal_id is provided (existing), update it. Otherwise check
    for an existing match and update if found, insert if not.

    Returns the signal ID (existing or new).
    """
    import json

    if signal_id is None:
        signal_id = signal_exists(conn, ticker, signal_type, source_document)

    now = datetime.now().isoformat()

    if signal_id:
        # Update existing
        conn.execute(
            """
            UPDATE signals SET
                detected_at = ?, source_excerpt = ?, confidence = ?,
                metadata_json = ?, prompt_version = ?
            WHERE id = ?
            """,
            (
                now, source_excerpt, confidence,
                json.dumps(metadata or {}), prompt_version, signal_id,
            ),
        )
    else:
        # Insert new
        signal_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO signals (
                id, signal_type, ticker, detected_at,
                source_document, source_excerpt, confidence,
                metadata_json, prompt_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                signal_id, signal_type, ticker, now,
                source_document, source_excerpt, confidence,
                json.dumps(metadata or {}), prompt_version,
            ),
        )

    conn.commit()
    return signal_id


def is_run_complete(
    conn: sqlite3.Connection,
    run_id: str,
) -> bool:
    """Check if a pipeline run has already completed."""
    row = conn.execute(
        "SELECT run_id FROM pipeline_runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    return row is not None


def check_duplicate_run(
    conn: sqlite3.Connection,
    run_id: str,
    window_hours: int = 1,
) -> bool:
    """Check if a similar run has been completed within the time window.

    This prevents accidental double-runs within the same hour.
    Returns True if a recent run exists.
    """
    row = conn.execute(
        """
        SELECT COUNT(*) as count FROM pipeline_runs
        WHERE run_timestamp >= datetime('now', ?)
        """,
        (f"-{window_hours} hours",),
    ).fetchone()
    return row["count"] > 0
