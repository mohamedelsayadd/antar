import smtplib
from datetime import UTC, datetime, timedelta

import pytest
from test_db import post

from antar import config, db, mail

NOW = datetime(2026, 12, 24, 21, 30, tzinfo=UTC)


@pytest.fixture
def smtp(cfg, use_smtp):
    return use_smtp()


def test_application_has_the_original_cv_and_signature(cfg, smtp):
    mail.send(
        mail.application(
            cfg, "hr@example.com", "AI Engineer\r\nBcc: evil@example.com", "Hello", b"%PDF-1.4 original cv"
        )
    )
    message = smtp.sent[0]
    assert message["To"] == "hr@example.com" and message["Bcc"] is None
    assert message["From"] == "Sara Ali <sara@gmail.com>"
    assert message.get_body().get_content() == "Hello\n\nSara Ali\n+201000000000\nsara@example.com\n"
    (cv,) = message.iter_attachments()
    assert cv.get_filename() == "Sara_Ali_CV.pdf" and cv.get_content() == b"%PDF-1.4 original cv"


def test_wrong_password(cfg, use_smtp):
    use_smtp(login=smtplib.SMTPAuthenticationError(535, b"bad"))
    with pytest.raises(config.UserError, match="app password"):
        mail.check_login()
    with pytest.raises(mail.NotSent):
        mail.notify(cfg, "x", "y")


@pytest.mark.parametrize(
    "failure,expected",
    [
        (smtplib.SMTPRecipientsRefused({}), mail.NotSent),
        (smtplib.SMTPDataError(550, b"limit"), mail.NotSent),
        (smtplib.SMTPServerDisconnected("gone"), mail.DeliveryUnknown),
        (TimeoutError(), mail.DeliveryUnknown),
    ],
)
def test_definite_and_unknown_failures(cfg, use_smtp, failure, expected):
    use_smtp(send=[failure])
    with pytest.raises(expected):
        mail.notify(cfg, "x", "y")


def add(conn, key, status, when, **values):
    db.add_post(conn, post(key), status)
    db.update_post(conn, key, **values)
    conn.execute("UPDATE posts SET updated_at = ? WHERE key = ?", (db.iso(when), key))


def test_report(cfg, smtp):
    with db.connect() as conn:
        hour = timedelta(hours=1)
        add(conn, "a", "applied", NOW - hour, role="AI Engineer", company="Nile", recipient="hr@nile.com")
        add(conn, "b", "link", NOW - 30 * hour, role="ML Engineer", reason="Easy Apply", link="https://x/posts/b",
            apply_url="https://x/form")  # fmt: skip
        add(conn, "c", "link", NOW - hour, reason="no decision")
        add(conn, "d", "failed", NOW - hour, reason="delivery unknown", recipient="hr@delta.com")
        add(conn, "old", "applied", NOW - 80 * hour, role="Old job", recipient="old@old.com")
        db.set_state(conn, "last_report", db.iso(NOW - 48 * hour))
        db.set_state(conn, "linkedin", "expired")
        mail.add_usage(conn, {"input": 1000, "output": 50}, ["Query not searched: q"])
        mail.add_usage(conn, {"input": 500, "output": 5}, ["Query not searched: q"])
        mail.send_report(conn, cfg, NOW)
        text = smtp.sent[0].get_content()
        assert "4 posts (1 applied, 2 link, 0 pending, 0 skipped, 1 failed)" in text
        assert "AI Engineer at Nile -> hr@nile.com" in text and "https://x/posts/b" in text
        assert "Apply: https://x/form" in text and "Post: https://www.linkedin.com/search/results/content/?" in text
        assert "delivery unknown" in text and "Old job" not in text
        assert "antar login linkedin" in text and text.count("Query not searched") == 1
        assert "2 runs used 1,500 input and 55 output" in text
        # The next report covers at least 24 hours and starts new totals.
        assert "0 runs" in mail.report(conn, NOW + timedelta(minutes=5))
        assert "AI Engineer at Nile" in mail.report(conn, NOW + timedelta(minutes=5))


def test_report_counts_the_cvs_only_if_tailoring_was_used(cfg, smtp):
    with db.connect() as conn:
        add(conn, "a", "applied", NOW, recipient="a@x.com")
        assert "CVs sent" not in mail.report(conn, NOW)
        for number, kind in enumerate(["tailored", "tailored", "fallback", "original"]):
            add(conn, f"k{number}", "applied", NOW, cv=kind)
        add(conn, "waiting", "pending", NOW, cv="tailored")
        assert "CVs sent: 2 tailored, 1 original (tailoring failed), 1 original." in mail.report(conn, NOW)


def test_failed_report_is_kept_for_later(cfg, use_smtp):
    use_smtp(send=[smtplib.SMTPServerDisconnected("gone")])
    with db.connect() as conn:
        with pytest.raises(mail.DeliveryUnknown):
            mail.send_report(conn, cfg, NOW)
        assert db.get_state(conn, "last_report") == ""
