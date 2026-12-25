"""SQLite store: every post ever seen, and a few state values."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

from antar import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  key        TEXT PRIMARY KEY,
  status     TEXT NOT NULL,             -- new|pending|sending|applied|link|skipped|failed
  reason     TEXT NOT NULL DEFAULT '',
  author     TEXT NOT NULL,
  headline   TEXT NOT NULL DEFAULT '',
  age        TEXT NOT NULL DEFAULT '',
  body       TEXT NOT NULL,             -- full text; tool calls are validated against it
  link       TEXT NOT NULL DEFAULT '',
  apply_url  TEXT NOT NULL DEFAULT '',  -- where to apply; always copied from the post
  cv         TEXT NOT NULL DEFAULT '',  -- the attached CV: tailored|original|fallback, or '' if tailoring was off
  query      TEXT NOT NULL,
  role       TEXT NOT NULL DEFAULT '',
  company    TEXT NOT NULL DEFAULT '',
  to_email   TEXT NOT NULL DEFAULT '',  -- target of a pending draft
  recipient  TEXT UNIQUE,               -- set when sending starts: never email twice
  subject    TEXT NOT NULL DEFAULT '',
  email_body TEXT NOT NULL DEFAULT '',
  found_at   TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  sent_at    TEXT,
  approval   TEXT NOT NULL DEFAULT ''   -- of a pending draft: waiting|approved, or '' if none is needed
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A short-lived connection; agent tools run in worker threads, so none is shared."""
    config.ensure_home()
    path = config.HOME / "antar.db"
    is_new = not path.exists()
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        _add_columns(conn)
        if is_new:
            path.chmod(0o600)
        yield conn
    finally:
        conn.close()


def _add_columns(conn: sqlite3.Connection) -> None:
    """Databases lack `approval` from before v0.3, `apply_url` from before v0.3.2 and `cv` from before v0.4."""

    def missing() -> list[str]:
        present = {row["name"] for row in conn.execute("PRAGMA table_info(posts)")}
        return [name for name in ("approval", "apply_url", "cv") if name not in present]

    if missing():
        conn.execute("BEGIN IMMEDIATE")
        for name in missing():  # another process may have been faster
            conn.execute(f"ALTER TABLE posts ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        conn.execute("COMMIT")


def get_state(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else ""


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO state VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))


def add_post(conn: sqlite3.Connection, post: dict, status: str, reason: str = "") -> bool:
    """Store a post; False if it was seen before."""
    now = iso(datetime.now(UTC))
    cursor = conn.execute(
        "INSERT OR IGNORE INTO posts"
        " (key, status, reason, author, headline, age, body, link, query, found_at, updated_at)"
        " VALUES (:key, :status, :reason, :author, :headline, :age, :body, :link, :query, :now, :now)",
        {**post, "status": status, "reason": reason, "now": now},
    )
    return cursor.rowcount == 1


def get_post(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM posts WHERE key = ?", (key,)).fetchone()


def update_post(conn: sqlite3.Connection, key: str, **values: str | None) -> None:
    """Column names come from our own code, never from input."""
    values["updated_at"] = iso(datetime.now(UTC))
    columns = ", ".join(f"{name} = :{name}" for name in values)
    conn.execute(f"UPDATE posts SET {columns} WHERE key = :key", {**values, "key": key})


def with_status(conn: sqlite3.Connection, status: str, limit: int = -1) -> list[sqlite3.Row]:
    query = "SELECT * FROM posts WHERE status = ? ORDER BY found_at, rowid LIMIT ?"
    return conn.execute(query, (status, limit)).fetchall()


def waiting(conn: sqlite3.Connection) -> int:
    """Drafts that the user has not decided yet."""
    query = "SELECT count(*) FROM posts WHERE status = 'pending' AND approval = 'waiting'"
    return conn.execute(query).fetchone()[0]


def per_day(conn: sqlite3.Connection, first: date) -> list[sqlite3.Row]:
    """Posts by status and local day since `first`: the day an application left, or the day a post was decided."""
    query = """
        SELECT date(CASE status WHEN 'applied' THEN sent_at ELSE updated_at END, 'localtime') AS day,
               status, count(*) AS number
        FROM posts
        WHERE status IN ('applied', 'link', 'skipped') AND day >= ?
        GROUP BY day, status
    """
    return conn.execute(query, (first.isoformat(),)).fetchall()


def address_used(conn: sqlite3.Connection, address: str) -> bool:
    return conn.execute("SELECT 1 FROM posts WHERE recipient = ?", (address.lower(),)).fetchone() is not None


def sent_since(conn: sqlite3.Connection, moment: datetime) -> int:
    """Emails that left, or may have left, since a moment."""
    row = conn.execute("SELECT count(*) FROM posts WHERE sent_at >= ?", (iso(moment),)).fetchone()
    return row[0]


def applied_to_job(conn: sqlite3.Connection, company: str, role: str, days: int) -> bool:
    if not company.strip() or not role.strip():
        return False
    since = iso(datetime.now(UTC) - timedelta(days=days))
    rows = conn.execute("SELECT company, role FROM posts WHERE sent_at >= ?", (since,))
    wanted = (company.strip().casefold(), role.strip().casefold())
    return any((r["company"].strip().casefold(), r["role"].strip().casefold()) == wanted for r in rows)
