"""Gmail SMTP: applications, alerts and the daily report."""

import json
import logging
import re
import smtplib
import sqlite3
from collections import Counter
from datetime import UTC, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage

from antar import config, db, posts
from antar.config import Config, UserError

HOST = "smtp.gmail.com"
PORT = 465
TIMEOUT = 30

logger = logging.getLogger(__name__)


class NotSent(Exception):
    """The email certainly did not leave; it can be sent again."""


class DeliveryUnknown(Exception):
    """The connection broke while sending; sending again could duplicate the email."""


def _connect(address: str = "", password: str = "") -> smtplib.SMTP_SSL:
    if not address:
        secrets = config.load_secrets()
        address, password = secrets.get("gmail_address", ""), secrets.get("gmail_app_password", "")
    server = smtplib.SMTP_SSL(HOST, PORT, timeout=TIMEOUT)
    try:
        server.login(address, password)
    except BaseException:
        server.close()
        raise
    return server


def check_login(address: str = "", password: str = "") -> None:
    """Check the given login, or the saved one."""
    try:
        _connect(address, password).close()
    except smtplib.SMTPAuthenticationError as e:
        raise UserError("Gmail refused the address or app password.", "gmail_refused") from e
    except (OSError, smtplib.SMTPException) as e:
        raise UserError(f"Could not reach Gmail ({type(e).__name__}).", "gmail_unreachable") from e


def send(message: EmailMessage) -> None:
    try:
        server = _connect()
    except (OSError, smtplib.SMTPException) as e:
        raise NotSent(f"Gmail connection failed ({type(e).__name__})") from e
    try:
        server.send_message(message)
    except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError) as e:
        raise NotSent(f"Gmail refused the email ({type(e).__name__})") from e
    except (OSError, smtplib.SMTPException) as e:
        raise DeliveryUnknown(type(e).__name__) from e
    finally:
        server.close()


def _message(cfg: Config, to: str, subject: str, body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = Address(cfg.name, addr_spec=config.load_secrets()["gmail_address"])
    message["To"] = to
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    return message


def cv_filename(cfg: Config) -> str:
    return f"{re.sub(r'\W+', '_', cfg.name).strip('_')}_CV.pdf"


def application(cfg: Config, to: str, subject: str, body: str, cv: bytes) -> EmailMessage:
    """An application with the signature and the CV."""
    message = _message(cfg, to, subject, f"{body.strip()}\n\n{cfg.name}\n{cfg.phone}\n{cfg.email}\n")
    message.add_attachment(cv, maintype="application", subtype="pdf", filename=cv_filename(cfg))
    return message


def notify(cfg: Config, subject: str, body: str) -> None:
    """Email the user."""
    send(_message(cfg, cfg.email, f"Antar: {subject}", body))


def add_usage(conn: sqlite3.Connection, tokens: dict[str, int], warnings: list[str]) -> None:
    """Collect what the next report should say about the runs."""
    usage = _usage(conn)
    usage["runs"] += 1
    usage["input"] += tokens.get("input", 0)
    usage["output"] += tokens.get("output", 0)
    usage["warnings"] = list(dict.fromkeys(usage["warnings"] + warnings))[:20]
    db.set_state(conn, "usage", json.dumps(usage))


def _usage(conn: sqlite3.Connection) -> dict:
    return json.loads(db.get_state(conn, "usage") or '{"runs": 0, "input": 0, "output": 0, "warnings": []}')


def send_report(conn: sqlite3.Connection, cfg: Config, now: datetime) -> None:
    notify(cfg, "daily report", report(conn, now))
    db.set_state(conn, "last_report", db.iso(now))
    db.set_state(conn, "usage", "")
    logger.info("Daily report sent")


def report(conn: sqlite3.Connection, now: datetime) -> str:
    """Everything since the last report, and at least the last 24 hours."""
    since = db.iso(now - timedelta(hours=24))
    since = min(since, db.get_state(conn, "last_report") or since)
    rows = conn.execute("SELECT * FROM posts WHERE updated_at >= ? ORDER BY updated_at", (since,)).fetchall()
    by_status: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        by_status.setdefault(row["status"], []).append(row)
    usage = _usage(conn)

    def job(row: sqlite3.Row) -> str:
        return " at ".join(filter(None, [row["role"], row["company"]])) or f"Post by {row['author']}"

    def links(row: sqlite3.Row) -> str:
        apply = f"\n    Apply: {row['apply_url']}" if row["apply_url"] else ""
        return f"{apply}\n    Post: {row['link'] or posts.search_link(row['author'], row['body'])}"

    sections = [
        ("Applied", [f"{job(r)} -> {r['recipient']}" for r in by_status.get("applied", [])]),
        ("Apply yourself", [f"{job(r)} ({r['reason']}){links(r)}" for r in by_status.get("link", [])]),
        ("Waiting to be sent", [
            f"{job(r)} -> {r['to_email']}" for r in by_status.get("pending", []) if r["approval"] != "waiting"]),
        ("Please check: may not have arrived", [
            f"{job(r)} -> {r['recipient']} ({r['reason']})" for r in by_status.get("failed", [])]),
        ("Warnings", [*session_warnings(conn, now), *usage["warnings"]]),
    ]  # fmt: skip
    counts = ", ".join(f"{len(by_status.get(s, []))} {s}" for s in ("applied", "link", "pending", "skipped", "failed"))
    lines = [f"Since {datetime.fromisoformat(since).astimezone():%d %b %H:%M}: {len(rows)} posts ({counts})."]
    if waiting := db.waiting(conn):
        lines += ["", f"{waiting} applications waiting for your approval — open Antar (`antar ui`) to review."]
    if cvs := cv_counts(Counter(row["cv"] for row in by_status.get("applied", []))):
        lines += ["", f"CVs sent: {cvs}."]
    for title, items in sections:
        if items:
            lines += ["", f"{title}:", *(f"  - {item}" for item in items)]
    lines += ["", f"{usage['runs']} runs used {usage['input']:,} input and {usage['output']:,} output LLM tokens."]
    return "\n".join(lines) + "\n"


def cv_counts(kinds: Counter[str]) -> str:
    names = {"tailored": "tailored", "fallback": "original (tailoring failed)", "original": "original"}
    return ", ".join(f"{kinds[kind]} {name}" for kind, name in names.items() if kinds[kind])


def session_warnings(conn: sqlite3.Connection, now: datetime | None = None) -> list[str]:
    found = []
    cooldown = db.get_state(conn, "cooldown_until")
    if cooldown > db.iso(now or datetime.now(UTC)):
        until = datetime.fromisoformat(cooldown).astimezone()
        found.append(f"LinkedIn showed a security or limit page. Searching is paused until {until:%d %b %H:%M}.")
    if db.get_state(conn, "linkedin") == "expired":
        found.append("LinkedIn sign-in expired. Run: antar login linkedin")
    if db.get_state(conn, "llm") == "expired":
        found.append("The LLM login stopped working. Run: antar setup llm")
    return found
