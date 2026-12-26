"""Which job runs now, and how an update gets past it. The locks decide; `job.json` only names the process."""

import json
import logging
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass

from antar import config, window

RUN_LIMIT = 1_800  # seconds
HARD_LIMIT = RUN_LIMIT + 180  # time for the last step to end by itself
MAX_WAIT = 2_700
CHECK_SECONDS = 15

WINDOWS_PROCESSES = (
    "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python|antar' } | ForEach-Object "
    "{ '{0} {1} {2}' -f $_.ProcessId, [int]((Get-Date) - $_.CreationDate).TotalSeconds, $_.CommandLine }"
)

logger = logging.getLogger(__name__)


@dataclass
class Job:
    pid: int
    phase: str  # "waiting" during the random delay, when no work has started, or "running"
    started_at: float
    limit: int = HARD_LIMIT

    @property
    def age(self) -> float:
        return max(0, time.time() - self.started_at)

    @property
    def minutes(self) -> int:
        return int(self.age // 60)

    @property
    def minutes_left(self) -> int:
        return max(1, int((self.limit - self.age + 59) // 60))

    def __str__(self) -> str:
        if self.phase == "waiting":
            return "waiting to start its next run"
        return f"running a job (started {self.minutes} min ago)"


@contextmanager
def recorded(phase: str) -> Iterator[None]:
    """Name this process as the current job. Failing to do so must not stop the job."""
    file = config.HOME / "job.json"
    try:
        config.write_private(file.name, json.dumps(asdict(Job(os.getpid(), phase, time.time()))))
    except OSError:
        logger.exception("The current job could not be recorded")
    try:
        yield
    finally:
        try:
            if (job := _recorded()) and job.pid == os.getpid():
                file.unlink(missing_ok=True)
        except OSError:
            logger.exception("The record of the current job could not be removed")


def _recorded() -> Job | None:
    try:
        return Job(**json.loads((config.HOME / "job.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):  # no file, or a damaged one
        return None


def current() -> Job | None:
    """The job that holds a lock now, if it is known."""
    is_working = config.is_locked("lock")
    if not is_working and not config.is_locked("tick"):
        return None
    found = processes()
    job = _recorded()
    if job and "antar" in found.get(job.pid, (0, ""))[1].lower():  # the number of a dead process can be used again
        return job
    # Versions before 0.7.2 record nothing, and their age includes the random delay.
    ticks = [(age, pid) for pid, (age, command) in found.items() if command.endswith("-m antar tick")]
    if not ticks or not config.is_locked("tick"):
        return None
    age, pid = max(ticks)
    limit = HARD_LIMIT + config.load().jitter_minutes * 60
    return Job(pid, "running" if is_working else "waiting", time.time() - age, limit)


def processes() -> dict[int, tuple[int, str]]:
    """The age in seconds and the command line of this user's processes."""
    if sys.platform == "win32":
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_PROCESSES]
    else:
        command = ["ps", "xwwo", "pid=,etime=,args="]
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        logger.exception("The running programs could not be listed")
        return {}
    lines = re.findall(r"^\s*(\d+)\s+([\d:-]+)\s+(.*\S)", result.stdout, re.MULTILINE)
    return {int(pid): (_seconds(age), command) for pid, age, command in lines}


def _seconds(elapsed: str) -> int:
    """From seconds, or from [[days-]hours:]minutes:seconds."""
    days, _, clock = elapsed.rpartition("-")
    total = 0
    for part in clock.split(":"):
        total = total * 60 + int(part)
    return total + int(days or 0) * 86_400


def busy() -> config.Busy:
    job = current()
    if job and job.phase == "running":
        return config.Busy(f"Antar is {job}. Try again when it has finished.", "job_running", str(job.minutes))
    return config.Busy("Antar is busy with another step. Try again in a few minutes.")


def make_way(say: Callable[[str], None] = logger.info) -> None:
    """End a job that only waits or that hangs. Raises Busy while anything really works."""
    job = current()
    if job and job.phase == "running" and job.age > job.limit:
        say(f"Antar's job started {job.minutes} min ago and hangs. Stopping it...")
        _end(job, "lock")
    try:
        with config.lock():  # from here on, a waiting job cannot start to work
            _end_waiting(say)
    except config.Busy:
        raise busy() from None


def _end_waiting(say: Callable[[str], None]) -> None:
    try:
        with config.lock("tick", wait=1):  # a job that has just ended needs a moment
            return
    except config.Busy:
        job = current()
    if not job:
        raise config.Busy("The scheduled job is not known")
    say("Antar is waiting to start its next run. Stopping it for the update...")
    _end(job, "tick")


def _end(job: Job, lock: str) -> None:
    """End the process and wait until its lock is free. The next tick does what is still due."""
    logger.warning("Ending process %d, which was %s", job.pid, job)
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(job.pid), "/T", "/F"], timeout=30, **window.hidden())
    else:
        try:
            os.kill(job.pid, signal.SIGTERM)
        except ProcessLookupError:
            logger.info("Process %d has already ended", job.pid)
    with config.lock(lock, wait=10):
        if (left := _recorded()) and left.pid == job.pid:
            (config.HOME / "job.json").unlink(missing_ok=True)


def stop_for_update() -> None:
    """For the installers: wait until nothing works, and stop Antar."""
    for waited in range(0, MAX_WAIT + 1, CHECK_SECONDS):
        try:
            make_way(print)
            return window.stop()
        except config.Busy:
            if waited == MAX_WAIT:
                raise
        if waited == 0:
            print(_wait_message(), flush=True)
        elif waited % 60 == 0:
            print(f"Still waiting ({waited // 60} min)...", flush=True)
        time.sleep(CHECK_SECONDS)


def _wait_message() -> str:
    job = current()
    if job and job.phase == "running":
        return f"Antar is {job}; waiting for it to finish... (at most {job.minutes_left} min)"
    return "Antar is busy with another step; waiting for it to finish..."
