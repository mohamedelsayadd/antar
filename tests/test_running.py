"""Jobs that wait, work or hang while the user wants to update. The jobs are real processes that only sleep."""

import json
import os
import re
import subprocess
import sys
import time

import pytest

from antar import __main__ as cli
from antar import config, db, job, running, schedule, window

ONE_JOB = "with config.lock('tick'):\n    schedule.tick(config.load())"
WAITING = "schedule.random.uniform = lambda *_: 60\n" + ONE_JOB
WORKING = "def run(cfg):\n    with running.recorded('running'): time.sleep(60)\njob.run = run\n" + ONE_JOB
# Versions before 0.7.2 have the same locks and no record.
OLD_WAITING = "with config.lock('tick'): print('ready', flush=True); time.sleep(60)"
OLD_WORKING = "with config.lock('tick'), config.lock(): print('ready', flush=True); time.sleep(60)"
real_processes = running.processes  # conftest hides the real ones


@pytest.fixture
def start(cfg, monkeypatch):
    """Runs code as a scheduled job. The process list shows only these jobs, all as `antar tick`."""
    cfg.active_hours = [0, 23]
    config.save(cfg)
    jobs, ages = [], {}

    def listed():
        found = {j.pid: (ages[j.pid], "/x/python -m antar tick") for j in jobs if j.poll() is None}
        if found and (job := running._recorded()):
            found[job.pid] = (0, "/x/python -m antar tick")  # on Windows a venv's python starts another one
        return found

    def start(code, age=0, phase=""):
        setup = (
            "import sys, time; from pathlib import Path; from antar import config, job, running, schedule;"
            "config.HOME = Path(sys.argv[1])\n"
        )
        process = subprocess.Popen([sys.executable, "-c", setup + code, str(config.HOME)], stdout=subprocess.PIPE)
        jobs.append(process)
        ages[process.pid] = age
        if not phase:
            assert process.stdout.readline()
        deadline = time.monotonic() + 20
        while phase and not ((found := running._recorded()) and found.phase == phase):
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        return process

    monkeypatch.setattr(running, "processes", listed)
    yield start
    for process in jobs:
        process.kill()
        process.wait()
        process.stdout.close()


def make_older(minutes):
    record = json.loads((config.HOME / "job.json").read_text())
    config.write_private("job.json", json.dumps({**record, "started_at": record["started_at"] - minutes * 60}))


def nothing_is_left():
    return not config.is_locked("tick") and not config.is_locked("lock") and not (config.HOME / "job.json").exists()


def test_a_waiting_job_is_stopped_and_the_next_tick_runs(cfg, start, capsys, monkeypatch):
    process = start(WAITING, phase="waiting")
    assert cli.main(["stop", "--for-update"]) == 0
    assert "Antar is waiting to start its next run. Stopping it for the update..." in capsys.readouterr().out
    assert process.wait(10) != 0 and nothing_is_left()
    runs = []
    monkeypatch.setattr(job, "run", runs.append)
    schedule.tick(config.load())
    assert len(runs) == 1


def test_a_working_job_is_not_touched(start, capsys, monkeypatch):
    process = start(WORKING, phase="running")
    make_older(3)
    with pytest.raises(config.Busy) as error:
        running.make_way()
    assert (error.value.code, error.value.value) == ("job_running", "3") and process.poll() is None
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 5:
            process.kill()
            process.wait()

    monkeypatch.setattr(running.time, "sleep", sleep)
    assert cli.main(["stop", "--for-update"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Antar is running a job (started 3 min ago); waiting for it to finish... (at most 30 min)",
        "Still waiting (1 min)...",
    ]


def test_a_job_over_the_time_limit_is_stopped(start, capsys):
    process = start(WORKING, phase="running")
    make_older(34)
    assert cli.main(["stop", "--for-update"]) == 0
    assert "started 34 min ago and hangs" in capsys.readouterr().out
    assert process.wait(10) != 0 and nothing_is_left()


@pytest.mark.parametrize("code,age,is_stopped", [(OLD_WAITING, 60, True), (OLD_WORKING, 60, False),
                                                 (OLD_WORKING, 90 * 60, True)])  # fmt: skip
def test_jobs_of_older_versions(start, code, age, is_stopped):
    process = start(code, age)
    if is_stopped:
        running.make_way()
        assert process.wait(10) != 0 and nothing_is_left()
    else:
        with pytest.raises(config.Busy):
            running.make_way()
        assert process.poll() is None


@pytest.mark.parametrize("command", [None, "/usr/bin/some-other-program"])
def test_the_record_of_a_dead_job_harms_nobody(home, monkeypatch, command):
    """Its process number may belong to another program now."""
    monkeypatch.setattr(running, "_end", lambda *_: pytest.fail("ended a process"))
    monkeypatch.setattr(running, "processes", lambda: {4242: (9999, command)} if command else {})
    config.write_private("job.json", json.dumps({"pid": 4242, "phase": "running", "started_at": 0}))
    running.make_way()
    with config.lock(), pytest.raises(config.Busy) as error:
        running.make_way()
    assert error.value.code == "busy"


def test_ctrl_c_says_how_to_retry(home, monkeypatch, capsys):
    def interrupt(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(running.time, "sleep", interrupt)
    with config.lock():
        assert cli.main(["stop", "--for-update"]) == 130
    output = capsys.readouterr()
    assert "busy with another step; waiting" in output.out and "run the same install line again" in output.err


def test_the_installer_does_not_wait_forever(home, monkeypatch):
    sleeps = []
    monkeypatch.setattr(running.time, "sleep", sleeps.append)
    monkeypatch.setattr(window, "stop", lambda: None)
    monkeypatch.setattr(running, "make_way", lambda say: (_ for _ in ()).throw(config.Busy("busy")))
    with pytest.raises(config.Busy):
        running.stop_for_update()
    assert sum(sleeps) == running.MAX_WAIT


def test_the_status_says_what_runs_now(cfg, start, monkeypatch):
    monkeypatch.setattr(job, "_llm_health", lambda cfg: "ok")
    monkeypatch.setattr(job, "_gmail_health", lambda: "ok")
    monkeypatch.setattr(job.schedule, "is_on", lambda: True)
    assert "Now:       no job is running" in job.status(cfg)
    start(WAITING, phase="waiting")
    assert "Now:       waiting to start its next run" in job.status(cfg)


def test_an_expired_linkedin_sign_in_means_no_search(cfg, site, monkeypatch, caplog):
    monkeypatch.setattr(job, "send_alert", lambda *_: None)
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "expired")
    with caplog.at_level("INFO", logger="antar"):
        job.run(cfg)
    assert site.opened == 0 and "No search in this run, because the LinkedIn sign-in has expired" in caplog.text


def test_a_failed_record_does_not_stop_the_job(home, monkeypatch):
    monkeypatch.setattr(config, "write_private", lambda *_: (_ for _ in ()).throw(PermissionError()))
    with running.recorded("running"):
        pass


def test_the_real_process_list_shows_this_process():
    age, command = real_processes()[os.getpid()]
    assert 0 <= age < 86_400 and re.search("python|pytest", command.lower())


@pytest.mark.parametrize("elapsed,seconds", [("75", 75), ("01:15", 75), ("02:00:05", 7205), ("3-00:00:01", 259201)])
def test_elapsed_time(elapsed, seconds):
    assert running._seconds(elapsed) == seconds
