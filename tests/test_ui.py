import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fakes import call
from fastapi.testclient import TestClient
from test_db import post
from test_wizard import CV_TEXT, pdf

from antar import __main__ as cli
from antar import (
    agent,
    approvals,
    chatgpt,
    claude,
    config,
    db,
    job,
    linkedin,
    prefill,
    schedule,
    steps,
    tailor,
    ui,
    window,
)

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
BODY = "Hello, I am an AI Engineer at Nile Labs and I built RAG services with FastAPI."


@pytest.fixture
def opened(monkeypatch):
    """URLs that would open in the browser."""
    urls = []
    monkeypatch.setattr(ui.webbrowser, "open", urls.append)
    return urls


@pytest.fixture
def app(home, tmp_path, opened, monkeypatch):
    monkeypatch.setattr(schedule, "is_on", lambda: False)
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<p>page</p>")
    return ui.create_app(PORT, "secret-token", static)


@pytest.fixture
def client(app):
    client = TestClient(app, base_url=URL, headers={"Origin": URL}, raise_server_exceptions=False)
    assert client.get("/?token=secret-token").url == f"{URL}/"
    return client


@pytest.fixture
def llm(monkeypatch):
    monkeypatch.setattr(chatgpt, "list_models", lambda: ["gpt-a", "gpt-b"])
    monkeypatch.setattr(claude, "list_models", lambda key="": ["claude-opus-x", "claude-haiku-x"])
    monkeypatch.setattr(agent, "ask", lambda cfg, system, text: "OK")


def finished(client):
    for _ in range(300):
        if (task := client.get("/api/task").json())["state"] != "running":
            return task
        time.sleep(0.01)
    raise AssertionError("the task did not finish")


# Security


def test_the_link_sets_a_cookie_and_leaves_the_address_bar(app):
    client = TestClient(app, base_url=URL, follow_redirects=False)
    assert client.get("/api/state").status_code == 401
    assert client.get("/?token=wrong").status_code == 403
    assert client.get("/?token=ع").status_code == 403
    response = client.get("/?token=secret-token")
    assert (response.status_code, response.headers["location"]) == (303, "/")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert client.get("/api/state").status_code == 200
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]


def test_a_link_from_the_icon_works_once(app, client, monkeypatch):
    def visit(code):
        browser = TestClient(app, base_url=URL)
        assert browser.get(f"/?code={code}").url == f"{URL}/"
        return browser.get("/api/state").status_code

    code = client.post("/api/link").json()["code"]
    assert [visit(code), visit(code), visit("unknown")] == [200, 401, 401]
    late = client.post("/api/link").json()["code"]
    now = time.monotonic()
    monkeypatch.setattr(ui.time, "monotonic", lambda: now + ui.CODE_SECONDS + 1)
    assert visit(late) == 401


@pytest.mark.parametrize(
    "headers", [{"Host": "evil.com"}, {"Host": f"evil.com:{PORT}"}, {"Host": "127.0.0.1:1"}, {"Origin": "http://evil.com"},
                {"Origin": "http://127.0.0.1:3000"}, {"Origin": ""}],
)  # fmt: skip
def test_other_sites_are_refused(client, headers):
    assert client.patch("/api/config", json={"city": "Giza"}, headers=headers).status_code == 403
    assert config.load().city == ""


def test_no_api_docs_and_every_route_needs_the_session(app):
    client = TestClient(app, base_url=URL, headers={"Origin": URL})
    assert client.get("/openapi.json").status_code == client.get("/docs").status_code == 404
    for route in ui.api.routes:
        for method in route.methods:
            assert client.request(method, route.path).status_code == 401, route.path


def test_secrets_are_never_returned(client, cfg, use_smtp, llm):
    use_smtp()
    tokens = {"access_token": "S3CRET", "refresh_token": "S3CRET", "id_token": "S3CRET"}
    config.save_secrets(gmail_app_password="S3CRET", anthropic_api_key="S3CRET", chatgpt=tokens, claude=tokens)
    answers = [client.get("/api/state"), client.get("/api/llm/models"), client.get("/api/task")]
    answers.append(client.put("/api/gmail", json={"address": "sara@gmail.com", "password": "S3CRET two"}))
    assert config.load_secrets()["gmail_app_password"] == "S3CRETtwo"
    assert [a.status_code for a in answers] == [200] * 4 and "S3CRET" not in "".join(a.text for a in answers)


# Settings


def test_settings_are_shared_with_the_cli(client, cfg, monkeypatch):
    changes = {"ask_before_applying": True, "notes": "no relocation", "active_hours": [9, 17]}
    state = client.patch("/api/config", json=changes).json()
    assert state["config"]["notes"] == "no relocation" and state["missing"] == []
    monkeypatch.setattr(job, "_llm_health", lambda cfg: "ok")
    monkeypatch.setattr(job, "_gmail_health", lambda: "ok")
    assert "asks first" in job.status(config.load())
    cfg.city = "Giza"
    config.save(cfg)  # as the wizard does
    assert client.get("/api/state").json()["config"]["city"] == "Giza"


def test_invalid_settings_name_their_fields(client, cfg):
    response = client.patch("/api/config", json={"email": "x", "report_time": "9", "city": "Giza"})
    assert response.status_code == 422 and response.json()["fields"] == ["email", "report_time"]
    assert client.get("/api/posts?list=other").json()["fields"] == ["list"]
    assert config.load() == cfg


def test_busy_while_another_process_works(client, cfg):
    with config.lock():
        response = client.patch("/api/config", json={"city": "Giza"})
    assert (response.status_code, response.json()["code"]) == (409, "busy")


def test_schedule(client, monkeypatch):
    calls = []
    monkeypatch.setattr(schedule, "turn_on", lambda: calls.append("on"))
    assert client.put("/api/schedule", json={"on": True}).json() == {"on": True} and calls == ["on"]

    def fail():
        raise config.UserError("no", "schedule_failed", "antar tick")

    monkeypatch.setattr(schedule, "turn_off", fail)
    assert client.put("/api/schedule", json={"on": False}).json() == {"code": "schedule_failed", "value": "antar tick"}


def test_unexpected_errors_show_no_details(client, monkeypatch):
    monkeypatch.setattr(approvals, "page", lambda *args: 1 / 0)
    response = client.get("/api/posts?list=link")
    assert (response.status_code, response.json()) == (500, {"code": "failed", "value": ""})


# Status and runs


def test_status(client, cfg, monkeypatch):
    assert client.get("/api/status").json() == {
        "running": False, "last_run": "", "last_result": None, "next_run": "", "schedule": False, "cooldown_until": "",
    }  # fmt: skip
    monkeypatch.setattr(schedule, "is_on", lambda: True)
    cfg.active_hours = [0, 23]
    config.save(cfg)
    assert client.get("/api/status").json()["next_run"]
    (config.HOME / "cv.txt").unlink()
    assert client.get("/api/status").json()["next_run"] == ""


def test_run_now_ignores_the_hours_but_not_the_limits(client, cfg, site, use_smtp, use_openai, monkeypatch):
    smtp = use_smtp()
    pause = time.sleep
    monkeypatch.setattr(time, "sleep", lambda seconds: pause(seconds) if seconds < 1 else pytest.fail("a delay"))
    now = datetime.now().hour
    cfg.active_hours = [(now + 2) % 24] * 2
    cfg.max_emails_per_day, cfg.jitter_minutes = 0, 10
    config.save(cfg)
    with db.connect() as conn:
        db.add_post(conn, post("k1"), "pending")
        db.update_post(conn, "k1", approval="approved", to_email="hr@x.com", subject="S", email_body=BODY)
    use_openai([call("search_linkedin", queries=[0, 1, 2])])
    assert client.post("/api/run").status_code == 202
    assert finished(client)["state"] == "done"
    assert len(site.searched) == 3 and not smtp.sent
    status = client.get("/api/status").json()
    assert status["last_run"] and status["last_result"]["warnings"] == 0 and not status["running"]


def test_run_now_says_why_it_cannot_run(client, cfg, site, use_smtp):
    use_smtp()
    with config.lock():
        client.post("/api/run")
        assert finished(client)["error"]["code"] == "busy"
    with db.connect() as conn:
        db.set_state(conn, "llm", "expired")
    client.post("/api/run")
    assert finished(client)["error"]["code"] == "llm_expired"
    config.save(config.Config())
    client.post("/api/run")
    assert finished(client)["error"]["code"] == "not_ready"


def test_status_shows_a_run_that_is_going_on(app, client, cfg):
    app.state.session.task = ui.Task("run")
    assert client.get("/api/status").json()["running"]
    app.state.session.task = ui.Task("linkedin")
    assert not client.get("/api/status").json()["running"]


# CV


def test_cv_upload_and_prefill(client, monkeypatch):
    assert client.post("/api/cv/prefill").json()["code"] == "cv_missing"
    assert client.put("/api/cv", content=pdf("x")).json()["code"] == "cv_scan"
    assert client.put("/api/cv", content=b"word").json()["code"] == "cv_unreadable"
    assert "cv" not in client.put("/api/cv", content=pdf(CV_TEXT)).json()["missing"]

    client.patch("/api/config", json={"major": "Physics"})
    found = {"major": "Computer Science", "current_company": "Nile Labs"}
    monkeypatch.setattr(prefill, "extract", lambda cfg, cv: found)
    assert client.post("/api/cv/prefill").status_code == 202
    result = finished(client)["result"]
    assert result == {"fields": {"current_company": "Nile Labs"}, "private": ["nationality"]}
    assert config.load().current_company == ""  # only proposed


def test_cv_size_limit(client, monkeypatch):
    monkeypatch.setattr(steps, "MAX_CV_BYTES", 10)
    assert client.put("/api/cv", content=pdf(CV_TEXT)).json()["code"] == "cv_too_large"


def test_failed_prefill_has_a_reason(client, cfg, monkeypatch):
    def fail(cfg, cv):
        raise RuntimeError("usage_limit_exceeded")

    monkeypatch.setattr(prefill, "extract", fail)
    client.post("/api/cv/prefill")
    assert finished(client)["error"] == {"code": "llm_limit", "value": ""}


def test_a_useless_answer_about_the_cv_is_a_failure(client, cfg, llm):
    client.post("/api/cv/prefill")
    assert finished(client)["error"] == {"code": "cv_not_read", "value": ""}


# LLM


def test_chatgpt_sign_in(client, llm, opened, monkeypatch):
    proceed = threading.Event()

    def sign_in(show, open_url):
        open_url("https://auth.openai.com/x")
        proceed.wait(5)

    monkeypatch.setattr(chatgpt, "sign_in", sign_in)
    client.post("/api/llm/chatgpt")
    while not client.get("/api/task").json()["link"]:
        time.sleep(0.01)
    assert client.post("/api/llm/chatgpt").json()["link"] == opened[-1] == "https://auth.openai.com/x"
    assert client.post("/api/linkedin").json()["code"] == "busy"
    proceed.set()
    assert finished(client)["result"] == {"model": "gpt-a"}
    assert config.load().llm_model == "gpt-a" and client.get("/api/state").json()["llm"] == "ok"
    assert client.get("/api/llm/models").json() == {"models": ["gpt-a", "gpt-b"], "model": "gpt-a"}
    assert client.put("/api/llm/model", json={"model": "gpt-b"}).json() == {"model": "gpt-b"}


@pytest.mark.parametrize(
    "error,code",
    [
        (chatgpt.SignInError("x", "sign_in_timeout"), "sign_in_timeout"),
        (chatgpt.SignInError("x"), "sign_in_failed"),
        (OSError(), "llm_failed"),
    ],
)
def test_failed_chatgpt_sign_in(client, monkeypatch, error, code):
    def sign_in(**_):
        raise error

    monkeypatch.setattr(chatgpt, "sign_in", sign_in)
    client.post("/api/llm/chatgpt")
    assert finished(client)["error"]["code"] == code


def test_claude_sign_in(client, llm, monkeypatch):
    assert client.post("/api/llm/claude/code", json={"code": "x"}).json()["code"] == "sign_in_not_started"
    assert client.post("/api/llm/claude", json={"accept_risk": False}).json()["code"] == "risk_not_accepted"
    url = client.post("/api/llm/claude", json={"accept_risk": True}).json()["url"]
    state = url.split("state=")[1]
    assert client.post("/api/llm/claude/code", json={"code": "code#wrong"}).json()["code"] == "sign_in_failed"
    tokens = {"access_token": "a", "refresh_token": "r"}
    monkeypatch.setattr(claude, "_post_token", lambda **_: tokens)
    assert client.post("/api/llm/claude/code", json={"code": f"code#{state}"}).json() == {"model": "claude-haiku-x"}
    assert config.load().llm_provider == "claude"


def test_claude_key(client, llm, monkeypatch):
    monkeypatch.setattr(claude, "save_key", lambda key: config.save_secrets(anthropic_api_key=key))
    assert client.post("/api/llm/claude/key", json={"key": " sk "}).json() == {"model": "claude-haiku-x"}
    assert config.load_secrets()["anthropic_api_key"] == "sk"
    assert client.get("/api/state").json()["llm_key"] is True


def test_openai_key(client, llm, monkeypatch):
    monkeypatch.setattr(chatgpt, "save_key", lambda key: config.save_secrets(openai_api_key=key))
    assert client.get("/api/state").json()["llm_key"] is False
    assert client.post("/api/llm/chatgpt/key", json={"key": " sk "}).json() == {"model": "gpt-a"}
    assert config.load_secrets()["openai_api_key"] == "sk" and config.load().llm_provider == "chatgpt"
    assert client.get("/api/state").json()["llm_key"] is True
    assert client.post("/api/llm/other/key", json={"key": "sk"}).status_code == 422


# Gmail and LinkedIn


def test_gmail(client, cfg, use_smtp):
    import smtplib

    use_smtp(login=smtplib.SMTPAuthenticationError(535, b"no"))
    login = {"address": "sara@gmail.com", "password": "abcd efgh"}
    assert client.put("/api/gmail", json=login).json()["code"] == "gmail_refused"
    assert client.put("/api/gmail", json={**login, "address": "x"}).json()["fields"] == ["address"]
    assert client.put("/api/gmail", json={**login, "password": " "}).json()["fields"] == ["password"]
    smtp = use_smtp()
    saved = client.put("/api/gmail", json=login).json()["gmail"]
    assert saved == {"address": "sara@gmail.com", "saved": True}
    assert client.post("/api/gmail/test").json() == {"to": "sara@example.com"}
    assert [m["Subject"] for m in smtp.sent] == ["Antar: test email"]
    use_smtp(login=TimeoutError())
    assert client.post("/api/gmail/test").json()["code"] == "test_email_failed"


@pytest.fixture
def linkedin_login(site, monkeypatch):
    monkeypatch.setattr(linkedin, "install_browser", lambda: None)
    monkeypatch.setattr(linkedin, "sign_in", lambda: None)
    return site


def test_linkedin(client, linkedin_login, cfg):
    client.post("/api/linkedin")
    assert finished(client)["result"] == {"search": "ok"} and client.get("/api/state").json()["linkedin"] == "ok"
    linkedin_login.results[cfg.queries[0]] = "a page Antar does not know"
    client.post("/api/linkedin")
    assert finished(client)["result"] == {"search": "warning"}
    linkedin_login.results[cfg.queries[0]] = linkedin.Blocked("check")
    client.post("/api/linkedin")
    assert finished(client)["error"]["code"] == "linkedin_search"


def test_linkedin_before_the_cv_skips_the_search(client, linkedin_login):
    client.post("/api/linkedin")
    assert finished(client)["result"] == {"search": "skipped"}


def test_closed_linkedin_window(client, monkeypatch):
    def closed():
        raise config.UserError("closed", "linkedin_closed")

    monkeypatch.setattr(linkedin, "install_browser", lambda: None)
    monkeypatch.setattr(linkedin, "sign_in", closed)
    client.post("/api/linkedin")
    assert finished(client)["error"]["code"] == "linkedin_closed"


# Dashboard


@pytest.fixture
def drafts(cfg, use_smtp):
    with db.connect() as conn:
        for n in range(2):
            db.add_post(conn, post(f"d{n}", body=f"AI Engineer, hr{n}@x.com"), "pending")
            db.update_post(conn, f"d{n}", approval="waiting", to_email=f"hr{n}@x.com", subject="S", email_body=BODY)
    return use_smtp()


def test_stats(client, drafts):
    client.post("/api/posts/d0/approve", json={"subject": "S", "body": BODY})
    stats = client.get("/api/stats").json()
    assert (len(stats["days"]), stats["applied_week"], stats["waiting"], stats["link"]) == (7, 1, 1, 0)
    assert set(stats["days"][-1]) == {"date", "applied", "link", "skipped"}
    assert len(client.get("/api/stats?days=30").json()["days"]) == 30
    refused = client.get("/api/stats?days=8")
    assert (refused.status_code, refused.json()) == (422, {"code": "invalid", "value": "", "fields": ["days"]})
    client.cookies.clear()
    assert client.get("/api/stats").status_code == 401


def test_approval_flow(client, drafts):
    waiting = client.get("/api/posts?list=waiting").json()
    assert waiting["total"] == client.get("/api/state").json()["waiting"] == 2
    assert (waiting["items"][0]["to"], waiting["items"][0]["body"]) == ("hr1@x.com", BODY)
    refused = client.post("/api/posts/d0/approve", json={"subject": "S", "body": "I have 9 years"})
    assert (refused.status_code, refused.json()["problems"]) == (422, [{"code": "numbers", "value": "9"}])
    approved = client.post("/api/posts/d0/approve", json={"subject": "New", "body": BODY})
    assert approved.json() == {"result": "applied", "reason": ""}
    (applied,) = client.get("/api/posts?list=applied").json()["items"]
    assert (applied["subject"], applied["body"], applied["to"]) == ("New", BODY, "hr0@x.com")
    assert client.post("/api/posts/d1/reject").json() == {"result": "skipped"}
    assert client.post("/api/posts/d1/reject").json()["code"] == "already_decided"
    assert len(drafts.sent) == 1


def test_a_double_click_sends_one_email(client, drafts):
    def click(_):
        return client.post("/api/posts/d0/approve", json={"subject": "S", "body": BODY}).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(click, range(4)))
    assert codes == [200, 409, 409, 409] and len(drafts.sent) == 1


def test_no_approval_during_a_run(client, drafts):
    with config.lock():
        response = client.post("/api/posts/d0/approve", json={"subject": "S", "body": BODY})
    assert (response.status_code, response.json()["code"]) == (409, "busy") and drafts.sent == []


# CVs


@pytest.fixture
def link_post(cfg, tailoring):
    with db.connect() as conn:
        db.add_post(conn, post("l1", body="Apply through our form"), "link")
        db.update_post(conn, "l1", role="Backend Developer")
        conn.execute("UPDATE posts SET updated_at = '2026-12-01T00:00:00+00:00'")
    return tailoring


def test_a_cv_is_written_on_the_first_click_only(client, link_post, home):
    def item():
        return client.get("/api/posts?list=link").json()["items"][0]

    assert item()["cv"] == "" and client.get("/api/posts/l1/cv").json()["code"] == "cv_not_found"
    for _ in range(2):
        assert client.post("/api/posts/l1/cv").status_code == 202
        assert (finished(client)["name"], finished(client)["state"]) == ("cv-l1", "done")
    assert link_post.created == [("l1", "Backend Developer")] and item()["cv"] == "tailored"
    response = client.get("/api/posts/l1/cv")
    assert response.content == b"tailored for l1" and response.headers["content-type"] == "application/pdf"
    assert 'filename="Sara_Ali_CV.pdf"' in response.headers["content-disposition"]
    with db.connect() as conn:  # the post keeps its place in the list and is not reported again
        assert db.get_post(conn, "l1")["updated_at"] == "2026-12-01T00:00:00+00:00"
    later = time.time() + 10
    os.utime(home / "cv.pdf", (later, later))
    assert item()["cv"] == ""


@pytest.mark.parametrize(
    "failure,code",
    [
        (tailor.TailorError("The CV is longer than 2 pages"), "tailor_failed"),
        (ValueError("usage_limit_exceeded"), "llm_limit"),
        (chatgpt.LoginExpired("Not signed in"), "login_expired"),
    ],
)
def test_a_failed_cv_has_a_reason_and_no_file(client, link_post, failure, code):
    link_post.failure = failure
    client.post("/api/posts/l1/cv")
    assert finished(client)["error"]["code"] == code
    assert client.get("/api/posts/l1/cv").status_code == 400


def test_no_cv_is_written_during_a_run_or_for_other_posts(client, cfg, link_post, drafts):
    for key in ("d0", "unknown", "..%2F..%2Fsecrets"):
        assert client.post(f"/api/posts/{key}/cv").status_code in (400, 404, 405)
        assert client.get(f"/api/posts/{key}x/cv").status_code in (400, 404, 405)
    with config.lock():
        client.post("/api/posts/l1/cv")
        assert finished(client)["error"]["code"] == "busy"
    cfg.tailor_cv = False
    config.save(cfg)
    assert client.post("/api/posts/l1/cv").json()["code"] == "cv_not_found"
    assert link_post.created == []


def test_view_choose_and_download_the_cv_that_was_sent(client, tailoring, drafts):
    config.write_private("cvs/d0.pdf", b"tailored")
    with db.connect() as conn:
        db.update_post(conn, "d0", cv="tailored")
        db.update_post(conn, "d1", cv="tailored")
    config.write_private("cvs/d1.pdf", b"tailored too")
    assert client.get("/api/posts/d0/cv").content == b"tailored"
    client.post("/api/posts/d0/approve", json={"subject": "S", "body": BODY})
    client.post("/api/posts/d1/approve", json={"subject": "S", "body": BODY, "original_cv": True})
    sent = [part.get_content() for message in drafts.sent for part in message.iter_attachments()]
    assert sent == [b"tailored", b"%PDF-1.4 original cv"]
    assert client.put("/api/cv", content=pdf(CV_TEXT)).status_code == 200
    assert [client.get(f"/api/posts/{key}/cv").content for key in ("d0", "d1")] == sent
    assert [item["cv"] for item in client.get("/api/posts?list=applied").json()["items"]] == ["original", "tailored"]


# Start


def test_open_socket_is_local_and_falls_back():
    first = ui.open_socket(0)
    host, port = first.getsockname()
    second = ui.open_socket(port)
    assert host == second.getsockname()[0] == "127.0.0.1" and second.getsockname()[1] != port
    first.close()
    second.close()


def test_stop_waits_for_a_running_step(app, client):
    stopped, finish = [], threading.Event()
    app.state.session.stop = lambda: stopped.append(True)
    app.state.session.start("run", lambda task: finish.wait(5) and {})
    assert client.post("/api/stop").json()["code"] == "busy" and not stopped
    finish.set()
    finished(client)
    assert client.post("/api/stop").status_code == 200 and stopped


def test_opening_with_the_icon_looks_for_an_update_again_after_an_hour(client, monkeypatch):
    asked = []
    monkeypatch.setattr(ui.update, "_latest", lambda: asked.append(1) or "")  # PyPI does not answer

    def last_check(hours):
        with db.connect() as conn:
            db.set_state(conn, "update_checked", db.iso(datetime.now(UTC) - timedelta(hours=hours)))

    last_check(hours=2)
    client.get("/api/update")
    assert not asked
    client.post("/api/link")
    for _ in range(3):
        client.get("/api/update")
    client.post("/api/link")
    client.get("/api/update")
    assert len(asked) == 1


def test_update_stops_the_server_unless_a_step_runs(app, client, monkeypatch):
    calls = []
    monkeypatch.setattr(ui.update, "start", lambda: calls.append("helper"))
    monkeypatch.setattr(ui.update, "check", lambda hours: {"available": True})
    app.state.session.stop = lambda: calls.append("stop")
    assert client.get("/api/update").json() == {"available": True}
    app.state.session.task = ui.Task("run")
    assert client.post("/api/update").json()["code"] == "busy" and not calls
    app.state.session.task = None
    assert client.post("/api/update").status_code == 202 and calls == ["helper", "stop"]


@pytest.fixture
def checks(app, monkeypatch):
    """Calls the hook before each check of an unused server, until it stops."""
    session = app.state.session

    def run(hook):
        done, stopped = [], []

        def sleep(seconds):
            assert seconds == ui.CHECK_SECONDS and not stopped
            done.append(True)
            hook(len(done))

        with monkeypatch.context() as patch:
            patch.setattr(ui.time, "sleep", sleep)
            session.stop = lambda: stopped.append(True)
            ui.stop_when_unused(session)
        assert stopped
        return len(done)

    return run


def test_the_server_stops_ten_minutes_after_the_last_page(app, client, checks):
    app.state.session.was_used = False
    assert ui.CHECK_SECONDS * ui.UNUSED_CHECKS == 600
    assert checks(lambda number: None) == 20
    assert checks(lambda number: number == 20 and client.get("/api/task")) == 40


def test_an_old_page_does_not_keep_the_server_alive(app, checks):
    old = TestClient(app, base_url=URL, cookies={f"antar_{PORT}": "old"})
    assert checks(lambda number: old.get("/api/state")) == 20


def test_the_server_does_not_stop_during_a_step(app, checks):
    task = app.state.session.task = ui.Task("run")
    assert checks(lambda number: number == 50 and setattr(task, "state", "done")) == 69


@pytest.fixture
def served(home, tmp_path, monkeypatch):
    """The arguments of each server that would run."""
    monkeypatch.setattr(ui, "files", lambda name: tmp_path)
    (tmp_path / "ui_static").mkdir()
    (tmp_path / "ui_static" / "index.html").write_text("page")
    servers = []

    def run(self, sockets):
        servers.append((sockets[0].getsockname()[1], json.loads((home / "server.json").read_text())))
        sockets[0].close()

    monkeypatch.setattr(ui.uvicorn.Server, "run", run)
    return servers


def test_the_background_server_opens_nothing_and_can_resume(served, opened, capsys, monkeypatch):
    unused = []
    monkeypatch.setattr(ui, "stop_when_unused", lambda session: unused.append(True))
    assert cli.main(["ui", "--port", "0", "--background"]) == 0
    assert cli.main(["ui", "--port", "0", "--background", "--resume"]) == 0
    assert cli.main(["ui", "--port", "0", "--background"]) == 0
    assert unused == [True] * 3 and opened == [] and capsys.readouterr().out == ""
    assert all(port == file["port"] for port, file in served)
    assert served[0] == served[1] and served[2][1]["token"] != served[0][1]["token"]


def test_a_second_ui_command_opens_the_running_one(served, monkeypatch, capsys):
    shown = []
    monkeypatch.setattr(window, "show", lambda: shown.append(True))
    with config.lock("server"):
        assert cli.main(["ui"]) == 0
    assert shown and not served and "already running" in capsys.readouterr().out


def test_command_opens_the_page_with_the_token(home, tmp_path, opened, monkeypatch, capsys):
    monkeypatch.setattr(ui, "files", lambda name: tmp_path)
    assert cli.main(["ui", "--port", "0"]) == 1 and "npm" in capsys.readouterr().err
    (tmp_path / "ui_static").mkdir()
    (tmp_path / "ui_static" / "index.html").write_text("page")

    monkeypatch.setattr(ui, "stop_when_unused", lambda session: pytest.fail("only in the background"))

    def run(self, sockets):
        client = TestClient(self.config.app, base_url=opened[0].split("/?")[0])
        assert client.get(opened[0]).text == "page" and client.get("/api/state").status_code == 200
        assert not self.config.access_log
        sockets[0].close()

    monkeypatch.setattr(ui.uvicorn.Server, "run", run)
    assert cli.main(["ui", "--port", "0"]) == 0
    token = opened[0].split("token=")[1]
    assert opened[0].startswith("http://127.0.0.1:") and token not in (home / "antar.log").read_text()
