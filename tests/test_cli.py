import pytest

from antar import __main__ as cli
from antar import config, wizard


def test_help(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--help"])
    assert done.value.code == 0 and "login" in capsys.readouterr().out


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
