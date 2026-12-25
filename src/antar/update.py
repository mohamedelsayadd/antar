"""Look for a new version every few hours and install it, and remove Antar."""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

import httpx

from antar import config, db, schedule, shortcut, window

PACKAGE = "antar-agent"
PYPI = f"https://pypi.org/pypi/{PACKAGE}/json"
CHECK_HOURS = 6
CHECK_HOURS_ICON = 1  # when the user has just opened Antar

logger = logging.getLogger(__name__)
_helpers: list[subprocess.Popen] = []  # each one waits until its input closes, which must be when Antar ends


def check(hours: int = CHECK_HOURS) -> dict:
    """Ask PyPI, unless it was asked in the last `hours`, also if it did not answer then."""
    now = datetime.now(UTC)
    current = version(PACKAGE)
    with db.connect() as conn:
        if db.get_state(conn, "update_checked") < db.iso(now - timedelta(hours=hours)):
            db.set_state(conn, "update_checked", db.iso(now))
            if latest := _latest():
                db.set_state(conn, "latest_version", latest)
        latest, wanted = db.get_state(conn, "latest_version"), db.get_state(conn, "wanted_version")
    return {
        "current": current,
        "latest": latest,
        "available": _number(latest) > _number(current),
        "failed": _number(wanted) > _number(current),  # an update was started, but this is still the old version
    }


def _latest() -> str:
    try:
        response = httpx.get(PYPI, timeout=5)
        response.raise_for_status()
        found = response.json()["info"]["version"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        logger.warning("PyPI did not say which version is the latest: %s", type(e).__name__)
        return ""
    return found if _number(found) else ""


def _number(text: object) -> tuple[int, ...]:
    """Versions such as 0.10.1; anything else counts as the oldest."""
    is_plain = isinstance(text, str) and re.fullmatch(r"\d+(\.\d+)*", text)
    return tuple(map(int, text.split("."))) if is_plain else ()


def start() -> None:
    """Hand over to the helper, which begins as soon as this process ends."""
    uv = find_uv()
    if not uv or not _receipt().exists():
        raise config.UserError("This copy of Antar cannot update itself.", "update_not_possible")
    if config.is_locked("tick") or config.is_locked("lock"):
        raise config.Busy("A search is running")
    latest = check()["latest"]
    with db.connect() as conn:
        db.set_state(conn, "wanted_version", latest)
    antar = [str(window.python()), "-m", "antar"]
    logger.info("Updating to %s", latest)
    start_helper(
        locks=["server", "tick", "lock"],  # a click on the icon or a scheduled job must wait
        commands=[[uv, "tool", "upgrade", PACKAGE], [*antar, "install-browser"]],
        restart=[*antar, "ui", "--background", "--resume"],
        log=True,
    )


def start_helper(
    commands: list[list[str]],
    locks: list[str] = (),
    restart: list[str] = (),
    log: bool = False,
    delete: bool = False,
    messages: tuple[str, str] = ("", ""),
) -> subprocess.Popen:
    job = {
        "home": str(config.HOME), "commands": commands, "locks": locks, "restart": restart, "log": log,
        "delete": delete, "messages": messages,
    }  # fmt: skip
    program = Path(tempfile.mkdtemp(prefix="antar-")) / "helper.py"
    shutil.copyfile(Path(__file__).with_name("helper.py"), program)
    options = {} if messages[0] else window.hidden()
    process = subprocess.Popen(
        [str(_base_python()), "-I", str(program), json.dumps(job)],
        stdin=subprocess.PIPE, cwd=Path.home(), env=_uv_environment(), **options,
    )  # fmt: skip
    _helpers.append(process)
    return process


def find_uv() -> str | None:
    """A program that an icon started may not have the user's own folders in its PATH."""
    home = Path.home()
    folders = [os.environ.get("PATH", ""), home / ".local/bin", home / ".cargo/bin", "/opt/homebrew/bin"]
    return shutil.which("uv", path=os.pathsep.join(map(str, [*folders, "/usr/local/bin"])))


def _base_python() -> Path:
    return Path(sys.base_prefix) / ("python.exe" if sys.platform == "win32" else "bin/python3")


def _receipt() -> Path:
    return Path(sys.prefix) / "uv-receipt.toml"


def _uv_environment() -> dict[str, str]:
    """uv must work on this installation, also if the terminal that installed it had other settings."""
    environment = {**os.environ, "UV_TOOL_DIR": str(Path(sys.prefix).parent)}
    if _receipt().exists():
        tool = tomllib.loads(_receipt().read_text(encoding="utf-8"))["tool"]
        for program in tool.get("entrypoints", []):
            environment["UV_TOOL_BIN_DIR"] = str(Path(program["install-path"]).parent)
    return environment


def uninstall(delete_data: bool) -> int:
    """Remove the schedule, the icons, the browser and the program. A search that is running stops this at the start."""
    window.stop()
    with config.lock("tick"), config.lock():
        schedule.turn_off()
        shortcut.remove()
        subprocess.run([sys.executable, "-m", "patchright", "uninstall"], capture_output=True)
    uv = find_uv() if _receipt().exists() else None
    kept = "" if delete_data else f" Your data is still in {config.HOME}."
    manual = f"uv tool uninstall {PACKAGE}"
    failed = f"The schedule and the icon are removed, but not the program. Run: {manual}"
    logging.shutdown()
    process = start_helper(
        commands=[[uv, "tool", "uninstall", PACKAGE]] if uv else [],
        delete=delete_data,
        messages=(f"Antar is removed.{kept} uv was kept, because other programs may use it." if uv else failed, failed),
    )
    if sys.platform == "win32":  # the program cannot be removed before this process ends
        return 0
    process.stdin.close()
    return process.wait()
