"""Local SQLite storage for NORYVIA leads. Never store bot tokens."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
DB_FILE = ROOT / "data" / "leads.sqlite3"
STATUSES = ("new", "in_progress", "done", "closed")
BACKUP_DIR = ROOT / "backups"
BACKUP_KEEP = 7
BACKUP_MAX_DAYS = 7


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_FILE, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_db() -> None:
    with db() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                telegram_name TEXT NOT NULL,
                client_name TEXT NOT NULL,
                contact TEXT NOT NULL,
                description TEXT NOT NULL,
                quote_text TEXT,
                quote_market TEXT,
                status TEXT NOT NULL DEFAULT 'new'
                    CHECK(status IN ('new', 'in_progress', 'done', 'closed')),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_leads_status ON leads(status, id DESC)")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_leads_user ON leads(user_id)")
        # Non-destructive migration for all existing stage-4 databases.
        cols = {row["name"]
                for row in connection.execute("PRAGMA table_info(leads)")}
        if "request_key" not in cols:
            connection.execute("ALTER TABLE leads ADD COLUMN request_key TEXT")
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS ux_leads_request_key
            ON leads(request_key) WHERE request_key IS NOT NULL
        """)


def create_lead(*, user_id: int, username: str | None, telegram_name: str,
                client_name: str, contact: str, description: str,
                quote_text: str | None, quote_market: str | None) -> int:
    with db() as connection:
        cursor = connection.execute("""
            INSERT INTO leads (user_id, username, telegram_name, client_name,
                               contact, description, quote_text, quote_market)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, username, telegram_name, client_name,
              contact, description, quote_text, quote_market))
        return int(cursor.lastrowid)


def create_lead_once(*, request_key: str, user_id: int, username: str | None,
                     telegram_name: str, client_name: str, contact: str,
                     description: str, quote_text: str | None,
                     quote_market: str | None) -> tuple[int, bool]:
    """Persist a lead once. Reusing a request key returns the original lead ID.

    Returns (lead_id, was_created). An atomic unique index protects against
    retries, duplicate button presses, and concurrent workers.
    """
    if not isinstance(request_key, str) or not 1 <= len(request_key) <= 100:
        raise ValueError("Invalid idempotency key")
    with db() as connection:
        try:
            cursor = connection.execute("""
                INSERT INTO leads (request_key, user_id, username, telegram_name,
                                   client_name, contact, description, quote_text,
                                   quote_market)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (request_key, user_id, username, telegram_name,
                  client_name, contact, description, quote_text, quote_market))
            return int(cursor.lastrowid), True
        except sqlite3.IntegrityError:
            existing = connection.execute(
                "SELECT id, user_id FROM leads WHERE request_key = ?",
                (request_key,)
            ).fetchone()
            if existing is None or int(existing["user_id"]) != user_id:
                raise
            return int(existing["id"]), False


def backup_leads(*, keep: int = BACKUP_KEEP,
                 max_days: int = BACKUP_MAX_DAYS) -> Path | None:
    """Consistent online SQLite backup; never copy a live WAL database directly.

    Only backs up an existing database. Keeps up to 7 local snapshots for at
    most 7 days. Backups may contain already-deleted client information until
    expiration, and must not be committed or shared.
    """
    if not DB_FILE.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    target = BACKUP_DIR / f"leads_{now:%Y%m%dT%H%M%S%fZ}.sqlite3"
    temporary = target.with_suffix(".tmp")
    try:
        # Explicitly close handles before os.replace: required on Windows.
        with closing(sqlite3.connect(f"file:{DB_FILE}?mode=ro", uri=True,
                                     timeout=15)) as src:
            with closing(sqlite3.connect(temporary, timeout=15)) as dst:
                src.backup(dst)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    snapshots = sorted(BACKUP_DIR.glob("leads_*.sqlite3"),
                       key=lambda f: f.stat().st_mtime, reverse=True)
    expiry = now - timedelta(days=max_days)
    for index, snapshot in enumerate(snapshots):
        if index >= max(1, keep) or datetime.fromtimestamp(
                snapshot.stat().st_mtime, timezone.utc) < expiry:
            snapshot.unlink(missing_ok=True)
    return target


def count_recent_by_user(user_id: int, hours: int = 24) -> int:
    with db() as connection:
        return int(connection.execute("""
            SELECT COUNT(*) FROM leads
            WHERE user_id = ? AND datetime(created_at) >= datetime('now', ?)
        """, (user_id, f"-{int(hours)} hours")).fetchone()[0])


def list_leads(status: str = "all", page: int = 0, page_size: int = 6):
    page = max(0, page)
    where = "" if status == "all" else "WHERE status = ?"
    params = () if status == "all" else (status,)
    with db() as connection:
        count = connection.execute(
            f"SELECT COUNT(*) FROM leads {where}", params).fetchone()[0]
        rows = connection.execute(
            f"SELECT * FROM leads {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, page_size, page * page_size)
        ).fetchall()
    return rows, int(count)


def get_lead(lead_id: int):
    with db() as connection:
        return connection.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()


def update_status(lead_id: int, status: str) -> bool:
    if status not in STATUSES:
        return False
    with db() as connection:
        return connection.execute(
            "UPDATE leads SET status = ? WHERE id = ?",
            (status, lead_id)
        ).rowcount > 0


def status_counts() -> dict[str, int]:
    with db() as connection:
        rows = connection.execute(
            "SELECT status, COUNT(*) AS n FROM leads GROUP BY status"
        ).fetchall()
    result = {status: 0 for status in STATUSES}
    for row in rows:
        result[row["status"]] = int(row["n"])
    return result


def count_user_leads(user_id: int) -> int:
    with db() as connection:
        return int(connection.execute(
            "SELECT COUNT(*) FROM leads WHERE user_id = ?", (user_id,)
        ).fetchone()[0])


def delete_user_leads(user_id: int) -> int:
    with db() as connection:
        return int(connection.execute(
            "DELETE FROM leads WHERE user_id = ?", (user_id,)
        ).rowcount)


def scrub_user_from_backups(user_id: int) -> int:
    """Remove a user's lead rows from all locally managed backup snapshots.

    This cannot remove externally exported files or Telegram notifications.
    A failing snapshot raises so the user is informed of incomplete deletion.
    """
    inspected = 0
    for snapshot in sorted(BACKUP_DIR.glob("leads_*.sqlite3")):
        with closing(sqlite3.connect(snapshot, timeout=15)) as connection:
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='leads'"
            ).fetchone()
            if table:
                connection.execute(
                    "DELETE FROM leads WHERE user_id = ?", (user_id,))
                connection.commit()
                # Keep changes in the .sqlite3 file rather than a separate WAL.
                connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        inspected += 1
    return inspected


def prune_old_leads(days: int = 180) -> int:
    if days < 1:
        return 0
    with db() as connection:
        return int(connection.execute(
            "DELETE FROM leads WHERE datetime(created_at) < datetime('now', ?)",
            (f"-{days} days",)
        ).rowcount)
