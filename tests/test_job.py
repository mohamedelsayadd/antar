import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fakes import call, limit_as_429
from test_db import post

from antar import chatgpt, claude, config, db, job, linkedin, mail, tools

QUERY = 'hiring "AI Engineer"'
SEARCH = [call("search_linkedin", queries=[0, 1, 2])]


def view(body: dict) -> dict:
    """The last batch of posts in a request."""
    texts = [i.get("output") or i.get("content") for i in body["input"][1:] if i.get("type") != "function_call"]
    texts = [t if isinstance(t, str) else t[0]["text"] for t in texts]
    return json.JSONDecoder().raw_decode(next(t for t in reversed(texts) if t.startswith("{")))[0]


def skip_all(body):
    return [call("record_decisions", decisions=[
        {"post_id": p["post_id"], "decision": "skip", "reason": "no"} for p in view(body)["posts"]
    ])]  # fmt: skip


def counts():
    with db.connect() as conn:
        return dict(conn.execute("SELECT status, count(*) FROM posts GROUP BY status").fetchall())


def many(number):
    return [(f"Author {n}", f"AI Engineer number {n}") for n in range(number)]


@pytest.fixture
def smtp(cfg, use_smtp):
    return use_smtp()


def test_empty_run_makes_exactly_one_llm_call_without_the_profile(cfg, site, smtp, use_openai):
    fake = use_openai(SEARCH)
    summary = job.run(cfg)
    assert len(fake.requests) == 1 and len(site.searched) == 3
    first = json.dumps(fake.requests[0], ensure_ascii=False)
    assert "Sara" not in first and "Nile Labs" not in first
    assert [t["name"] for t in fake.requests[0]["tools"]] == ["search_linkedin", "record_decisions", "send_email"]
    assert summary == "nothing new; 100 input and 10 output tokens"


def test_a_query_invented_by_the_model_is_refused_and_the_run_goes_on(cfg, site, smtp, use_openai):
    fake = use_openai([call("search_linkedin", queries=["hiring CEO"])], [call("search_linkedin", queries=[7])], SEARCH)
    job.run(cfg)
    assert {query for query, _ in site.searched} == set(cfg.queries) and len(site.searched) == 3
    assert len(fake.requests) == 3 and "Refused" in json.dumps(fake.requests[2])


def test_forty_posts_use_one_search_and_three_batches(cfg, site, smtp, use_openai):
    site.results[QUERY] = many(40)
    fake = use_openai(SEARCH, skip_all, skip_all, skip_all)
    job.run(cfg)
    assert [len(view(r)["posts"]) for r in fake.requests[1:]] == [15, 15, 10]
    assert "cv" in view(fake.requests[2]) and "search_linkedin" not in json.dumps(fake.requests[2]["tools"])
    assert counts() == {"skipped": 40} and site.opened == 1


def test_undecided_posts_become_links(cfg, site, smtp, use_openai):
    site.results[QUERY] = many(2)
    use_openai(SEARCH, "I am finished")
    job.run(cfg)
    with db.connect() as conn:
        assert [r["reason"] for r in db.with_status(conn, "link")] == ["no decision"] * 2


def test_unsearched_queries_are_reported(cfg, site, smtp, use_openai):
    use_openai([call("search_linkedin", queries=[1])], "enough")
    assert f"Query not searched: {QUERY}" in job.run(cfg)
    with db.connect() as conn:
        assert f"Query not searched: {QUERY}" in mail.report(conn, datetime.now(UTC))


def test_block_ends_the_run_with_one_alert_and_no_llm_until_the_cooldown_ends(cfg, site, smtp, use_openai):
    site.results = dict.fromkeys(site.results, linkedin.Blocked("LinkedIn shows a security check"))
    fake = use_openai(SEARCH, SEARCH)
    job.run(cfg)
    job.run(cfg)
    assert len(fake.requests) == 1 and len(site.searched) == 1
    (alert,) = smtp.sent
    assert alert["To"] == cfg.email and "security check" in alert.get_content()


def test_expired_session_alerts_once(cfg, site, smtp, use_openai):
    site.signed_in = False
    use_openai(SEARCH)
    job.run(cfg)
    job.run(cfg)
    assert len(smtp.sent) == 1 and "antar login linkedin" in smtp.sent[0].get_content()


def test_unsent_alert_is_kept(cfg, site, use_smtp, use_openai):
    site.signed_in = False
    use_openai(SEARCH)
    use_smtp(login=TimeoutError())
    job.run(cfg)
    smtp = use_smtp()
    job.run(cfg)
    assert len(smtp.sent) == 1


def test_llm_failure_keeps_posts_for_the_next_run(cfg, site, smtp, use_openai):
    site.results[QUERY] = many(3)
    use_openai(SEARCH, limit_as_429())
    assert "usage limit" in job.run(cfg)
    assert counts() == {"new": 3}
    site.results[QUERY] = []
    fake = use_openai(SEARCH, skip_all)
    job.run(cfg)
    assert counts() == {"skipped": 3} and len(fake.requests) == 2


def test_rejected_token_is_refreshed_once_without_a_second_search(cfg, site, smtp, use_openai, monkeypatch):
    site.results[QUERY] = many(2)
    fake = use_openai(SEARCH, httpx.Response(401, json={}), skip_all)
    refreshed = []
    monkeypatch.setattr(chatgpt, "access_token", lambda force=False: refreshed.append(force) or "t")
    job.run(cfg)
    assert refreshed.count(True) == 1 and len(site.searched) == 3 and len(fake.requests) == 3
    assert counts() == {"skipped": 2}


def test_expired_llm_login_alerts_once_and_stops_runs(cfg, site, smtp, use_openai, monkeypatch):
    use_openai()

    def expired(force=False):
        raise chatgpt.LoginExpired("gone")

    monkeypatch.setattr(chatgpt, "access_token", expired)
    job.run(cfg)
    with pytest.raises(config.UserError, match="antar setup llm"):
        job.run(cfg)
    assert len(smtp.sent) == 1 and "antar setup llm" in smtp.sent[0].get_content() and site.opened == 0


def test_crash_while_sending_is_reported_not_repeated(cfg, site, smtp, use_openai):
    with db.connect() as conn:
        db.add_post(conn, post(body="hr@x.com"), "sending")
        db.update_post(conn, "k1", recipient="hr@x.com", sent_at=db.iso(datetime.now(UTC)))
    use_openai(SEARCH)
    job.run(cfg)
    assert counts() == {"failed": 1} and smtp.sent == []


def test_pending_is_sent_first_and_without_the_llm(cfg, site, smtp, use_openai):
    with db.connect() as conn:
        for n in range(3):
            db.add_post(conn, post(f"k{n}"), "pending")
            db.update_post(conn, f"k{n}", to_email=f"hr{n}@x.com", subject="S", email_body="B")
        old = db.iso(datetime.now(UTC) - timedelta(days=4))
        conn.execute("UPDATE posts SET found_at = ? WHERE key = 'k2'", (old,))
        db.set_state(conn, "cooldown_until", "2999-01-01T00:00:00+00:00")
    cfg.max_emails_per_day = 1
    fake = use_openai()
    job.run(cfg)
    assert [m["To"] for m in smtp.sent] == ["hr0@x.com"] and fake.requests == []
    assert counts() == {"applied": 1, "pending": 1, "skipped": 1}


def test_a_run_writes_one_cv_per_email_and_counts_its_tokens(cfg, site, smtp, use_openai, monkeypatch):
    from test_tailor import ANSWER

    from antar import tailor

    cfg.tailor_cv = True
    monkeypatch.setattr(tailor, "render", lambda html: html.encode())
    monkeypatch.setattr(tailor, "count_pages", lambda pdf: 1)
    site.results[QUERY] = [("Mona", "Backend Developer, hr@x.com"), ("Omar", "Not a job")]

    def decide(body):
        first, second = sorted(view(body)["posts"], key=lambda p: p["author"])
        return [
            call("send_email", post_id=first["post_id"], to="hr@x.com", role="Backend Developer", company="Nile",
                 subject="Job", body="I am an AI Engineer at Nile Labs", evidence=["AI Engineer at Nile Labs"]),
            call("record_decisions", decisions=[{"post_id": second["post_id"], "decision": "skip", "reason": "no"}]),
        ]  # fmt: skip

    fake = use_openai(SEARCH, decide, json.dumps(ANSWER))
    summary = job.run(cfg)
    assert len(fake.requests) == 3
    assert summary == "1 applied, 1 skipped; 300 input and 30 output tokens; CVs written: 1 tailored"
    (cv,) = smtp.sent[0].iter_attachments()
    assert b"Backend Developer" in cv.get_content() and cv.get_filename() == "Sara_Ali_CV.pdf"


def test_incomplete_config_stops_before_anything(cfg, site, use_openai):
    cfg.phone = ""
    with pytest.raises(config.ConfigError, match="phone is missing"):
        job.run(cfg)
    assert site.opened == 0


def test_status(cfg, use_smtp, monkeypatch):
    use_smtp()
    monkeypatch.setattr(chatgpt, "list_models", lambda: ["test-model"])
    text = job.status(cfg)
    assert "never" in text and "test-model: ok" in text and "not signed in. Run: antar setup linkedin" in text
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "ok")
    use_smtp(login=TimeoutError())
    cfg.llm_provider = "claude"
    monkeypatch.setattr(claude, "list_models", lambda: ["other"])
    text = job.status(cfg)
    assert "Could not reach Gmail" in text and "no longer available" in text and "LinkedIn:  ok" in text


def test_the_result_is_also_saved_as_data(cfg, site, smtp, use_openai):
    site.results[QUERY] = many(3)
    use_openai(SEARCH, skip_all)
    job.run(cfg)
    with db.connect() as conn:
        assert json.loads(db.get_state(conn, "last_run_result")) == {"counts": {"skipped": 3}, "warnings": 0}


def test_a_run_without_time_left_ends_and_keeps_its_posts(cfg, site, smtp, use_openai, monkeypatch):
    site.results[QUERY] = many(3)

    def time_is_up(body):
        monkeypatch.setattr(tools.Toolbox, "out_of_time", lambda self, needed=0: True)
        return skip_all(body)

    fake = use_openai(SEARCH, time_is_up)
    assert "stopped after 30 minutes" in job.run(cfg)
    assert counts() == {"new": 3} and len(fake.requests) == 2


def test_a_run_that_hangs_ends_its_process_and_frees_the_locks(cfg):
    code = (
        "import sys, time; from pathlib import Path; from antar import config, db, job;"
        "config.HOME = Path(sys.argv[1]); config.setup_logging('test');"
        "job.HARD_LIMIT = 0.5; job._clean_up = lambda *_: time.sleep(60);\n"
        "with config.lock('tick'), config.lock(): job.run(config.load())"
    )
    result = subprocess.run([sys.executable, "-c", code, str(config.HOME)], timeout=30)
    assert result.returncode == 1 and not config.is_locked("tick") and not config.is_locked("lock")
    with db.connect() as conn:
        assert "the run hung" in db.get_state(conn, "last_run_summary")
    assert "did not end" in (config.HOME / "antar.log").read_text(encoding="utf-8")
