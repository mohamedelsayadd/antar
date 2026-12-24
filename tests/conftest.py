import os
from pathlib import Path

import pytest

from antar import config

_LOCAL_BROWSERS = Path(__file__).parent.parent / ".browsers"
if _LOCAL_BROWSERS.exists():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_LOCAL_BROWSERS))


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own empty data folder."""
    path = tmp_path / "antar"
    monkeypatch.setattr(config, "HOME", path)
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
def use_openai(monkeypatch):
    """Send all model calls to a FakeOpenAI with the given steps."""
    from fakes import FakeOpenAI

    from antar import chatgpt

    def use(*steps) -> FakeOpenAI:
        fake = FakeOpenAI(*steps)
        original = chatgpt.chat_model
        monkeypatch.setattr(chatgpt, "access_token", lambda force=False: "test-token")
        monkeypatch.setattr(chatgpt, "chat_model", lambda model: original(model, http_client=fake.client()))
        return fake

    return use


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
