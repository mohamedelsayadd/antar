import logging
import os
import smtplib
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_db import post

from antar import config, db, job, tailor, tools

BODY = "Hello, I am an AI Engineer at Nile Labs and I built RAG services with FastAPI."


@pytest.fixture
def box(cfg, use_smtp):
    """Four posts in the batch, one outside it."""
    with db.connect() as conn:
        for n in range(4):
            db.add_post(conn, post(f"p{n}", body=f"AI Engineer. Send your CV to hr{n}@x.com"), "new")
        db.add_post(conn, post("same", body="AI Engineer. Send your CV to hr0@x.com"), "new")
        box = tools.Toolbox(cfg)
        box.smtp = use_smtp()
        box.next_batch()
        db.add_post(conn, post("outside", body="AI Engineer, hr9@x.com"), "new")
    return box


def send(box, key="p0", to="hr0@x.com", **changes):
    arguments = {
        "post_id": key, "to": to, "role": "AI Engineer", "company": f"Company {key}", "subject": "AI Engineer",
        "body": BODY, "evidence": ["AI Engineer at Nile Labs"], **changes,
    }  # fmt: skip
    return {t.name: t for t in box.tools()}["send_email"].invoke(arguments)


def row(key):
    with db.connect() as conn:
        return db.get_post(conn, key)


def test_send(box):
    assert send(box, to=" HR0@x.com ") == "Sent."
    saved = row("p0")
    assert (saved["status"], saved["recipient"], saved["company"]) == ("applied", "hr0@x.com", "Company p0")
    assert saved["sent_at"] and saved["email_body"] == BODY
    assert box.smtp.sent[0]["To"] == "hr0@x.com"


@pytest.mark.parametrize("key,to", [("p0", "boss@evil.com"), ("p0", "hr1@x.com"), ("outside", "hr9@x.com"),
                                    ("nope", "hr0@x.com"), ("p0", "hr0@x.com, boss@evil.com")])  # fmt: skip
def test_wrong_recipient_or_post_is_refused(box, key, to):
    assert send(box, key, to).startswith("Refused")
    assert box.smtp.sent == []


def test_an_address_is_never_used_twice(box):
    send(box, "p0")
    assert send(box, "p0").startswith("Refused")
    assert send(box, "same") == "Skipped: already applied."
    assert row("same")["reason"] == "already applied" and len(box.smtp.sent) == 1


def test_same_company_and_role_is_skipped(box):
    send(box, "p0", company="Nile")
    assert send(box, "p1", "hr1@x.com", company=" NILE", role="ai engineer") == "Skipped: already applied to this job."
    assert send(box, "p2", "hr2@x.com", company="Nile", role="Data Engineer") == "Sent."


def test_parallel_sends_to_one_address(box):
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda key: send(box, key), ["p0", "same"]))
    assert len(box.smtp.sent) == 1


def test_parallel_sends_respect_the_daily_cap(box, cfg):
    cfg.max_emails_per_day = 2
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda n: send(box, f"p{n}", f"hr{n}@x.com"), range(4)))
    assert sorted(results) == ["Queued: the daily limit is reached."] * 2 + ["Sent."] * 2
    assert len(box.smtp.sent) == 2
    with db.connect() as conn:
        assert [r["reason"] for r in db.with_status(conn, "pending")] == ["daily limit"] * 2


def test_one_rewrite_then_link(box):
    assert "Fix these problems" in send(box, body="I have 9 years of experience.")
    assert row("p0")["status"] == "new"
    assert "Refused twice" in send(box, body="I have 8 years of experience.")
    assert (row("p0")["status"], row("p0")["reason"]) == ("link", "failed safety check")
    assert "Fix these problems" in send(box, "p1", "hr1@x.com", body="See evil.com")
    assert send(box, "p1", "hr1@x.com") == "Sent."


def test_definite_failure_can_be_sent_later(box, use_smtp):
    use_smtp(login=TimeoutError())
    assert send(box).startswith("Queued")
    saved = row("p0")
    assert (saved["status"], saved["recipient"], saved["sent_at"], saved["to_email"]) == (
        "pending", None, None, "hr0@x.com",
    )  # fmt: skip


def test_unknown_delivery_is_never_repeated(box, use_smtp):
    use_smtp(send=[smtplib.SMTPServerDisconnected("gone")])
    assert send(box).startswith("Delivery is unknown")
    assert row("p0")["status"] == "failed" and row("p0")["recipient"] == "hr0@x.com"
    assert send(box, "same") == "Skipped: already applied."


def test_record_decisions(box):
    record = next(t for t in box.tools() if t.name == "record_decisions")
    result = record.invoke({"decisions": [
        {"post_id": "p0", "decision": "link", "reason": "Easy Apply", "role": "AI Engineer", "company": "Nile"},
        {"post_id": "p1", "decision": "skip", "reason": "Not a job"},
        {"post_id": "outside", "decision": "skip", "reason": "x"},
    ]})  # fmt: skip
    assert result == "Saved 2. Refused, unknown or already decided: ['outside']"
    assert (row("p0")["status"], row("p1")["status"], row("outside")["status"]) == ("link", "skipped", "new")
    assert send(box, "p0").startswith("Refused")
    assert box.open_posts() == ["p2", "p3", "same"] and not box.is_done()


def test_an_apply_url_must_be_in_the_post(box):
    url = "https://lnkd.in/ecJw-pGR"
    with db.connect() as conn:
        for key in ("p0", "p1"):
            db.update_post(conn, key, body=f"AI Engineer. Apply: {url}.")
    record = next(t for t in box.tools() if t.name == "record_decisions")
    decision = {"decision": "link", "reason": "Fits. Apply through their form."}
    record.invoke({"decisions": [
        {**decision, "post_id": "p0", "apply_url": url},
        {**decision, "post_id": "p1", "apply_url": "https://evil.com/form"},
        {**decision, "post_id": "p2"},
    ]})  # fmt: skip
    assert [row(key)["apply_url"] for key in ("p0", "p1", "p2")] == [url, "", ""]
    assert row("p1")["status"] == "link"


def test_no_search_tool_without_a_search(box):
    assert [t.name for t in box.tools()] == ["record_decisions", "send_email"]


# The CV


ORIGINAL = b"%PDF-1.4 original cv"


def attached(box):
    return [part.get_content() for message in box.smtp.sent for part in message.iter_attachments()]


def test_without_tailoring_the_original_is_sent_and_nothing_is_stored(box, home, monkeypatch):
    monkeypatch.setattr(tailor, "create", lambda *args: pytest.fail("the setting is off"))
    assert send(box) == "Sent."
    assert attached(box) == [ORIGINAL] and row("p0")["cv"] == "" and not (home / "cvs").exists()


def test_the_tailored_cv_is_sent(box, tailoring):
    assert send(box, role="Backend Developer") == "Sent."
    assert attached(box) == [b"tailored for p0"] and row("p0")["cv"] == "tailored"
    assert tailoring.created == [("p0", "Backend Developer")] and box.cvs == {"tailored": 1}


def test_nothing_is_tailored_for_refused_or_skipped_emails(box, tailoring):
    send(box, body="I have 9 years of experience")
    send(box, to="boss@evil.com")
    send(box, "same")
    assert len(tailoring.created) == 1
    assert "Skipped" in send(box, "p0")
    assert len(tailoring.created) == 1


@pytest.mark.parametrize("failure", [tailor.TailorError("The CV is longer than 2 pages"), RuntimeError("quotes: Sara")])
def test_any_failure_sends_the_original_and_logs_no_cv_text(box, tailoring, failure, caplog):
    caplog.set_level(logging.INFO)
    tailoring.failure = failure
    assert send(box) == "Sent."
    assert attached(box) == [ORIGINAL] and row("p0")["cv"] == "fallback" and box.cvs == {"fallback": 1}
    assert tailor.path("p0").read_bytes() == ORIGINAL
    assert "Post p0 gets the original CV" in caplog.text and "Sara" not in caplog.text


def test_no_cv_is_tailored_after_the_time_limit(box, tailoring, monkeypatch):
    monkeypatch.setattr(tools, "MAX_TAILOR_SECONDS", -1)
    assert send(box) == "Sent."
    assert attached(box) == [ORIGINAL] and tailoring.created == []


def test_a_queued_email_keeps_its_cv(box, cfg, tailoring):
    cfg.max_emails_per_day = 0
    assert "daily limit" in send(box)
    cfg.max_emails_per_day = 5
    with db.connect() as conn:
        job._send_pending(conn, cfg)
    assert attached(box) == [b"tailored for p0"] and len(tailoring.created) == 1


@pytest.mark.parametrize("change,kind", [("missing", "fallback"), ("new CV", "fallback"), ("off", "")])
def test_a_queued_cv_that_cannot_be_used_is_replaced_by_the_original(box, cfg, tailoring, home, change, kind):
    cfg.max_emails_per_day = 0
    send(box)
    cfg.max_emails_per_day = 5
    if change == "missing":
        tailor.path("p0").unlink()
    elif change == "new CV":
        later = time.time() + 10
        os.utime(home / "cv.pdf", (later, later))
    else:
        cfg.tailor_cv = False
    with db.connect() as conn:
        job._send_pending(conn, cfg)
    assert attached(box) == [ORIGINAL] and (row("p0")["status"], row("p0")["cv"]) == ("applied", kind)


def test_a_full_disk_does_not_stop_the_email(box, tailoring, monkeypatch):
    def full(name, content):
        raise OSError("No space left")

    tailoring.failure = tailor.TailorError("x")
    monkeypatch.setattr(config, "write_private", full)
    assert send(box) == "Sent." and attached(box) == [ORIGINAL]
