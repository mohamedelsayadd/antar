"""install.sh with fake programs; CI also runs the real one."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "install.sh"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs sh")


@pytest.fixture
def install(tmp_path):
    """Install over an older version while closing it answers `code`. Returns the result and all calls."""

    def run(code: int) -> tuple[subprocess.CompletedProcess, list[str]]:
        calls = tmp_path / "calls"
        programs = {
            "uv": f'case "$2" in dir) echo "{tmp_path}" ;; run) exit {code} ;; esac',
            "antar": "",
        }
        for name, body in programs.items():
            (tmp_path / name).write_text(f'#!/bin/sh\necho "{name} $*" >>"{calls}"\n{body}\n')
            (tmp_path / name).chmod(0o755)
        env = {"HOME": str(tmp_path), "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        with SCRIPT.open() as script:  # as `curl | sh` does
            result = subprocess.run(["sh"], stdin=script, env=env, capture_output=True, text=True, timeout=60)
        return result, calls.read_text().splitlines()

    return run


def test_the_new_version_closes_the_old_one_before_the_installation(install):
    result, calls = install(code=0)
    assert result.returncode == 0 and "Done." in result.stdout
    stop = calls.index(
        "uv tool run --isolated --refresh-package antar-agent --from antar-agent antar stop --for-update"
    )
    assert stop < calls.index("uv tool install --upgrade --refresh-package antar-agent antar-agent")


@pytest.mark.parametrize("code,says", [(1, "This step failed: close the installed version"), (130, "")])
def test_nothing_is_installed_if_the_old_version_still_works(install, code, says):
    result, calls = install(code)
    assert result.returncode == code and says in result.stderr and bool(result.stderr) is bool(says)
    assert not any("tool install" in call for call in calls)


@pytest.mark.parametrize("name", ["install.sh", "install.ps1"])
def test_the_installers_stay_short_and_do_not_guess(name):
    text = (SCRIPT.parent / name).read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 80 and "searching" not in text and "stop --for-update" in text
