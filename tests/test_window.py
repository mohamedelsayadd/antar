import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import types
import urllib.request

import pytest

from antar import __main__ as cli
from antar import config, ui, window


@pytest.fixture
def started(monkeypatch):
    """Programs that would start."""
    commands = []
    monkeypatch.setattr(window, "spawn", commands.append)
    monkeypatch.setattr(window.webbrowser, "open", lambda url: commands.append(["default browser", url]))
    return commands


@pytest.fixture
def linked(monkeypatch):
    monkeypatch.setattr(window, "_post", lambda path: {"address": "http://127.0.0.1:1", "code": "c0de"})


def test_the_icon_starts_one_server_and_opens_a_window(started, linked, monkeypatch):
    monkeypatch.setattr(window, "find_browser", lambda: "/usr/bin/chrome")
    assert window.show() == "http://127.0.0.1:1"
    assert started[0][1:] == ["-m", "antar", "ui", "--background"]
    assert started[1:] == [["/usr/bin/chrome", "--app=http://127.0.0.1:1/?code=c0de"]]
    started.clear()
    with config.lock("server"):
        window.show()
    assert len(started) == 1 and started[0][0] == "/usr/bin/chrome"


def test_a_click_while_the_server_stops_starts_a_new_one(started, monkeypatch):
    answers = [ConnectionRefusedError(), {"address": "a", "code": "c"}]
    running = [True, False]

    def post(path):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(window, "_post", post)
    monkeypatch.setattr(window, "is_running", lambda: running.pop(0))
    window.show(in_browser=False)
    assert len(started) == 1


def test_without_chrome_it_opens_a_tab(started, linked, monkeypatch):
    monkeypatch.setattr(window, "find_browser", lambda: None)
    window.show()
    assert started[-1] == ["default browser", "http://127.0.0.1:1/?code=c0de"]

    def spawn(command):
        if "--app" in command[-1]:
            raise OSError("not a program")

    monkeypatch.setattr(window, "find_browser", lambda: "broken")
    monkeypatch.setattr(window, "spawn", spawn)
    started.clear()
    window.show()
    assert started == [["default browser", "http://127.0.0.1:1/?code=c0de"]]


def test_a_server_that_does_not_start_is_reported_on_the_desktop(started, monkeypatch, capsys):
    config.write_private("server.json", json.dumps({"port": 1, "token": "from a crashed server"}))
    monkeypatch.setattr(window, "START_SECONDS", 0.3)
    told = []
    monkeypatch.setattr(window, "tell", told.append)
    assert cli.main(["open"]) == 1
    assert "did not start" in told[0] and "did not start" in capsys.readouterr().err


def test_find_browser_on_linux(monkeypatch):
    monkeypatch.setattr(window.sys, "platform", "linux")
    monkeypatch.setattr(window.shutil, "which", lambda name: {"chromium": "/snap/bin/chromium"}.get(name))
    assert window.find_browser() == "/snap/bin/chromium"
    monkeypatch.setattr(window.shutil, "which", lambda name: None)
    assert window.find_browser() is None


def test_find_browser_on_macos(monkeypatch, tmp_path):
    monkeypatch.setattr(window.sys, "platform", "darwin")
    monkeypatch.setattr(window.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(window, "MACOS_BROWSERS", ("Test Browser",))
    assert window.find_browser() is None
    program = tmp_path / "Applications/Test Browser.app/Contents/MacOS/Test Browser"
    program.parent.mkdir(parents=True)
    program.touch()
    assert window.find_browser() == str(program)


def test_find_browser_on_windows(monkeypatch, tmp_path):
    edge = tmp_path / "msedge.exe"
    edge.touch()

    def query(root, key):
        if root == "machine" and key.endswith("msedge.exe"):
            return f'"{edge}"'
        raise OSError

    registry = types.SimpleNamespace(HKEY_CURRENT_USER="user", HKEY_LOCAL_MACHINE="machine", QueryValue=query)
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(window.sys, "platform", "win32")
    assert window.find_browser() == str(edge)


def test_looking_for_a_server_does_not_look_like_one(home):
    """Two clicks at the same moment must not take each other for a server."""
    config.ensure_home()
    other = sqlite3.connect(config.HOME / "server.db", isolation_level=None)
    other.execute("BEGIN")
    other.execute("SELECT 1 FROM sqlite_master").fetchall()
    assert not window.is_running()
    other.close()


def test_stop_refuses_while_something_runs(started, monkeypatch):
    for name in ("lock", "tick"):
        with config.lock(name):
            assert cli.main(["stop"]) == 1
    assert cli.main(["stop"]) == 0


# One real server


@pytest.fixture
def real(tmp_path, monkeypatch):
    """Runs `antar` as its own process, with its own home folder."""
    if not (ui.files("antar") / "ui_static" / "index.html").is_file():
        pytest.skip("needs the built page")
    monkeypatch.setattr(config, "HOME", tmp_path / ".antar")
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}

    def start(*arguments):
        command = [sys.executable, "-m", "antar", *arguments]
        return subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    yield start
    start("stop").communicate(timeout=60)


def test_two_clicks_start_one_server(real):
    clicks = [real("open", "--no-browser") for _ in range(2)]
    outputs = [click.communicate(timeout=90)[0] for click in clicks]
    assert [click.returncode for click in clicks] == [0, 0], outputs
    assert outputs[0] == outputs[1]
    address = re.search(r"http://127\.0\.0\.1:\d+", outputs[0])[0]
    assert urllib.request.urlopen(address).status == 200
    server = config.HOME / "server.json"
    assert json.loads(server.read_text())["token"] not in outputs[0] + (config.HOME / "antar.log").read_text()
    if os.name != "nt":
        assert server.stat().st_mode & 0o777 == 0o600

    deadline = time.monotonic() + 30
    while (config.HOME / "antar.log").read_text().count("antar ui stopped") < 1 and time.monotonic() < deadline:
        time.sleep(0.1)  # the second server gives up
    stop = real("stop")
    assert stop.communicate(timeout=60) and stop.returncode == 0
    assert not window.is_running()
