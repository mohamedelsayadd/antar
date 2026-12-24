"""Every code that the web UI can receive must have a text. Vitest checks that both languages have the same keys."""

import ast
import json
from pathlib import Path

import pytest

from antar import guard, steps

ROOT = Path(__file__).parent.parent
ERRORS = {"UserError", "ConfigError", "Busy", "InvalidInput", "SignInError", "LoginExpired"}
# Results of decisions and of the agent that Antar itself words.
REASONS = ["no decision", "failed safety check", "already applied", "already applied to this job"]


def error_codes() -> set[str]:
    found = {"forbidden", "no_session", "offline"}
    for path in (ROOT / "src/antar").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and len(node.args) > 1:
                name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                if name in ERRORS and isinstance(node.args[1], ast.Constant):
                    found.add(node.args[1].value)
            if isinstance(node, ast.ClassDef):
                found |= {
                    item.value.value
                    for item in node.body
                    if isinstance(item, ast.Assign) and item.targets[0].id == "code"
                }
    llm = [ValueError("user_not_eligible"), ValueError("usage_limit_exceeded"), ValueError()]
    expired = ValueError("subscription_sharing_invalid_user")
    return (found | {steps.llm_problem(e)[0] for e in [*llm, expired]}) - {"guard"}  # shown as its problems


@pytest.mark.parametrize("language", ["en", "ar"])
def test_every_code_has_a_text(language):
    texts = json.loads((ROOT / f"web/src/{language}.json").read_text(encoding="utf-8"))
    codes = error_codes()
    assert {"busy", "cv_scan", "llm_limit", "schedule_failed"} <= codes
    keys = [f"error.{code}" for code in codes] + [f"guard.{code}" for code in guard.MESSAGES]
    keys += [f"reason.{reason.replace(' ', '_')}" for reason in REASONS]
    assert [key for key in keys if key not in texts] == []
