"""Fill profile fields from the CV. The LLM proposes, code checks."""

import json
import logging
import re

from antar import agent, posts, steps
from antar.config import Config, UserError
from antar.guard import has_date, plain

DETAILS = (
    "address", "nationality", "date_of_birth", "institute", "major", "education_start", "education_end",
    "graduation_year", "grade", "gpa", "current_company", "current_title", "current_start", "years_experience",
)  # fmt: skip
FIELDS = ("name", "email", "phone", "city", "country", *DETAILS)
MAX_TITLES = 5

logger = logging.getLogger(__name__)


def extract(cfg: Config, cv: str) -> dict[str, str | float | list[str]]:
    """Values that the CV really contains."""
    answer = agent.ask(cfg, agent.prompt("prefill.md"), cv)
    try:
        found = json.loads(answer[answer.index("{") : answer.rindex("}") + 1])
    except ValueError:
        raise UserError("The AI gave no usable answer about your CV.", "cv_not_read") from None
    checked = {field: _checked(field, found.get(field), cv) for field in FIELDS}
    checked["job_titles"] = _titles(found.get("job_titles"), cv)
    return {field: value for field, value in checked.items() if value not in (None, [])}


def _titles(items: object, cv: str) -> list[str]:
    titles: dict[str, str] = {}
    for item in items if isinstance(items, list) else []:
        if title := _checked("job_titles", item, cv):
            titles.setdefault(plain(title), title)
    return list(titles.values())[:MAX_TITLES]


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
    if field in ("email", "phone") and not _is_contact(field, value, cv):
        return None
    return value if plain(value).strip() and plain(value) in plain(source) else None


def _is_contact(field: str, value: str, cv: str) -> bool:
    try:
        steps.CHECKS[field](value)
    except steps.InvalidInput:
        return False
    if field == "phone":
        return bool(re.fullmatch(r"[+\d\s().\-/]+", value))
    return value.casefold() in {address.casefold() for address in posts.EMAIL.findall(cv)}


def fill(cfg: Config, found: dict[str, str | float | list[str]]) -> dict[str, str | float | list[str]]:
    """Fill only empty fields, because what the user typed stays. Returns what was filled."""
    filled = {field: value for field, value in found.items() if getattr(cfg, field) in ("", None, [])}
    for field, value in filled.items():
        setattr(cfg, field, value)
    logger.info("Filled from the CV: %s", ", ".join(filled) or "nothing")
    return filled
