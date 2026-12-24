"""Fill profile fields from the CV. The LLM proposes, code checks."""

import json
import logging

from antar import agent
from antar.config import Config
from antar.guard import has_date, plain

FIELDS = (
    "address", "nationality", "date_of_birth", "institute", "major", "education_start", "education_end",
    "graduation_year", "grade", "gpa", "current_company", "current_title", "current_start", "years_experience",
)  # fmt: skip

logger = logging.getLogger(__name__)


def extract(cfg: Config, cv: str) -> dict[str, str | float]:
    """Values that the CV really contains."""
    answer = agent.ask(cfg, agent.prompt("prefill.md"), cv)
    try:
        found = json.loads(answer[answer.index("{") : answer.rindex("}") + 1])
    except ValueError:
        logger.warning("The CV answer was not valid JSON")
        return {}
    checked = {field: _checked(field, found.get(field), cv) for field in FIELDS}
    return {field: value for field, value in checked.items() if value is not None}


def _checked(field: str, item: object, cv: str) -> str | float | None:
    if not isinstance(item, dict):
        return None
    value, source = str(item.get("value") or "").strip(), str(item.get("source") or "")
    if not value or not source.strip() or plain(source) not in plain(cv):
        return None
    if field == "years_experience":
        try:
            years = float(value)
        except ValueError:
            return None
        return years if 0 <= years <= 60 else None
    if field == "date_of_birth":
        return value if has_date(source, value) else None
    return value if plain(value).strip() and plain(value) in plain(cv) else None


def fill(cfg: Config, found: dict[str, str | float]) -> None:
    """Only empty fields; what the user typed stays."""
    for field, value in found.items():
        if getattr(cfg, field) in ("", None):
            setattr(cfg, field, value)
