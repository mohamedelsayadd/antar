import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from antar import db


def post(key="k1", **values):
    return {"key": key, "author": "A", "headline": "", "age": "1h", "body": "b", "link": "", "query": "q", **values}


def test_post_is_stored_once():
    with db.connect() as conn:
        assert db.add_post(conn, post(), "new")
        assert not db.add_post(conn, post(), "new")
        assert [p["key"] for p in db.with_status(conn, "new")] == ["k1"]


def test_recipient_is_unique():
    with db.connect() as conn:
        db.add_post(conn, post("k1"), "new")
        db.add_post(conn, post("k2"), "new")
        db.update_post(conn, "k1", recipient="hr@example.com")
        assert db.address_used(conn, "HR@example.com")
        with pytest.raises(sqlite3.IntegrityError):
            db.update_post(conn, "k2", recipient="hr@example.com")


def test_state():
    with db.connect() as conn:
        assert db.get_state(conn, "llm") == ""
        db.set_state(conn, "llm", "expired")
        db.set_state(conn, "llm", "ok")
    with db.connect() as conn:
        assert db.get_state(conn, "llm") == "ok"


def test_same_job_window():
    now = datetime.now(UTC)
    with db.connect() as conn:
        db.add_post(conn, post(), "applied")
        db.update_post(conn, "k1", company="Nile Labs", role="AI Engineer", sent_at=db.iso(now - timedelta(days=10)))
        assert db.applied_to_job(conn, " nile labs", "ai engineer", 14)
        assert not db.applied_to_job(conn, "Nile Labs", "AI Engineer", 7)
        assert not db.applied_to_job(conn, "Nile Labs", "Data Engineer", 14)
        assert not db.applied_to_job(conn, "", "", 14)
        assert db.sent_since(conn, now - timedelta(days=11)) == 1
