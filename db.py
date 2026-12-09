import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

DB_PATH = Path(__file__).parent / "lost_and_found.db"


def get_conn() -> sqlite3.Connection:
    """Return a SQLite connection with Row factory and check_same_thread=False."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create lost_items and found_items tables if they do not exist."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lost_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                public_desc TEXT NOT NULL,
                attributes TEXT DEFAULT '{}',
                location TEXT NOT NULL,
                lost_at TEXT DEFAULT '',
                status TEXT DEFAULT 'REPORTED'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS found_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                finder TEXT NOT NULL,
                public_desc TEXT DEFAULT '',
                secret_details TEXT NOT NULL,
                attributes TEXT DEFAULT '{}',
                location TEXT DEFAULT '',
                found_at TEXT DEFAULT '',
                status TEXT DEFAULT 'REPORTED',
                handover_code TEXT DEFAULT '',
                code_used INTEGER DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lost_id INTEGER NOT NULL,
                found_id INTEGER NOT NULL,
                score REAL NOT NULL,
                reasons TEXT DEFAULT '[]',
                status TEXT DEFAULT 'SUGGESTED',
                UNIQUE(lost_id, found_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                found_id INTEGER NOT NULL,
                lost_id INTEGER NOT NULL,
                score REAL DEFAULT NULL,
                status TEXT DEFAULT 'PENDING',
                answers TEXT DEFAULT '[]',
                questions TEXT DEFAULT '[]',
                attempts INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user TEXT NOT NULL,
                message TEXT NOT NULL,
                read INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                item_ref TEXT DEFAULT '',
                detail TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        for col_sql in (
            "ALTER TABLE lost_items ADD COLUMN owner_hash TEXT DEFAULT ''",
            "ALTER TABLE found_items ADD COLUMN owner_hash TEXT DEFAULT ''",
            "ALTER TABLE found_items ADD COLUMN locked INTEGER DEFAULT 0",
            "ALTER TABLE found_items ADD COLUMN handover_code TEXT DEFAULT ''",
            "ALTER TABLE found_items ADD COLUMN code_used INTEGER DEFAULT 0",
            "ALTER TABLE claims ADD COLUMN attempts INTEGER DEFAULT 0",
            "ALTER TABLE claims ADD COLUMN created_at TEXT DEFAULT CURRENT_TIMESTAMP",
        ):
            try:
                conn.execute(col_sql)
            except sqlite3.OperationalError:
                pass
        conn.commit()


def save_lost(
    owner: str,
    public_desc: str,
    attributes: Optional[Dict[str, Any]],
    location: str,
    lost_at: str = "",
    owner_hash: str = "",
) -> int:
    """Insert a lost item report and return the new row ID."""
    attrs_json = json.dumps(attributes or {})
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO lost_items (owner, public_desc, attributes, location, lost_at, owner_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (owner, public_desc, attrs_json, location, lost_at, owner_hash),
        )
        conn.commit()
        return int(cursor.lastrowid)


def save_found(
    finder: str,
    public_desc: str,
    secret_details: str,
    attributes: Optional[Dict[str, Any]],
    location: str = "",
    found_at: str = "",
    handover_code: str = "",
    owner_hash: str = "",
) -> int:
    """Insert a found item report and return the new row ID."""
    attrs_json = json.dumps(attributes or {})
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO found_items (
                finder, public_desc, secret_details, attributes, location, found_at, handover_code, owner_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                finder,
                public_desc,
                secret_details,
                attrs_json,
                location,
                found_at,
                handover_code,
                owner_hash,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_open_lost():
    """Return lost items with status REPORTED or MATCHED."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM lost_items WHERE status IN ('REPORTED', 'MATCHED') ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_open_found():
    """Return found items with status REPORTED or MATCHED."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM found_items WHERE status IN ('REPORTED', 'MATCHED') ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_item(kind: str, item_id: int) -> Optional[Dict[str, Any]]:
    """Return one row from lost_items or found_items by kind ('lost' or 'found') and ID."""
    table = "lost_items" if kind == "lost" else "found_items"
    with get_conn() as conn:
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
    return dict(row) if row else None


def update_item_status(kind: str, item_id: int, status: str) -> None:
    """Update the status of a lost or found item."""
    table = "lost_items" if kind == "lost" else "found_items"
    with get_conn() as conn:
        conn.execute(f"UPDATE {table} SET status = ? WHERE id = ?", (status, item_id))
        conn.commit()


def save_match(lost_id: int, found_id: int, score: float, reasons: list) -> int:
    """Insert or update a match record and return its ID."""
    reasons_json = json.dumps(reasons or [])
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO matches (lost_id, found_id, score, reasons)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(lost_id, found_id) DO UPDATE SET
                score = excluded.score,
                reasons = excluded.reasons
            """,
            (lost_id, found_id, score, reasons_json),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_matches_for_found(found_id: int):
    """Return all matches for a given found item ID, ordered by score descending."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM matches WHERE found_id = ? ORDER BY score DESC",
            (found_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_matches_for_lost(lost_id: int):
    """Return all matches for a given lost item ID, ordered by score descending."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM matches WHERE lost_id = ? ORDER BY score DESC",
            (lost_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_matches():
    """Return all suggested/stored matches ordered by score descending."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM matches ORDER BY score DESC, id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_claims_for_found(found_id: int):
    """Return all claims for a given found item ID."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM claims WHERE found_id = ? ORDER BY id ASC",
            (found_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def save_claim(found_id: int, lost_id: int) -> int:
    """Insert a new claim for a (found_id, lost_id) pair and return its ID."""
    with get_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO claims (found_id, lost_id) VALUES (?, ?)",
            (found_id, lost_id),
        )
        conn.commit()
        return int(cursor.lastrowid)


def update_claim(
    claim_id: int,
    score: Optional[float],
    status: str,
    answers: list,
    questions: list,
) -> None:
    """Update a claim's score, status, answers, and questions."""
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE claims
            SET score = ?, status = ?, answers = ?, questions = ?
            WHERE id = ?
            """,
            (
                score,
                status,
                json.dumps(answers or []),
                json.dumps(questions or []),
                claim_id,
            ),
        )
        conn.commit()


def set_found_status(found_id: int, status: str, locked: int) -> None:
    """Update a found item's status and locked flag."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE found_items SET status = ?, locked = ? WHERE id = ?",
            (status, locked, found_id),
        )
        conn.commit()


def get_found_status(found_id: int) -> Optional[Dict[str, Any]]:
    """Return status and locked flag for a found item."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, locked FROM found_items WHERE id = ?",
            (found_id,),
        ).fetchone()
    return dict(row) if row else None


def increment_claim_attempts(claim_id: int) -> int:
    """Increment attempts counter on a claim and return the updated count."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE claims SET attempts = COALESCE(attempts, 0) + 1 WHERE id = ?",
            (claim_id,),
        )
        row = conn.execute(
            "SELECT attempts FROM claims WHERE id = ?", (claim_id,)
        ).fetchone()
        conn.commit()
    return int(row["attempts"]) if row else 0


def cancel_open_claims(found_id: int) -> None:
    """Cancel all PENDING or ESCALATED claims for a withdrawn found item."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE claims SET status = 'CANCELLED' WHERE found_id = ? AND status IN ('PENDING', 'ESCALATED')",
            (found_id,),
        )
        conn.commit()


def add_notification(user: str, message: str) -> int:
    """Insert a notification for a user with UTC ISO timestamp and return its ID."""
    from datetime import datetime, timezone

    created_at = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO notifications (user, message, created_at) VALUES (?, ?, ?)",
            (user, message, created_at),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_notifications(user: str):
    """Return all notifications for a user, newest first."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE user = ? ORDER BY id DESC",
            (user,),
        ).fetchall()
    return [dict(r) for r in rows]


def mark_read(notification_id: int) -> None:
    """Mark a notification as read."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE notifications SET read = 1 WHERE id = ?",
            (notification_id,),
        )
        conn.commit()


def get_unread_count(user: str) -> int:
    """Return the number of unread notifications for a user."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE user = ? AND read = 0",
            (user,),
        ).fetchone()
    return int(row["cnt"]) if row else 0


def set_handover_code(found_id: int, code: str) -> None:
    """Store a generated handover code on a found item."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE found_items SET handover_code = ? WHERE id = ?",
            (code, found_id),
        )
        conn.commit()


def mark_handover_code_used(found_id: int) -> None:
    """Mark a found item's handover code as used."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE found_items SET code_used = 1 WHERE id = ?",
            (found_id,),
        )
        conn.commit()


def get_verified_found():
    """Return all found items with status VERIFIED."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM found_items WHERE status = 'VERIFIED' ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@contextmanager
def transaction():
    """Context manager that runs BEGIN IMMEDIATE for atomic decisions."""
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def log_audit(event_type: str, item_ref: str, detail: str) -> int:
    """Write an entry to audit_log and return its ID."""
    created_at = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO audit_log (event_type, item_ref, detail, created_at) VALUES (?, ?, ?, ?)",
            (event_type, item_ref, detail, created_at),
        )
        conn.commit()
        return int(cursor.lastrowid)


def close_found_item(found_id: int) -> None:
    """Set a found item to CLOSED, lock it, and cancel all open claims."""
    with get_conn() as conn:
        conn.execute(
            "UPDATE found_items SET status = 'CLOSED', locked = 1 WHERE id = ?",
            (found_id,),
        )
        conn.execute(
            "UPDATE claims SET status = 'CANCELLED' WHERE found_id = ? AND status IN ('PENDING', 'ESCALATED')",
            (found_id,),
        )
        conn.commit()
