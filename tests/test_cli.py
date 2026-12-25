import re
from pathlib import Path

import pytest

from antar import __main__ as cli
from antar import config, wizard


def test_help(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--help"])
    assert done.value.code == 0 and "login" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--version"])
    assert done.value.code == 0 and re.fullmatch(r"\d+\.\d+\.\d+\n", capsys.readouterr().out)


def test_internal_options_are_hidden(capsys):
    with pytest.raises(SystemExit):
        cli.main(["ui", "--help"])
    assert "--background" not in capsys.readouterr().out


@pytest.mark.parametrize("name", ["install.sh", "install.ps1"])
def test_installers_are_short_and_do_nothing_if_cut_off(name):
    lines = (Path(__file__).parent.parent / name).read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 80 and lines[-1].split(" #")[0] in ("main", "Install-Antar")


def test_the_windows_command_is_the_same_everywhere_and_runs_one_string():
    root = Path(__file__).parent.parent
    url = "https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install"
    command = 'powershell -ExecutionPolicy ByPass -c "(iwr -useb {}.ps1).Content | iex"'
    for name in ("README.md", "install.ps1"):
        assert command.format(url) in (root / name).read_text(encoding="utf-8")
    page = (root / "web/src/UpdateNotice.tsx").read_text(encoding="utf-8")
    assert f'"{url}"' in page and command.format("${SCRIPT}") in page


def test_errors_are_clear_and_unexpected_ones_are_logged(cfg, home, monkeypatch, capsys):
    def user_error(*args, **kwargs):
        raise config.UserError("Do this instead.")

    monkeypatch.setattr(wizard, "login_llm", user_error)
    assert cli.main(["login", "chatgpt"]) == 1
    assert capsys.readouterr().err == "Do this instead.\n"

    monkeypatch.setattr(wizard, "login_llm", lambda *a, **k: 1 / 0)
    assert cli.main(["login", "claude"]) == 1
    assert "antar.log" in capsys.readouterr().err
    assert "ZeroDivisionError" in (home / "antar.log").read_text()
