"""The user's decisions on drafted emails, and the lists of the dashboard."""

import logging
import sqlite3
from datetime import UTC, datetime, timedelta

from antar import config, db, guard, job, posts, tailor, tools
from antar.config import Config, UserError

PAGE_SIZE = 20
LISTS = {
    "waiting": ("pending", "found_at"),
    "applied": ("applied", "sent_at"),
    "link": ("link", "updated_at"),
}

logger = logging.getLogger(__name__)


class GuardRefused(UserError):
    """The edited email must not be sent as it is."""

    code = "guard"

    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__("The email check found problems")
        self.problems = problems


def _undecided(conn: sqlite3.Connection, cfg: Config, key: str) -> sqlite3.Row:
    job.expire_old(conn, cfg, datetime.now(UTC))
    row = db.get_post(conn, key)
    if not row or row["status"] != "pending" or row["approval"] != "waiting":
        raise UserError("This email was already decided, or it expired.", "already_decided")
    return row


def approve(cfg: Config, key: str, subject: str, body: str, original_cv: bool = False) -> dict[str, str]:
    """Check the edited email and send it the normal way. The caller holds the lock."""
    if not config.load_secrets().get("gmail_address"):
        raise UserError("Gmail is not connected.", "gmail_missing")
    cv = (config.HOME / "cv.txt").read_text(encoding="utf-8")
    with db.connect() as conn:
        row = _undecided(conn, cfg, key)
        if problems := guard.find(cfg, cv, row["body"], subject, body, evidence=None):
            raise GuardRefused(problems)
        logger.info("Email for post %s approved", key)
        if repeated := tools.already_applied(conn, cfg, row["to_email"], row["company"], row["role"]):
            db.update_post(conn, key, status="skipped", reason=repeated)
            return {"result": "skipped", "reason": repeated}
        cv = "original" if original_cv else row["cv"]
        db.update_post(conn, key, subject=subject, email_body=body, approval="approved", cv=cv)
        if tools.under_daily_cap(conn, cfg):
            status = tools.deliver(conn, cfg, key, row["to_email"], subject, body)
        else:
            status = "pending"
            db.update_post(conn, key, reason="daily limit")
        reason = db.get_post(conn, key)["reason"]
    return {"result": "queued" if status == "pending" else status, "reason": reason}


def reject(cfg: Config, key: str) -> None:
    """The caller holds the lock."""
    with db.connect() as conn:
        _undecided(conn, cfg, key)
        db.update_post(conn, key, status="skipped", reason="rejected by user")
    logger.info("Email for post %s rejected", key)


def page(cfg: Config, name: str, number: int) -> dict[str, object]:
    """One page of a dashboard list, newest first."""
    status, order = LISTS[name]
    with db.connect() as conn:
        total = conn.execute("SELECT count(*) FROM posts WHERE status = ?", (status,)).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM posts WHERE status = ? ORDER BY {order} DESC, rowid DESC LIMIT ? OFFSET ?",
            (status, PAGE_SIZE, (number - 1) * PAGE_SIZE),
        ).fetchall()
    return {"items": [_view(cfg, row) for row in rows], "total": total}


def stats(days: int) -> dict[str, object]:
    """The numbers of the Home screen. Days are local days, oldest first, and the last one is today."""
    today = datetime.now().date()
    shown = [(today - timedelta(days=ago)).isoformat() for ago in reversed(range(days))]
    counts = {day: {"applied": 0, "link": 0, "skipped": 0} for day in shown}
    with db.connect() as conn:
        for row in db.per_day(conn, today - timedelta(days=days - 1)):
            if row["day"] in counts:  # not if the clock was ahead
                counts[row["day"]][row["status"]] = row["number"]
        waiting = db.waiting(conn)
        link = conn.execute("SELECT count(*) FROM posts WHERE status = 'link'").fetchone()[0]
    return {
        "days": [{"date": day, **numbers} for day, numbers in counts.items()],
        "applied_week": sum(counts[day]["applied"] for day in shown[-7:]),
        "waiting": waiting,
        "link": link,
    }


def _view(cfg: Config, row: sqlite3.Row) -> dict[str, object]:
    names = ("key", "company", "role", "author", "apply_url", "subject", "reason", "status", "approval", "sent_at")
    expires = datetime.fromisoformat(row["updated_at"]) + timedelta(days=cfg.pending_max_days)
    return {
        **{name: row[name] for name in names},
        "link": row["link"] or posts.search_link(row["author"], row["body"]),
        "text": row["body"],
        "to": row["recipient"] or row["to_email"],
        "body": row["email_body"],
        "cv": tailor.shown(cfg, row),
        "expires_at": db.iso(expires) if row["approval"] == "waiting" else None,
    }
