import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from antar import __main__ as cli
from antar import config, db, helper, update, window


@pytest.fixture
def pypi(monkeypatch):
    """Answers of PyPI; the last one is used again. `installed` is the version of this copy."""
    state = {"answers": [], "asked": 0, "installed": "0.9.0"}

    def get(url, timeout):
        assert url == "https://pypi.org/pypi/antar-agent/json" and timeout
        state["asked"] += 1
        answer = state["answers"][0]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer, request=httpx.Request("GET", url))

    monkeypatch.setattr(update.httpx, "get", get)
    monkeypatch.setattr(update, "version", lambda name: state["installed"])
    return state


def released(version):
    return {"info": {"version": version}}


def forget_the_check(hours):
    with db.connect() as conn:
        db.set_state(conn, "update_checked", db.iso(datetime.now(UTC) - timedelta(hours=hours)))


def test_pypi_is_asked_every_six_hours(home, pypi):
    pypi["answers"] = [released("0.10.0")]
    expected = {"current": "0.9.0", "latest": "0.10.0", "available": True, "failed": False}
    assert update.check() == update.check() == expected and pypi["asked"] == 1
    forget_the_check(hours=5)
    update.check()
    assert pypi["asked"] == 1
    forget_the_check(hours=7)
    update.check()
    assert pypi["asked"] == 2


@pytest.mark.parametrize("answer", [httpx.ConnectError("offline"), [], {}, released(None), released("1.0rc1")])
def test_a_bad_answer_is_not_an_update_and_not_repeated(home, pypi, answer):
    pypi["answers"] = [answer]
    assert update.check()["available"] is False
    assert update.check()["latest"] == "" and pypi["asked"] == 1


@pytest.mark.parametrize("latest", ["0.9.0", "0.8.9"])
def test_the_same_or_an_older_version_is_no_update(home, pypi, latest):
    pypi["answers"] = [released(latest)]
    assert not update.check()["available"]


@pytest.fixture
def tool(tmp_path, monkeypatch):
    """This copy looks like one that uv installed; returns the jobs for the helper."""
    prefix = tmp_path / "tools" / "antar-agent"
    prefix.mkdir(parents=True)
    path = json.dumps(str(tmp_path / "bin" / "antar"))
    (prefix / "uv-receipt.toml").write_text(f'[tool]\nentrypoints = [{{ name = "antar", install-path = {path} }}]\n')
    monkeypatch.setattr(update.sys, "prefix", str(prefix))
    monkeypatch.setattr(update, "find_uv", lambda: "/bin/uv")
    monkeypatch.setattr(update.tempfile, "tempdir", str(tmp_path))  # the helper that would delete its copy never runs
    jobs = []

    def popen(command, **options):
        jobs.append({**json.loads(command[-1]), "program": command[:-1], "options": options})

    monkeypatch.setattr(update.subprocess, "Popen", popen)
    return jobs


def test_update_hands_over_to_the_helper(home, pypi, tool, tmp_path):
    pypi["answers"] = [released("0.10.0")]
    update.start()
    job = tool[0]
    assert job["commands"][0] == ["/bin/uv", "tool", "upgrade", "antar-agent"]
    assert job["commands"][1][1:] == ["-m", "antar", "install-browser"]
    assert job["restart"][1:] == ["-m", "antar", "ui", "--background", "--resume"]
    assert set(job["locks"]) == {"server", "tick", "lock"} and not job["delete"]
    program = job["program"]
    assert Path(program[0]).is_file() and Path(program[2]).read_text() == Path(helper.__file__).read_text()
    assert tmp_path / "tools" not in Path(program[2]).parents
    environment = job["options"]["env"]
    assert environment["UV_TOOL_DIR"] == str(tmp_path / "tools")
    assert environment["UV_TOOL_BIN_DIR"] == str(tmp_path / "bin")
    # The new server still has the old version, so the update did not work.
    assert update.check()["failed"]
    pypi["installed"] = "0.10.0"
    assert not update.check()["failed"]


def test_update_refuses(home, pypi, tool, monkeypatch):
    pypi["answers"] = [released("0.10.0")]
    for name in ("tick", "lock"):
        with config.lock(name), pytest.raises(config.Busy):
            update.start()
    monkeypatch.setattr(update, "find_uv", lambda: None)
    with pytest.raises(config.UserError) as error:
        update.start()
    assert error.value.code == "update_not_possible"
    monkeypatch.setattr(update, "find_uv", lambda: "/bin/uv")
    (Path(update.sys.prefix) / "uv-receipt.toml").unlink()
    with pytest.raises(config.UserError):
        update.start()
    assert not tool and not update.check()["failed"]


def test_uv_is_found_outside_the_path(tmp_path, monkeypatch):
    uv = tmp_path / ".local/bin" / ("uv.exe" if os.name == "nt" else "uv")
    uv.parent.mkdir(parents=True)
    uv.touch(mode=0o755)
    monkeypatch.setattr(update.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert Path(update.find_uv()) == uv


# The helper, as a real process


def write(path: Path, text: str) -> list[str]:
    return [sys.executable, "-c", f"open({str(path)!r}, 'a').write({text!r})"]


def wait_for(path: Path, text: str) -> None:
    deadline = time.monotonic() + 20
    while not (path.exists() and path.read_text() == text):
        assert time.monotonic() < deadline, path.read_text() if path.exists() else "nothing was written"
        time.sleep(0.05)


def test_the_helper_waits_for_antar_and_for_a_run(home, tmp_path):
    config.ensure_home()
    done = tmp_path / "done"
    with config.lock():
        process = update.start_helper([write(done, "1"), write(done, "2")], locks=["lock"], restart=write(done, "3"))
        time.sleep(0.5)
        assert process.poll() is None and not done.exists()
        process.stdin.close()  # as if this process had ended
        time.sleep(0.5)
        assert not done.exists()
    assert process.wait(20) == 0
    wait_for(done, "123")
    assert not config.is_locked("lock")


def test_the_server_starts_again_after_a_failed_update(home, tmp_path, monkeypatch):
    config.ensure_home()
    done = tmp_path / "done"
    job = {
        "home": str(home), "commands": [[sys.executable, "-c", "print('no network'); exit(3)"], write(done, "never")],
        "locks": ["server"], "restart": write(done, "restart"), "log": True, "delete": False, "messages": ["", ""],
    }  # fmt: skip
    run = helper.run
    monkeypatch.setattr(helper, "run", lambda command, log: run(command, log, seconds=0))
    monkeypatch.setattr(helper.sys, "stdin", open(os.devnull))
    assert helper.main(job) == 3
    wait_for(done, "restart")
    assert "no network" in (home / "update.log").read_text()


def test_the_helper_needs_only_the_standard_library():
    code = (
        "import sys, runpy; before = set(sys.modules); runpy.run_path(sys.argv[1]);"
        "print({m.split('.')[0] for m in set(sys.modules) - before} - set(sys.stdlib_module_names))"
    )
    command = [sys.executable, "-I", "-c", code, helper.__file__]
    assert subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip() == "set()"


def test_hidden_programs_have_no_console_on_windows(monkeypatch):
    monkeypatch.setattr(window.sys, "platform", "win32")
    monkeypatch.setattr(window.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    assert window.hidden()["creationflags"] == 0x08000000


# Uninstall


@pytest.fixture
def steps(home, monkeypatch):
    """What an uninstall does before the helper starts, in order."""
    config.ensure_home()
    done = []
    monkeypatch.setattr(window, "is_running", lambda: False)
    monkeypatch.setattr(update.schedule, "turn_off", lambda: done.append("schedule"))
    monkeypatch.setattr(update.shortcut, "remove", lambda: done.append("icon"))
    monkeypatch.setattr(update.subprocess, "run", lambda command, **options: done.append(command[2:]))
    return done


@pytest.mark.parametrize("answer,deleted", [("", False), ("n", False), ("y", True)])
def test_uninstall_asks_about_the_data(tool, steps, home, monkeypatch, answer, deleted):
    questions = []
    monkeypatch.setattr("builtins.input", lambda question: questions.append(question) or answer)
    monkeypatch.setattr(update.sys, "platform", "win32")  # does not wait for the helper
    monkeypatch.setattr(update, "_base_python", lambda: Path(sys.executable))
    assert cli.main(["uninstall"]) == 0
    assert "[y/N]" in questions[0] and steps == ["schedule", "icon", ["patchright", "uninstall"]]
    job = tool[0]
    assert job["commands"] == [["/bin/uv", "tool", "uninstall", "antar-agent"]]
    assert job["delete"] is deleted and (str(home) in job["messages"][0]) is not deleted


@pytest.mark.parametrize("name", ["lock", "tick"])
def test_uninstall_changes_nothing_during_a_search(tool, steps, monkeypatch, name):
    monkeypatch.setattr("builtins.input", lambda question: "y")
    with config.lock(name):
        assert cli.main(["uninstall"]) == 1
    assert steps == [] and tool == []


@pytest.mark.parametrize("delete", [False, True])
def test_the_helper_keeps_or_deletes_the_data(home, tmp_path, capfd, delete):
    config.write_private("cv.pdf", b"cv")
    messages = ("Removed", "Not removed")
    process = update.start_helper([write(tmp_path / "done", "1")], delete=delete, messages=messages)
    process.stdin.close()
    assert process.wait(20) == 0
    assert (tmp_path / "done").exists() and (home / "cv.pdf").exists() is not delete
    assert capfd.readouterr().out.strip() == "Removed"
