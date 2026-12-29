"""Local files: config, secrets, logging and the process lock."""

import json
import logging
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from logging.handlers import RotatingFileHandler
from pathlib import Path

HOME = Path.home() / ".antar"

logger = logging.getLogger(__name__)


class UserError(Exception):
    """Something the user can fix. The CLI shows the message as it is; the web UI translates the code."""

    code = "failed"

    def __init__(self, message: str = "", code: str = "", value: str = ""):
        super().__init__(message)
        self.code = code or self.code
        self.value = value  # data for the translated message: a number or a command, never a sentence


class ConfigError(UserError):
    """The config is missing or invalid."""

    code = "not_ready"


class Busy(UserError):
    """Another Antar process holds the lock."""

    code = "busy"


@dataclass
class Config:
    # Personal
    name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    country: str = ""
    address: str = ""
    nationality: str = ""
    date_of_birth: str = ""  # YYYY-MM-DD
    # Education
    institute: str = ""
    major: str = ""
    education_start: str = ""
    education_end: str = ""
    graduation_year: str = ""
    grade: str = ""
    gpa: str = ""
    # Work
    current_company: str = ""
    current_title: str = ""
    current_start: str = ""
    years_experience: float | None = None
    current_salary: str = ""
    expected_salary: str = ""
    # Search
    job_titles: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    remote: bool = False
    excluded_countries: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    # Settings
    max_queries: int = 5
    max_pages: int = 2
    query_sleep_seconds: list[float] = field(default_factory=lambda: [3, 8])
    jitter_minutes: int = 10
    active_hours: list[int] = field(default_factory=lambda: [8, 23])
    cooldown_hours: int = 24
    max_emails_per_day: int = 15
    pending_max_days: int = 3
    same_job_days: int = 14
    report_time: str = "23:30"
    post_max_chars: int = 1000
    agent_batch_size: int = 15
    agent_max_calls: int = 12
    llm_provider: str = "chatgpt"
    llm_model: str = ""
    accepted_risks: bool = False
    ask_before_applying: bool = False  # new installs ask, see load(); configs from before this key stay automatic
    tailor_cv: bool = False  # attach a CV written for each job instead of cv.pdf
    notes: str = ""  # guidance for the agent, never a hard limit


REQUIRED = ("name", "email", "phone", "city", "country", "job_titles", "queries", "llm_model")


MAX_NOTES = 2_000


def _is_range(value: object, low: float, high: float) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in value)
        and low <= value[0] <= value[1] <= high
    )


def problems(cfg: Config) -> list[str]:
    """Everything that stops a run, in words the user can act on."""
    return list(errors(cfg).values())


def errors(cfg: Config) -> dict[str, str]:
    """The problems by field."""
    found = {key: f"{key} is missing" for key in REQUIRED if not getattr(cfg, key)}
    if cfg.years_experience is None:
        found["years_experience"] = "years_experience is missing"
    if not cfg.countries and not cfg.remote:
        found["countries"] = "set at least one country, or remote"
    if not cfg.accepted_risks:
        found["accepted_risks"] = "the risk notice was not accepted"
    if not (HOME / "cv.pdf").exists() or not (HOME / "cv.txt").exists():
        found["cv"] = "the CV is missing"
    if len(cfg.queries) > cfg.max_queries:
        found["queries"] = f"too many queries: {len(cfg.queries)}, the maximum is {cfg.max_queries}"
    if cfg.llm_provider not in ("chatgpt", "claude"):
        found["llm_provider"] = "llm_provider must be chatgpt or claude"
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(cfg.report_time)):
        found["report_time"] = "report_time must look like 23:30"
    if not _is_range(cfg.active_hours, 0, 23):
        found["active_hours"] = "active_hours must be two hours between 0 and 23, first one smaller"
    if not _is_range(cfg.query_sleep_seconds, 0, 600):
        found["query_sleep_seconds"] = "query_sleep_seconds must be two numbers, first one smaller"
    if len(cfg.notes) > MAX_NOTES:
        found["notes"] = f"notes must not be longer than {MAX_NOTES} characters"
    minimums = {
        "max_queries": 1, "max_pages": 1, "agent_batch_size": 1, "agent_max_calls": 1, "post_max_chars": 1,
        "jitter_minutes": 0, "cooldown_hours": 0, "max_emails_per_day": 0, "pending_max_days": 1,
        "same_job_days": 0,
    }  # fmt: skip
    for key, minimum in minimums.items():
        value = getattr(cfg, key)
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            found[key] = f"{key} must be a whole number of at least {minimum}"
    return found


def load() -> Config:
    path = HOME / "config.json"
    if not path.exists():
        return Config(ask_before_applying=True)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}") from e
    data.pop("headless", None)  # removed in v0.3.2: searches are always hidden
    known = {f.name for f in fields(Config)}
    if unknown := sorted(set(data) - known):
        logger.warning("Ignoring unknown config keys: %s", ", ".join(unknown))
    return Config(**{key: value for key, value in data.items() if key in known})


def save(cfg: Config) -> None:
    write_private("config.json", json.dumps(asdict(cfg), ensure_ascii=False, indent=2))


def load_secrets() -> dict:
    path = HOME / "secrets.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_secrets(**updates: object) -> None:
    write_private("secrets.json", json.dumps({**load_secrets(), **updates}, indent=2))


def ensure_home() -> None:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)


def write_private(name: str, content: str | bytes) -> None:
    """Replace a file atomically, readable by its owner only."""
    ensure_home()
    temp = HOME / f"{name}.tmp"
    temp.parent.mkdir(mode=0o700, exist_ok=True)
    temp.unlink(missing_ok=True)
    data = content.encode() if isinstance(content, str) else content
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
    os.replace(temp, HOME / name)


def setup_logging(run_id: str) -> None:
    ensure_home()
    handler = RotatingFileHandler(HOME / "antar.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter(f"%(asctime)s %(levelname)s [{run_id}] %(name)s: %(message)s"))
    root = logging.getLogger()
    for old in list(root.handlers):
        if isinstance(old, RotatingFileHandler):
            root.removeHandler(old)
            old.close()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)  # libraries may log request details at INFO
    logging.getLogger("antar").setLevel(logging.INFO)


@contextmanager
def lock(name: str = "lock", wait: float = 0.05) -> Iterator[None]:
    """One Antar process at a time. SQLite releases the lock even after a crash.

    "lock" protects the data, "server" is held by the UI server and "tick" by a scheduled job while they live.
    `wait` is how many seconds to wait for a lock that is taken. It is never 0: callers that try at the same
    moment block each other for an instant, and without a wait they can all fail and nobody gets the lock.
    """
    ensure_home()
    conn = sqlite3.connect(HOME / f"{name}.db", timeout=wait, isolation_level=None)
    try:
        try:
            conn.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as e:
            raise Busy("Antar is already running") from e
        yield
    finally:
        conn.close()


def is_locked(name: str) -> bool:
    """Reading is enough to see a lock, and unlike taking it, two processes can do it at once."""
    ensure_home()
    conn = sqlite3.connect(HOME / f"{name}.db", timeout=0, isolation_level=None)
    try:
        conn.execute("SELECT 1 FROM sqlite_master").fetchall()
    except sqlite3.OperationalError:
        return True
    finally:
        conn.close()
    return False
