import base64
import plistlib
import shutil
import subprocess
import sys

import pytest

from antar import config, schedule

COMMAND = ["/home/sara ali/50%/python", "-m", "antar", "tick"]


@pytest.fixture
def calls(tmp_path, monkeypatch):
    """No real scheduler is ever touched."""
    calls = []

    def run(arguments, **options):
        calls.append(list(arguments))
        return subprocess.CompletedProcess(arguments, 0, "", "")

    monkeypatch.setattr(schedule.subprocess, "run", run)
    monkeypatch.setattr(schedule.Path, "home", lambda: tmp_path)
    return calls


def test_systemd_units():
    units = schedule.systemd_units(COMMAND)
    assert 'ExecStart="/home/sara ali/50%%/python" "-m" "antar" "tick"\n' in units["antar.service"]
    assert "Type=oneshot" in units["antar.service"]
    assert "OnCalendar=*:0/15\n" in units["antar.timer"] and "WantedBy=timers.target" in units["antar.timer"]


@pytest.mark.skipif(not shutil.which("systemd-analyze"), reason="needs systemd")
def test_systemd_accepts_the_units(tmp_path):
    for name, text in schedule.systemd_units([sys.executable, "-m", "antar", "tick"]).items():
        (tmp_path / name).write_text(text)
    result = subprocess.run(
        ["systemd-analyze", "verify", "--user", *map(str, tmp_path.glob("antar.*"))], capture_output=True, text=True
    )
    assert "antar." not in result.stderr


def test_launchd_plist():
    plist = plistlib.loads(schedule.launchd_plist(COMMAND))
    assert plist["ProgramArguments"] == COMMAND and plist["StartInterval"] == 900


def test_powershell_script():
    script = schedule.powershell_script(["C:\\Users\\Sara O'Neil\\pythonw.exe", "-m", "antar", "tick"])
    assert "-Execute 'C:\\Users\\Sara O''Neil\\pythonw.exe' -Argument '-m antar tick'" in script
    for option in ("-AllowStartIfOnBatteries", "-DontStopIfGoingOnBatteries", "-StartWhenAvailable", "-Minutes 15"):
        assert option in script


def test_linux_on_and_off(calls, tmp_path, monkeypatch):
    monkeypatch.setattr(schedule.sys, "platform", "linux")
    folder = tmp_path / ".config/systemd/user"
    assert not schedule.is_on()
    schedule.turn_on()
    assert schedule.is_on() and (folder / "antar.service").exists()
    assert calls[-1] == ["systemctl", "--user", "enable", "--now", "antar.timer"]
    schedule.turn_off()
    assert not schedule.is_on() and list(folder.iterdir()) == []
    schedule.turn_off()


def test_macos_on_and_off(calls, monkeypatch):
    monkeypatch.setattr(schedule.sys, "platform", "darwin")
    schedule.turn_on()
    assert schedule.is_on() and calls[-1][:3] == ["launchctl", "load", "-w"]
    schedule.turn_off()
    assert not schedule.is_on()


def test_windows_on(calls, monkeypatch):
    monkeypatch.setattr(schedule.sys, "platform", "win32")
    schedule.turn_on()
    script = base64.b64decode(calls[-1][-1]).decode("utf-16-le")
    assert "Register-ScheduledTask" in script and "pythonw.exe" in script


def test_failure_shows_the_manual_command(calls, monkeypatch):
    monkeypatch.setattr(schedule.sys, "platform", "linux")

    def fail(*args, **options):
        raise subprocess.CalledProcessError(1, "systemctl", stderr="Failed to connect to bus")

    monkeypatch.setattr(schedule.subprocess, "run", fail)
    with pytest.raises(config.UserError, match="(?s)Failed to connect to bus.*-m antar tick"):
        schedule.turn_on()
