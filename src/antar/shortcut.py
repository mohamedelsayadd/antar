"""The icon that opens Antar without a terminal, on the desktop and in the menu of each OS."""

import os
import plistlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

from antar import config, schedule

APP_ID = "com.antar.app"
WINDOW_CLASS = "chrome-127.0.0.1__-Default"  # Chrome's name for the window, so that the taskbar shows the icon


def create() -> None:
    logo = files("antar").joinpath("ui_static", "logo.png")
    if not logo.is_file():
        raise config.UserError("This copy of Antar has no icon. Install it with: uv tool install antar-agent")
    command = [*schedule.command()[:-1], "open"]
    try:
        if sys.platform == "win32":
            config.write_private("antar.ico", ico(logo.read_bytes()))
            _powershell(windows_script(command, config.HOME / "antar.ico"))
        elif sys.platform == "darwin":
            _create_app(command, logo.read_bytes())
        else:
            config.write_private("antar.png", logo.read_bytes())
            _create_entries(desktop_entry(command, config.HOME / "antar.png"))
    except (OSError, subprocess.SubprocessError) as e:
        detail = (getattr(e, "stderr", None) or str(e)).strip()[:300]
        raise config.UserError(f"The icon could not be created: {detail}\nYou can open Antar with: antar open") from e


def remove() -> None:
    if sys.platform == "win32":
        _powershell(WINDOWS_PATHS + "\n$paths | Where-Object { Test-Path $_ } | Remove-Item")
    elif sys.platform == "darwin":
        shutil.rmtree(_app(), ignore_errors=True)
    else:
        for path in _entries():
            path.unlink(missing_ok=True)
    for name in ("antar.ico", "antar.png"):
        (config.HOME / name).unlink(missing_ok=True)


# Windows

# Windows knows where the folders really are, for example inside OneDrive.
WINDOWS_PATHS = """$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$paths = 'Desktop', 'Programs' | ForEach-Object { Join-Path $shell.SpecialFolders.Item($_) 'Antar.lnk' }"""


def windows_script(command: list[str], icon: Path) -> str:
    program, *arguments = command
    return "\n".join([
        WINDOWS_PATHS,
        "foreach ($path in $paths) {",
        "  $link = $shell.CreateShortcut($path)",
        f"  $link.TargetPath = {schedule.powershell_quoted(program)}",
        f"  $link.Arguments = {schedule.powershell_quoted(' '.join(arguments))}",
        f"  $link.IconLocation = {schedule.powershell_quoted(f'{icon},0')}",
        "  $link.Save()",
        "}",
    ])  # fmt: skip


def _powershell(script: str) -> None:
    command = schedule.powershell_command(script)
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=60)


def ico(png: bytes) -> bytes:
    """One PNG of 256 x 256 pixels, which the format writes as 0 x 0."""
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), len(header) + 16)
    return header + entry + png


# macOS


def _app() -> Path:
    return Path.home() / "Applications" / "Antar.app"


def _create_app(command: list[str], png: bytes) -> None:
    shutil.rmtree(_app(), ignore_errors=True)
    contents = _app() / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "Antar", "CFBundleIdentifier": APP_ID, "CFBundlePackageType": "APPL", "CFBundleVersion": "1",
        "CFBundleExecutable": "Antar", "CFBundleIconFile": "Antar",
        "LSUIElement": True,  # the browser has the window, so this program needs no place in the Dock
        "LSArchitecturePriority": ["arm64", "x86_64"],  # a script has no architecture; without this macOS wants Rosetta
    }))  # fmt: skip
    (contents / "Resources" / "Antar.icns").write_bytes(icns(png))
    program = contents / "MacOS" / "Antar"
    program.write_text(f"#!/bin/sh\nexec {shlex.join(command)}\n", encoding="utf-8")
    program.chmod(0o755)


def icns(png: bytes) -> bytes:
    """One PNG of 256 x 256 pixels, called ic08."""
    image = b"ic08" + struct.pack(">I", len(png) + 8) + png
    return b"icns" + struct.pack(">I", len(image) + 8) + image


# Linux


def _entries() -> list[Path]:
    """In the menu, and on the desktop if there is one."""
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    found = [data / "applications" / "antar.desktop"]
    try:
        answer = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        answer = ""
    desktop = Path(answer or Path.home() / "Desktop")
    if desktop.is_dir() and desktop != Path.home():  # the home folder means that there is no desktop folder
        found.append(desktop / "antar.desktop")
    return found


def desktop_entry(command: list[str], icon: Path) -> str:
    def quoted(part: str) -> str:
        escaped = re.sub(r'(["`$\\])', r"\\\1", part)
        return '"' + escaped.replace("\\", "\\\\").replace("%", "%%") + '"'

    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Antar",
        "Name[ar]=عنتر",
        "Comment=Finds LinkedIn hiring posts and applies by email",
        f"Exec={' '.join(map(quoted, command))}",
        "Icon=" + str(icon).replace("\\", "\\\\"),
        "Terminal=false",
        "Categories=Office;",
        f"StartupWMClass={WINDOW_CLASS}",
        "",
    ])  # fmt: skip


def _create_entries(text: str) -> None:
    menu, *desktop = _entries()
    menu.parent.mkdir(parents=True, exist_ok=True)
    menu.write_text(text, encoding="utf-8")
    for path in desktop:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        if shutil.which("gio"):  # GNOME asks before it starts an icon on the desktop that is not trusted
            subprocess.run(["gio", "set", str(path), "metadata::trusted", "true"], capture_output=True, timeout=10)
