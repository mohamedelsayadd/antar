import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta, timezone

import pytest

from antar import config, db, job, schedule

LOCAL = timezone(timedelta(hours=2))


def at(hour, minute=0, day=24):
    return datetime(2026, 12, day, hour, minute, tzinfo=LOCAL)


@pytest.mark.parametrize(
    "now,last_run,due",
    [
        (at(7, 59), None, False),
        (at(8, 0), None, True),
        (at(23, 45), at(22, 5), True),
        (at(0, 15), at(20), False),
        (at(10, 45), at(10, 2), False),
        (at(11, 0), at(10, 2), True),
        (at(18, 5), at(9, 5), True),
    ],
)
def test_run_due(cfg, now, last_run, due):
    assert schedule.run_due(cfg, db.iso(last_run) if last_run else "", now) is due


@pytest.fixture
def cairo(monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("needs tzset")
    monkeypatch.setenv("TZ", "Africa/Cairo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_report_due(cfg, cairo):
    def due(last, now):
        return schedule.report_due(cfg, db.iso(last.astimezone()), now.astimezone())

    assert not due(datetime(2026, 12, 23, 23, 31), datetime(2026, 12, 24, 23, 29))
    assert due(datetime(2026, 12, 23, 23, 31), datetime(2026, 12, 24, 23, 30))
    assert due(datetime(2026, 12, 21, 23, 31), datetime(2026, 12, 24, 9, 0))  # was off at report time
    assert not due(datetime(2026, 12, 24, 9, 0), datetime(2026, 12, 24, 9, 15))
    # The clock went back at midnight after 29 October 2026: no second report.
    assert not due(datetime(2026, 10, 29, 23, 31), datetime(2026, 10, 30, 9, 0))


@pytest.mark.parametrize(
    "now,last_run,expected",
    [
        (at(10, 20), at(9, 5), at(10, 20)),
        (at(10, 20), at(10, 5), at(11)),
        (at(5, 0), at(23, 5, day=23), at(8)),
        (at(23, 30), at(23, 5), at(8, day=25)),
        (at(23, 30), None, at(23, 30)),
        # The clock goes back at midnight after 29 October 2026, so there is a second 23:00.
        (datetime(2026, 10, 29, 23, 30, tzinfo=timezone(timedelta(hours=3))),
         datetime(2026, 10, 29, 23, 5, tzinfo=timezone(timedelta(hours=3))),
         datetime(2026, 10, 29, 23, tzinfo=LOCAL)),
    ],
)  # fmt: skip
def test_next_run(cfg, cairo, now, last_run, expected):
    assert schedule.next_run(cfg, db.iso(last_run) if last_run else "", now) == expected


def test_next_run_once_a_day(cfg, cairo):
    cfg.active_hours = [9, 9]
    assert schedule.next_run(cfg, db.iso(at(9, 5)), at(9, 30)) == at(9, day=25)


@pytest.fixture
def clock(cairo, monkeypatch):
    """A fake clock that time.sleep moves forward."""

    class Clock(datetime):
        current = at(10, 5)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz or UTC)

        def astimezone(self, tz=None):
            return super().astimezone(tz or LOCAL)

    def sleep(seconds):
        Clock.current += timedelta(seconds=seconds)

    monkeypatch.setattr(schedule, "datetime", Clock)
    monkeypatch.setattr(schedule.time, "sleep", sleep)
    return Clock


@pytest.fixture
def runs(clock, monkeypatch):
    runs = []

    def run(cfg):
        runs.append(clock.current)
        with db.connect() as conn:
            db.set_state(conn, "last_run", db.iso(clock.current))

    monkeypatch.setattr(job, "run", run)
    return runs


def test_one_run_per_hour_and_one_after_sleeping(cfg, clock, runs):
    for minute in (0, 15, 30, 45):
        clock.current = at(10, minute)
        schedule.tick(cfg)
    clock.current = at(18, 50)
    schedule.tick(cfg)
    schedule.tick(cfg)
    assert [(r.hour, r.minute) for r in runs] == [(10, 0), (18, 50)]


def test_jitter_and_a_manual_run_during_it(cfg, clock, runs, monkeypatch):
    cfg.jitter_minutes = 10
    monkeypatch.setattr(schedule.random, "uniform", lambda low, high: high)
    schedule.tick(cfg)
    assert runs == [at(10, 15)]
    clock.current = at(11, 0)

    def sleep(seconds):
        job.run(cfg)

    monkeypatch.setattr(schedule.time, "sleep", sleep)
    schedule.tick(cfg)
    assert len(runs) == 2


def test_report_is_sent_once_and_retried(cfg, clock, runs, use_smtp):
    schedule.tick(cfg)  # the first tick only starts the report period
    clock.current = at(23, 30)
    use_smtp(login=TimeoutError())
    schedule.tick(cfg)
    smtp = use_smtp()
    schedule.tick(cfg)
    schedule.tick(cfg)
    assert [m["Subject"] for m in smtp.sent] == ["Antar: daily report"]


def test_a_failed_run_does_not_stop_the_report(cfg, clock, monkeypatch, use_smtp):
    smtp = use_smtp()
    clock.current = at(23, 30)
    with db.connect() as conn:
        db.set_state(conn, "last_report", db.iso(at(23, 30, day=22)))
    monkeypatch.setattr(job, "run", lambda cfg: 1 / 0)
    schedule.tick(cfg)
    assert len(smtp.sent) == 1


def test_nothing_happens_when_not_ready_or_busy(cfg, clock, runs, monkeypatch):
    def busy():
        raise config.Busy("busy")

    schedule.tick(config.Config())
    monkeypatch.setattr(config, "lock", busy)
    schedule.tick(cfg)
    assert runs == []


def test_an_idle_tick_does_not_load_the_agent():
    code = "import antar.__main__, antar.schedule, sys; print([m for m in sys.modules if m.startswith('langchain')])"
    result = subprocess.run([sys.executable, "-c", code], env=os.environ, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


def test_a_tick_during_an_update_or_another_tick_loads_nothing_and_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / ".antar")
    code = (
        "import sys; from antar import __main__ as cli; code = cli.main(['tick']);"
        "print(code, 'antar.schedule' in sys.modules)"
    )
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}

    def run() -> str:
        return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()

    with config.lock("tick"):
        assert run() == "0 False"
    assert run() == "0 True"  # not ready, but the schedule was asked


def test_locks_are_independent(home):
    with config.lock("server"), config.lock("tick"), config.lock():
        with pytest.raises(config.Busy), config.lock("server"):
            pass
    with config.lock("server"):
        assert config.is_locked("server") and not config.is_locked("tick")
    assert not config.is_locked("server")
