"""Start `antar tick` every 15 minutes with the scheduler of each OS, and decide what is due."""

import base64
import logging
import plistlib
import random
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from antar import config, db, mail, running
from antar.config import Config, UserError

NAME = "antar"
LABEL = "com.antar.tick"
MINUTES = 15

logger = logging.getLogger(__name__)


def command() -> list[str]:
    python = Path(sys.executable)
    if sys.platform == "win32":
        python = python.with_name("pythonw.exe")  # no console window
    return [str(python), "-m", "antar", "tick"]


def systemd_units(command: list[str]) -> dict[str, str]:
    escaped = [part.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") for part in command]
    line = " ".join(f'"{part}"' for part in escaped)
    return {
        f"{NAME}.service": f"[Unit]\nDescription=Antar job search\n\n[Service]\nType=oneshot\nExecStart={line}\n",
        f"{NAME}.timer": (
            f"[Unit]\nDescription=Antar job search\n\n[Timer]\nOnCalendar=*:0/{MINUTES}\nPersistent=true\n\n"
            "[Install]\nWantedBy=timers.target\n"
        ),
    }


def launchd_plist(command: list[str]) -> bytes:
    return plistlib.dumps({"Label": LABEL, "ProgramArguments": command, "StartInterval": MINUTES * 60})


def powershell_quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def powershell_command(script: str) -> list[str]:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    return ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]


def powershell_script(command: list[str]) -> str:
    quoted = powershell_quoted
    program, *arguments = command
    return "\n".join([
        "$ErrorActionPreference = 'Stop'",
        f"$action = New-ScheduledTaskAction -Execute {quoted(program)} -Argument {quoted(' '.join(arguments))}",
        "$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date)"
        f" -RepetitionInterval (New-TimeSpan -Minutes {MINUTES})",
        "$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries"
        " -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)",
        f"Register-ScheduledTask -TaskName {quoted(NAME)} -Action $action -Trigger $trigger -Settings $settings"
        " -Force | Out-Null",
    ])  # fmt: skip


def turn_on() -> None:
    if sys.platform == "win32":
        _powershell(powershell_script(command()))
    elif sys.platform == "darwin":
        path = _launchd_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(launchd_plist(command()))
        subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
        _call("launchctl", "load", "-w", str(path))
    else:
        folder = _systemd_folder()
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in systemd_units(command()).items():
            (folder / name).write_text(text, encoding="utf-8")
        _call("systemctl", "--user", "daemon-reload")
        _call("systemctl", "--user", "enable", "--now", f"{NAME}.timer")


def turn_off() -> None:
    if not is_on():
        return
    if sys.platform == "win32":
        _powershell(f"Unregister-ScheduledTask -TaskName '{NAME}' -Confirm:$false")
    elif sys.platform == "darwin":
        _call("launchctl", "unload", "-w", str(_launchd_path()))
        _launchd_path().unlink()
    else:
        _call("systemctl", "--user", "disable", "--now", f"{NAME}.timer")
        for name in systemd_units(command()):
            (_systemd_folder() / name).unlink(missing_ok=True)


def is_on() -> bool:
    if sys.platform == "win32":
        query = ["schtasks", "/Query", "/TN", NAME]
        return subprocess.run(query, capture_output=True).returncode == 0
    if sys.platform == "darwin":
        return _launchd_path().exists()
    return (_systemd_folder() / f"{NAME}.timer").exists()


def _launchd_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _systemd_folder() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _powershell(script: str) -> None:
    _call(*powershell_command(script))


def _call(*arguments: str) -> None:
    try:
        subprocess.run(arguments, check=True, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        detail = (getattr(e, "stderr", None) or str(e)).strip()[:300]
        manual = subprocess.list2cmdline(command())
        raise UserError(
            f"The schedule could not be changed: {detail}\n"
            f"You can start this command every {MINUTES} minutes yourself:\n  {manual}",
            "schedule_failed",
            manual,
        ) from e


def run_due(cfg: Config, last_run: str, now: datetime) -> bool:
    """Once per clock hour within active hours; missed hours are not repeated."""
    first, last = cfg.active_hours
    hour_start = now.replace(minute=0, second=0, microsecond=0)
    return first <= now.hour <= last and last_run < db.iso(hour_start)


def next_run(cfg: Config, last_run: str, now: datetime) -> datetime | None:
    """When a run is due next. It starts up to a quarter of an hour and the random delay later."""
    hour_start = now.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
    later = ((hour_start + timedelta(hours=hours)).astimezone() for hours in range(1, 26))  # 25 if the clock changes
    return next((moment for moment in (now, *later) if run_due(cfg, last_run, moment)), None)


def report_due(cfg: Config, last_report: str, now: datetime) -> bool:
    """True once the latest report time has passed, also if the computer was off then."""
    hour, minute = map(int, cfg.report_time.split(":"))
    local = now.replace(tzinfo=None)  # wall-clock time, so a clock change cannot cause a second report
    latest = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if latest > local:
        latest -= timedelta(days=1)
    return last_report < db.iso(latest.astimezone())


def tick(cfg: Config) -> None:
    """Called by the OS every 15 minutes: do what is due."""
    if found := config.problems(cfg):
        logger.warning("Not ready: %s", "; ".join(found))
        return
    try:
        if _run_is_due(cfg):
            delay = random.uniform(0, cfg.jitter_minutes * 60)
            logger.info("A run is due; waiting %.0f s", delay)
            with running.recorded("waiting"):  # an update may end this process now
                time.sleep(delay)
            with config.lock():
                cfg = config.load()  # settings may have changed during the wait
                if _run_is_due(cfg):  # a manual run may have come first
                    _scheduled_run(cfg)
        with config.lock(), running.recorded("running"), db.connect() as conn:
            now = datetime.now().astimezone()
            if not db.get_state(conn, "last_report"):
                db.set_state(conn, "last_report", db.iso(now))  # the first report comes at the next report time
            elif report_due(cfg, db.get_state(conn, "last_report"), now):
                mail.send_report(conn, cfg, now)
    except config.Busy:
        logger.info("Another Antar process is running")
    except (mail.NotSent, mail.DeliveryUnknown) as e:
        logger.warning("Report not sent, trying again later: %s", e)


def _run_is_due(cfg: Config) -> bool:
    with db.connect() as conn:
        return run_due(cfg, db.get_state(conn, "last_run"), datetime.now().astimezone())


def _scheduled_run(cfg: Config) -> None:
    from antar import job  # slow to import, so only when a run is due

    try:
        job.run(cfg)
    except UserError as e:
        logger.warning("Run stopped: %s", e)
    except Exception:
        logger.exception("The run failed")
