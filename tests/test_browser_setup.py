"""`antar install-browser`. Nothing is ever installed here."""

import subprocess
from types import SimpleNamespace

import pytest

from antar import __main__ as cli
from antar import linkedin

UBUNTU = "Missing system dependencies (2):\n  libnss3\n  libgbm1\n"
PROBLEM = "Host system is missing dependencies!\n║     libnss3.so ║\n║     libgbm.so.1 ║"


@pytest.fixture
def linux(monkeypatch):
    """A computer without the libraries: `problems` are the results of starting Chromium, `calls` the commands."""
    state = SimpleNamespace(problems=[PROBLEM, ""], calls=[], listing=(1, UBUNTU), result=0, questions=[], answer="y")

    def run(command, **options):
        state.calls.append(command[3:])
        code, output = state.listing if "--dry-run" in command else (0 if "install" in command else state.result, "")
        return subprocess.CompletedProcess(command, code, output, "")

    def ask(question):
        state.questions.append(question)
        return state.answer

    monkeypatch.setattr(linkedin.subprocess, "run", run)
    monkeypatch.setattr(linkedin.sys, "platform", "linux")
    monkeypatch.setattr(linkedin.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(linkedin, "_start_problem", lambda: state.problems.pop(0))
    monkeypatch.setattr("builtins.input", ask)
    return state


INSTALL = ["install", "chromium", "--no-shell"]
LIBRARIES = ["install-deps", "chromium"]


def test_nothing_is_asked_if_chromium_starts(linux):
    linux.problems = [""]
    assert cli.main(["install-browser"]) == 0
    assert linux.calls == [INSTALL] and not linux.questions


def test_libraries_are_installed_after_asking(linux, capsys):
    assert cli.main(["install-browser"]) == 0
    output = capsys.readouterr().out
    assert linux.calls == [INSTALL, [*LIBRARIES, "--dry-run"], LIBRARIES]
    assert "libnss3, libgbm1" in output and "password" in linux.questions[0] and "works now" in output


@pytest.mark.parametrize("answer", ["", "n"])
def test_without_a_yes_the_command_is_shown(linux, capsys, answer):
    linux.answer = answer
    assert cli.main(["install-browser"]) == 0
    assert LIBRARIES not in linux.calls and "-m patchright install-deps chromium" in capsys.readouterr().out


def test_without_a_terminal_nothing_is_asked(linux, capsys, monkeypatch):
    monkeypatch.setattr(linkedin.sys, "stdin", None)
    assert cli.main(["install-browser"]) == 0
    assert not linux.questions and "install-deps chromium" in capsys.readouterr().out


def test_a_failed_installation_shows_the_command(linux, capsys):
    linux.result = 1
    assert cli.main(["install-browser"]) == 0
    output = capsys.readouterr().out
    assert "install-deps chromium" in output and "works now" not in output


def test_other_distributions_get_the_names(linux, capsys):
    linux.listing = (0, "Cannot install dependencies for arch")
    assert cli.main(["install-browser"]) == 0
    assert "libgbm.so.1, libnss3.so" in capsys.readouterr().out and not linux.questions


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_other_systems_need_no_libraries(linux, monkeypatch, platform):
    monkeypatch.setattr(linkedin.sys, "platform", platform)
    assert cli.main(["install-browser"]) == 0
    assert linux.calls == [INSTALL]


def test_a_missing_browser_is_a_problem(monkeypatch, tmp_path):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    assert "Executable doesn't exist" in linkedin._start_problem()
