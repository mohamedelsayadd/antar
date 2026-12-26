import os
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from antar import config, running

_LOCAL_BROWSERS = Path(__file__).parent.parent / ".browsers"
if _LOCAL_BROWSERS.exists():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own empty data folder."""
    path = tmp_path / "antar"
    monkeypatch.setattr(config, "HOME", path)
    monkeypatch.setattr(running, "processes", dict)  # a test must never end a job of this computer
    return path


@pytest.fixture
def cfg(home):
    """A complete, valid config with a CV."""
    config.write_private("cv.pdf", b"%PDF-1.4 original cv")
    config.write_private(
        "cv.txt",
        "Sara Ali\nAI Engineer at Nile Labs since 2024\nBuilt RAG services with FastAPI and PostgreSQL\n"
        "BSc Computer Science, Cairo University, 2020 - 2024\nhttps://github.com/sara-ali\n",
    )
    cfg = config.Config(
        name="Sara Ali", email="sara@example.com", phone="+201000000000", city="Cairo", country="Egypt",
        address="12 Tahrir Street, Dokki, Cairo", nationality="Egyptian", date_of_birth="1999-03-12",
        institute="Cairo University", major="Computer Science", current_company="Nile Labs",
        current_title="AI Engineer", years_experience=2, current_salary="25,000 EGP", expected_salary="40,000 EGP",
        job_titles=["AI Engineer"], countries=["Egypt"], remote=True, excluded_countries=["India"],
        queries=['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote'],
        query_sleep_seconds=[0, 0], jitter_minutes=0, llm_model="test-model", accepted_risks=True,
    )  # fmt: skip
    config.save(cfg)
    return cfg


@pytest.fixture
def cairo(monkeypatch):
    """The computer is in Cairo: UTC+2 in winter, UTC+3 in summer."""
    if not hasattr(time, "tzset"):
        pytest.skip("needs tzset")
    monkeypatch.setenv("TZ", "Africa/Cairo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def use_openai(monkeypatch):
    """Send all model calls to a FakeOpenAI with the given steps."""
    from fakes import FakeOpenAI

    from antar import chatgpt

    original = chatgpt.chat_model

    def use(*steps) -> FakeOpenAI:
        fake = FakeOpenAI(*steps)
        monkeypatch.setattr(chatgpt, "access_token", lambda force=False: "test-token")
        monkeypatch.setattr(chatgpt, "chat_model", lambda model: original(model, http_client=fake.client()))
        return fake

    return use


@pytest.fixture
def tailoring(cfg, monkeypatch):
    """The setting is on, and each CV is written without an LLM or a browser. `failure` may hold an exception."""
    from antar import tailor

    cfg.tailor_cv = True
    config.save(cfg)
    state = SimpleNamespace(created=[], failure=None)

    def create(cfg, key, role, post):
        if tailor.is_fresh(key):
            return
        state.created.append((key, role))
        if state.failure:
            raise state.failure
        config.write_private(f"cvs/{key}.pdf", f"tailored for {key}".encode())

    monkeypatch.setattr(tailor, "create", create)
    return state


class FakeSMTP:
    """Records messages; `send` holds one failure (or None) per message."""

    def __init__(self, login: Exception | None, send: list):
        self.sent = []
        self.login_error = login
        self.failures = list(send)

    def __call__(self, host, port, timeout):
        assert (host, port) == ("smtp.gmail.com", 465) and timeout
        return self

    def login(self, user, password):
        if self.login_error:
            raise self.login_error

    def send_message(self, message):
        failure = self.failures.pop(0) if self.failures else None
        if failure:
            raise failure
        self.sent.append(message)

    def close(self):
        pass


@pytest.fixture
def use_smtp(monkeypatch):
    from antar import mail

    config.save_secrets(gmail_address="sara@gmail.com", gmail_app_password="app-password")

    def use(login=None, send=()):
        fake = FakeSMTP(login, send)
        monkeypatch.setattr(mail.smtplib, "SMTP_SSL", fake)
        return fake

    return use


class FakePage:
    closed = False

    def is_closed(self):
        return self.closed


class FakeLinkedIn:
    """Search results by query; a value may also be an exception to raise. Queries in `closes` close the page."""

    def __init__(self):
        self.results = {}
        self.searched = []
        self.closes = set()
        self.urns = []
        self.opened = 0
        self.active = 0
        self.signed_in = True

    @contextmanager
    def open_browser(self, headless=True):
        assert headless, "a search must never show the browser"
        assert self.active == 0, "two browsers on one profile"
        self.opened += 1
        self.active += 1
        time.sleep(0.02)
        yield SimpleNamespace(new_page=FakePage)
        self.active -= 1

    def search_posts(self, page, query, max_pages):
        assert not page.closed, "a closed page was used again"
        self.searched.append((query, max_pages))
        if query in self.closes:
            page.closed = True
            raise RuntimeError("Target page, context or browser has been closed")
        result = self.results[query]
        if isinstance(result, Exception):
            raise result
        if isinstance(result, str):
            return result, self.urns, []
        text = "".join(f"Feed post\n{author}\n1h •\n{body}\n" for author, body in result) or "No results found"
        return text, self.urns, []


@pytest.fixture
def site(monkeypatch):
    from antar import linkedin

    fake = FakeLinkedIn()
    queries = ['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote']
    fake.results = dict.fromkeys(queries, [])
    monkeypatch.setattr(linkedin, "open_browser", fake.open_browser)
    monkeypatch.setattr(linkedin, "time_limit", lambda *_: nullcontext())
    monkeypatch.setattr(linkedin, "is_signed_in", lambda context: fake.signed_in)
    monkeypatch.setattr(linkedin, "search_posts", fake.search_posts)
    return fake
