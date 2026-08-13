"""SQLite storage for tender records.

Replaces the in-memory-only list as the source of truth: records accumulate
across fetches, keyed by (source, record_id), and survive a server restart.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from .models import TenderRecord

DB_PATH = Path(os.getenv("DB_PATH", "data/tenders.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    record_id TEXT NOT NULL,
    notice_type TEXT,
    title TEXT NOT NULL,
    publication_date TEXT NOT NULL,
    bid_submission_deadline TEXT,
    contracting_authority_name TEXT,
    city TEXT,
    voivodeship TEXT,
    cpv_code TEXT,
    cpv_description TEXT,
    notice_url TEXT,
    direct_url TEXT,
    estimated_value TEXT,
    has_fallbacks INTEGER NOT NULL DEFAULT 0,
    raw_data TEXT NOT NULL DEFAULT '{}',
    first_seen_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(source, record_id)
);
"""

_COLUMNS = [
    "source", "record_id", "notice_type", "title", "publication_date",
    "bid_submission_deadline", "contracting_authority_name", "city", "voivodeship",
    "cpv_code", "cpv_description", "notice_url", "direct_url", "estimated_value",
    "has_fallbacks", "raw_data",
]


@contextmanager
def get_connection() -> Generator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(SCHEMA)


def _row_to_record(row: sqlite3.Row) -> TenderRecord:
    return TenderRecord(
        source=row["source"],
        record_id=row["record_id"],
        notice_type=row["notice_type"],
        title=row["title"],
        publication_date=row["publication_date"],
        bid_submission_deadline=row["bid_submission_deadline"],
        contracting_authority_name=row["contracting_authority_name"],
        city=row["city"],
        voivodeship=row["voivodeship"],
        cpv_code=row["cpv_code"],
        cpv_description=row["cpv_description"],
        notice_url=row["notice_url"],
        direct_url=row["direct_url"],
        estimated_value=row["estimated_value"],
        has_fallbacks=bool(row["has_fallbacks"]),
        raw_data=json.loads(row["raw_data"]),
    )


def upsert_records(records: list[TenderRecord]) -> None:
    """Insert new records, or overwrite an existing row for the same (source, record_id)."""
    with get_connection() as conn:
        for record in records:
            data = record.model_dump(mode="json")
            params = {name: data[name] for name in _COLUMNS}
            params["raw_data"] = json.dumps(params["raw_data"], ensure_ascii=False)
            params["has_fallbacks"] = int(params["has_fallbacks"])
            conn.execute(
                f"""
                INSERT INTO tenders ({", ".join(_COLUMNS)})
                VALUES ({", ".join(f":{name}" for name in _COLUMNS)})
                ON CONFLICT(source, record_id) DO UPDATE SET
                    {", ".join(f"{name}=excluded.{name}" for name in _COLUMNS if name not in ("source", "record_id"))}
                """,
                params,
            )


def get_all_records() -> list[TenderRecord]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM tenders ORDER BY publication_date DESC").fetchall()
    return [_row_to_record(row) for row in rows]
