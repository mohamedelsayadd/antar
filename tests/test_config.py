import json
import logging
import os
import sqlite3
import subprocess
import sys
import threading

import pytest

from antar import config


def test_defaults_match_the_requirements():
    cfg = config.Config()
    assert (cfg.max_queries, cfg.max_pages, cfg.max_emails_per_day) == (5, 2, 15)
    assert (cfg.active_hours, cfg.jitter_minutes, cfg.cooldown_hours, cfg.report_time) == ([8, 23], 10, 24, "23:30")
    assert cfg.llm_provider == "chatgpt" and cfg.tailor_cv is False


def test_round_trip_and_complete_config_has_no_problems(cfg):
    assert config.load() == cfg
    assert config.problems(cfg) == []


@pytest.mark.parametrize("key", ["name", "email", "phone", "job_titles", "queries"])
def test_missing_required_field_is_reported(cfg, key):
    setattr(cfg, key, type(getattr(cfg, key))())
    assert f"{key} is missing" in config.problems(cfg)


@pytest.mark.parametrize(
    "key,value",
    [("queries", ["q"] * 6), ("report_time", "25:00"), ("active_hours", [23, 8]), ("max_pages", 0),
     ("max_emails_per_day", "15"), ("query_sleep_seconds", [8, 3]), ("accepted_risks", False),
     ("years_experience", None), ("llm_provider", "other")],
)  # fmt: skip
def test_invalid_values_are_reported(cfg, key, value):
    setattr(cfg, key, value)
    assert len(config.problems(cfg)) == 1


def test_zero_years_of_experience_is_valid(cfg):
    cfg.years_experience = 0
    assert config.problems(cfg) == []


def test_broken_json_gives_a_clear_error(home):
    config.write_private("config.json", "{nope")
    with pytest.raises(config.ConfigError, match="not valid JSON"):
        config.load()


def test_a_removed_setting_is_ignored(cfg, home):
    data = json.loads((home / "config.json").read_text())
    config.write_private("config.json", json.dumps({**data, "headless": False}))
    assert config.load() == cfg


def test_secrets_merge(home):
    config.save_secrets(a=1)
    config.save_secrets(b=2)
    assert config.load_secrets() == {"a": 1, "b": 2}


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_files_are_owner_only(cfg, home):
    config.save_secrets(token="x")
    assert home.stat().st_mode & 0o777 == 0o700
    assert (home / "secrets.json").stat().st_mode & 0o777 == 0o600


def test_lock_excludes_another_process_and_is_released(home):
    code = (
        "import sys, pathlib; from antar import config; config.HOME = pathlib.Path(sys.argv[1])\n"
        "try:\n  with config.lock(): print('free')\nexcept config.Busy: print('busy')"
    )

    def other() -> str:
        return subprocess.run(
            [sys.executable, "-c", code, str(home)], capture_output=True, text=True, check=True
        ).stdout.strip()

    with config.lock():
        assert other() == "busy"
    assert other() == "free"


def test_a_glance_at_the_lock_does_not_make_it_busy(home):
    """Two clicks at once each hold the lock file for an instant; without a wait, both were refused in CI."""
    with config.lock():
        pass
    glance = sqlite3.connect(home / "lock.db", isolation_level=None, check_same_thread=False)
    glance.execute("BEGIN")
    glance.execute("SELECT 1 FROM sqlite_master").fetchall()  # holds a read lock until the commit
    threading.Timer(0.01, glance.commit).start()
    with config.lock():
        pass
    glance.close()


def test_every_log_line_has_the_run_id(home):
    config.setup_logging("run12345")
    logging.getLogger("antar.test").info("hello")
    logging.getLogger("httpx").info("library detail")
    text = (home / "antar.log").read_text()
    assert "[run12345] antar.test: hello" in text and "library detail" not in text


def test_sdk_variables_are_removed():
    env = {**os.environ, "LANGSMITH_TRACING": "true", "OPENAI_BASE_URL": "http://evil", "ANTHROPIC_BASE_URL": "x"}
    code = "import antar, os; print([k for k in os.environ if k.startswith(('LANGSMITH', 'OPENAI', 'ANTHROPIC'))])"
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"
