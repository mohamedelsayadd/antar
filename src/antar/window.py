"""What the icon does: start the UI server if none runs, and open it in a window of its own."""

import http.client
import json
import logging
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from antar import config

START_SECONDS = 60
LINUX_BROWSERS = (
    "google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "chromium", "chromium-browser",
)  # fmt: skip
MACOS_BROWSERS = ("Google Chrome", "Microsoft Edge", "Chromium")
WINDOWS_BROWSERS = ("chrome.exe", "msedge.exe")

logger = logging.getLogger(__name__)
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a system proxy must not see the token


def is_running() -> bool:
    """The server holds its lock while it lives, so this is right even after a crash."""
    return config.is_locked("server")


def show(in_browser: bool = True) -> str:
    """Open Antar and return its address, which is of no use without the session."""
    address, code = _link()
    if in_browser:
        _open(f"{address}/?code={code}")
    return address


def stop() -> None:
    """Stop the server, unless something is being done right now."""
    if config.is_locked("tick") or config.is_locked("lock"):
        raise config.Busy("Antar is busy with a job or another step. Try again in a few minutes.")
    if not is_running():
        return
    try:
        _post("/api/stop")
    except urllib.error.HTTPError as e:
        if e.code == 409:
            raise config.Busy("Antar is busy with another step. Try again in a few minutes.") from None
        raise
    with config.lock("server", wait=30):
        logger.info("The UI server has stopped")


def python() -> Path:
    """On Windows pythonw has no console, so every program that the server starts would show one."""
    executable = Path(sys.executable)
    return executable.with_name("python.exe") if sys.platform == "win32" else executable


def spawn(command: list[str]) -> None:
    """Start a program that outlives this one and shows no terminal."""
    subprocess.Popen(command, cwd=Path.home(), stdin=subprocess.DEVNULL, **hidden())


def hidden() -> dict:
    options = dict.fromkeys(("stdout", "stderr"), subprocess.DEVNULL)
    if sys.platform == "win32":
        return {**options, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    return {**options, "start_new_session": True}


def tell(message: str) -> None:
    """Show an error to someone who clicked the icon and has no terminal."""
    if sys.platform == "win32":
        if sys.stderr is None:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "Antar", 0x10)
        return
    if sys.stderr.isatty():
        return
    if sys.platform == "darwin":
        script = "on run argv\ndisplay alert \"Antar\" message (item 1 of argv)\nend run"
        command = ["osascript", "-e", script, message]
    else:
        command = ["notify-send", "--app-name=Antar", "Antar", message]
    try:
        spawn(command)
    except OSError:
        logger.warning("The error could not be shown on the desktop")


def _post(path: str) -> dict:
    server = json.loads((config.HOME / "server.json").read_text(encoding="utf-8"))
    address = f"http://127.0.0.1:{server['port']}"
    headers = {"Origin": address, "Cookie": f"antar_{server['port']}={server['token']}"}
    with _local.open(urllib.request.Request(address + path, b"", headers, method="POST"), timeout=5) as response:
        return {"address": address, **json.load(response)}


def _link() -> tuple[str, str]:
    """A link that works once. A server that just started needs a few seconds."""
    started = False
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if not started and not is_running():  # also if a server was found just before it stopped
            spawn([str(python()), "-m", "antar", "ui", "--background"])
            started = True
        try:
            answer = _post("/api/link")
            return answer["address"], answer["code"]
        except (OSError, ValueError, KeyError, http.client.HTTPException):  # no file yet, or one from a dead server
            time.sleep(0.2)
    raise config.UserError(f"Antar did not start. Details are in {config.HOME / 'antar.log'}")


def _open(url: str) -> None:
    if browser := find_browser():
        try:
            return spawn([browser, f"--app={url}"])
        except OSError:
            logger.exception("%s could not be started", browser)
    webbrowser.open(url)


def find_browser() -> str | None:
    """A browser that can show a page in a window without tabs and address bar."""
    if sys.platform == "win32":
        return next(filter(None, map(_registered, WINDOWS_BROWSERS)), None)
    if sys.platform == "darwin":
        folders = (Path("/Applications"), Path.home() / "Applications")
        paths = (folder / f"{name}.app/Contents/MacOS/{name}" for name in MACOS_BROWSERS for folder in folders)
        return next((str(path) for path in paths if path.exists()), None)
    return next(filter(None, map(shutil.which, LINUX_BROWSERS)), None)


def _registered(name: str) -> str | None:
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{name}").strip('"')
        except OSError:
            continue
        if Path(path).exists():
            return path
    return None
