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

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("DB_PATH", PROJECT_ROOT / "data" / "tenders.db"))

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

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_tender_views (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    record_id TEXT NOT NULL,
    viewed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (user_id, source, record_id)
);

CREATE TABLE IF NOT EXISTS tender_analysis (
    source TEXT NOT NULL REFERENCES tenders(source),
    record_id TEXT NOT NULL REFERENCES tenders(record_id),
    score INTEGER NOT NULL,
    justification TEXT NOT NULL,
    analyzed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (source, record_id)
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
        conn.executescript(SCHEMA)
        _migrate_users_table(conn)


def _migrate_users_table(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the initial users table for pre-existing databases."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "is_active" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
    if "must_change_password" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0")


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


def get_records_by_date_range(date_from: str, date_to: str) -> list[TenderRecord]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM tenders WHERE substr(publication_date, 1, 10) BETWEEN ? AND ? ORDER BY publication_date DESC",
            (date_from[:10], date_to[:10]),
        ).fetchall()
    return [_row_to_record(row) for row in rows]


def get_all_titles() -> set[str]:
    """Return the normalized titles of every stored tender, for cross-fetch dedup."""
    from .service import normalize_title

    with get_connection() as conn:
        rows = conn.execute("SELECT title FROM tenders").fetchall()
    return {title for row in rows if (title := normalize_title(row["title"]))}


def create_user(email: str, password_hash: str, must_change_password: bool = False) -> int:
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO users (email, password_hash, must_change_password) VALUES (?, ?, ?)",
            (email, password_hash, int(must_change_password)),
        )

        if cursor.lastrowid is None:
            raise RuntimeError("Failed to create user: lastrowid is None")

        return cursor.lastrowid


def get_user_by_email(email: str, *, active_only: bool = True) -> sqlite3.Row | None:
    query = "SELECT * FROM users WHERE email = ?"
    if active_only:
        query += " AND is_active = 1"
    with get_connection() as conn:
        return conn.execute(query, (email,)).fetchone()


def get_user_by_id(user_id: int) -> sqlite3.Row | None:
    with get_connection() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone()


def list_users() -> list[sqlite3.Row]:
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, email, is_active, must_change_password, created_at FROM users ORDER BY email"
        ).fetchall()


def set_user_active(email: str, is_active: bool) -> bool:
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE users SET is_active = ? WHERE email = ?", (int(is_active), email)
        )
        return cursor.rowcount > 0


def set_user_password(email: str, password_hash: str, must_change_password: bool) -> bool:
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE users SET password_hash = ?, must_change_password = ? WHERE email = ?",
            (password_hash, int(must_change_password), email),
        )
        return cursor.rowcount > 0


def create_session(token: str, user_id: int, expires_at: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at),
        )


def get_session_user(token: str) -> sqlite3.Row | None:
    """Return the user row for a valid, non-expired session token."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT users.* FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token = ? AND sessions.expires_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
              AND users.is_active = 1
            """,
            (token,),
        ).fetchone()


def delete_session(token: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def get_viewed_tenders(user_id: int) -> set[tuple[str, str]]:
    """Return the set of (source, record_id) pairs this user has already viewed."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT source, record_id FROM user_tender_views WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    return {(row["source"], row["record_id"]) for row in rows}


def mark_tenders_viewed(user_id: int, records: list[TenderRecord]) -> None:
    """Record that this user has now viewed the given tenders."""
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO user_tender_views (user_id, source, record_id)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, source, record_id) DO NOTHING
            """,
            [(user_id, record.source, record.record_id) for record in records],
        )


def insert_results_of_tender_analysis(results_of_tender_analysis: list[dict]) -> None:
    skipped = []
    with get_connection() as conn:
        for result in results_of_tender_analysis:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO tender_analysis (source, record_id, score, justification)
                VALUES (?, ?, ?, ?)
                """,
                (result["source"], result["record_id"], result["analysis"]["score"], result["analysis"]["justification"]),
            )
            if cursor.rowcount == 0:
                skipped.append((result["source"], result["record_id"]))
    if skipped:
        print(f"Skipped {len(skipped)} existing analyses for the following records, as they already exist in the database: {skipped}")


def get_analyzed_tender_keys() -> set[tuple[str, str]]:
    """Return the set of (source, record_id) pairs that already have a stored analysis."""
    with get_connection() as conn:
        rows = conn.execute("SELECT source, record_id FROM tender_analysis").fetchall()
    return {(row["source"], row["record_id"]) for row in rows}


def get_record_by_source_and_record_id(source: str, record_id: str) -> TenderRecord | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM tenders WHERE source = ? AND record_id = ?",
            (source, record_id),
        ).fetchone()
    return _row_to_record(row) if row else None