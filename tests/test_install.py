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
    """Install while `antar stop` answers `code` for the first `times` calls. Returns the result and all calls."""

    def run(code: int, times: int) -> tuple[subprocess.CompletedProcess, list[str]]:
        calls = tmp_path / "calls"
        programs = {
            "uv": f'[ "$2" != dir ] || {{ echo "{tmp_path}"; exit; }}',
            "sleep": "",
            "antar": f'[ "$1" != stop ] || [ "$(grep -c "antar stop" "{calls}")" -gt {times} ] || exit {code}',
        }
        for name, body in programs.items():
            (tmp_path / name).write_text(f'#!/bin/sh\necho "{name} $*" >>"{calls}"\n{body}\n')
            (tmp_path / name).chmod(0o755)
        env = {"HOME": str(tmp_path), "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
        with SCRIPT.open() as script:  # as `curl | sh` does
            result = subprocess.run(["sh"], stdin=script, env=env, capture_output=True, text=True, timeout=60)
        return result, calls.read_text().splitlines()

    return run


def test_the_installer_waits_for_a_search(install):
    result, calls = install(code=1, times=3)
    assert result.returncode == 0 and "Done." in result.stdout
    assert result.stdout.count("waiting for it to finish") == 1 and calls.count("sleep 15") == 3


def test_the_installer_gives_up_after_35_minutes(install):
    result, calls = install(code=1, times=1000)
    assert result.returncode == 1 and "Antar is searching right now. Wait a few minutes." in result.stderr
    assert calls.count("sleep 15") == 35 * 4 and not any("tool install" in call for call in calls)


def test_an_old_version_that_cannot_stop_is_replaced_at_once(install):
    result, calls = install(code=2, times=1000)
    assert result.returncode == 0 and "sleep 15" not in calls
