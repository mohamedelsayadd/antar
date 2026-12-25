import base64
import configparser
import plistlib
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from antar import __main__ as cli
from antar import config, shortcut

PNG = b"\x89PNG\r\n\x1a\n rest"
COMMAND = ["/home/سارة ali/50%/$HOME`/\"q\"/back\\slash/python", "-m", "antar", "open"]


@pytest.fixture
def calls(tmp_path, monkeypatch):
    """No real desktop is ever touched; `desktop` is what xdg-user-dir answers."""
    calls = []
    static = tmp_path / "package" / "ui_static"
    static.mkdir(parents=True)
    (static / "logo.png").write_bytes(PNG)

    def run(arguments, **options):
        calls.append(list(arguments))
        answer = f"{tmp_path / 'Schreibtisch'}\n" if arguments[0] == "xdg-user-dir" else ""
        return subprocess.CompletedProcess(arguments, 0, answer, "")

    monkeypatch.setattr(shortcut, "files", lambda name: tmp_path / "package")
    monkeypatch.setattr(shortcut.subprocess, "run", run)
    monkeypatch.setattr(shortcut.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(shortcut.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    return calls


def test_linux(calls, tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut.sys, "platform", "linux")
    menu, desktop = tmp_path / ".local/share/applications/antar.desktop", tmp_path / "Schreibtisch/antar.desktop"
    assert cli.main(["shortcut"]) == 0
    assert menu.exists() and not desktop.parent.exists()
    desktop.parent.mkdir()
    shortcut.create()
    assert desktop.read_text(encoding="utf-8") == menu.read_text(encoding="utf-8")
    assert calls[-1] == ["gio", "set", str(desktop), "metadata::trusted", "true"]
    entry = configparser.ConfigParser(interpolation=None)
    entry.optionxform = str
    entry.read(menu, encoding="utf-8")
    values = entry["Desktop Entry"]
    assert values["Exec"].endswith('"-m" "antar" "open"') and values["Terminal"] == "false"
    assert Path(values["Icon"].replace("\\\\", "\\")).read_bytes() == PNG
    shortcut.remove()
    shortcut.remove()
    assert not menu.exists() and not desktop.exists() and not (config.HOME / "antar.png").exists()


def test_linux_uses_the_data_folder_of_the_user(calls, tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    shortcut.create()
    assert (tmp_path / "data/applications/antar.desktop").exists()


def test_the_command_of_a_desktop_entry_is_escaped():
    line = next(x for x in shortcut.desktop_entry(COMMAND, Path("/i")).splitlines() if x.startswith("Exec="))
    escaped = r'"/home/سارة ali/50%%/\\$HOME\\`/\\"q\\"/back\\\\slash/python"'
    assert line == f'Exec={escaped} "-m" "antar" "open"'


@pytest.mark.skipif(not shutil.which("desktop-file-validate"), reason="needs desktop-file-utils")
def test_the_desktop_entry_is_valid(tmp_path):
    (tmp_path / "antar.desktop").write_text(shortcut.desktop_entry(COMMAND, Path("/i")), encoding="utf-8")
    subprocess.run(["desktop-file-validate", str(tmp_path / "antar.desktop")], check=True)


def test_macos(calls, tmp_path, monkeypatch):
    monkeypatch.setattr(shortcut.sys, "platform", "darwin")
    monkeypatch.setattr(shortcut.schedule, "command", lambda: ["/Users/Sara O'Neil/python", "-m", "antar", "tick"])
    shortcut.create()
    shortcut.create()
    contents = tmp_path / "Applications/Antar.app/Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    program = contents / "MacOS" / info["CFBundleExecutable"]
    assert program.read_text() == "#!/bin/sh\nexec '/Users/Sara O'\"'\"'Neil/python' -m antar open\n"
    assert info["CFBundlePackageType"] == "APPL" and info["LSUIElement"] is True
    icon = (contents / "Resources/Antar.icns").read_bytes()
    assert icon[:4] == b"icns" and struct.unpack(">I", icon[4:8])[0] == len(icon)
    assert icon[8:12] == b"ic08" and struct.unpack(">I", icon[12:16])[0] == len(icon) - 8 and icon[16:] == PNG
    shortcut.remove()
    assert not contents.parent.exists()


def test_windows(calls, monkeypatch):
    monkeypatch.setattr(shortcut.sys, "platform", "win32")
    monkeypatch.setattr(shortcut.schedule, "command", lambda: ["C:\\Sara O'Neil\\pythonw.exe", "-m", "antar", "tick"])
    shortcut.create()
    script = base64.b64decode(calls[-1][-1]).decode("utf-16-le")
    assert "TargetPath = 'C:\\Sara O''Neil\\pythonw.exe'" in script and "Arguments = '-m antar open'" in script
    assert "'Desktop', 'Programs'" in script and f"{config.HOME / 'antar.ico'},0" in script
    icon = (config.HOME / "antar.ico").read_bytes()
    size, offset = struct.unpack("<II", icon[14:22])
    assert icon[:6] == b"\0\0\1\0\1\0" and icon[offset:] == PNG and size == len(PNG)
    shortcut.remove()
    assert "Remove-Item" in base64.b64decode(calls[-1][-1]).decode("utf-16-le")
    assert not (config.HOME / "antar.ico").exists()


def test_a_failure_says_how_to_open_antar(calls, monkeypatch, capsys):
    monkeypatch.setattr(shortcut.sys, "platform", "win32")

    def fail(*args, **options):
        raise subprocess.CalledProcessError(1, "powershell", stderr="Access denied")

    monkeypatch.setattr(shortcut.subprocess, "run", fail)
    assert cli.main(["shortcut"]) == 1
    error = capsys.readouterr().err
    assert "Access denied" in error and "antar open" in error
