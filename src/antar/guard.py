"""What the model may see, and what an email may contain. Pure functions, no LLM."""

import json
import re
from datetime import date

from antar.config import Config
from antar.posts import EMAIL

MAX_BODY = 1_500
PROFILE_KEYS = (
    "name", "email", "phone", "city", "country", "institute", "major", "education_start", "education_end",
    "graduation_year", "grade", "gpa", "current_company", "current_title", "current_start", "years_experience",
    "job_titles", "countries", "remote", "excluded_countries",
)  # fmt: skip

_ARABIC = str.maketrans("٠١٢٣٤٥٦٧٨٩٬٫", "0123456789,.")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_NUMBER_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_NUMBER = re.compile(
    r"(?<!\w)(\d{1,3}(?:[., ]\d{3})+(?!\d)|\d+(?:\.\d+)?)(\s?(?:k\b|thousand\b|[أا]لف))?", re.I
)
_YEARS_IN_WORDS = re.compile(rf"\b({'|'.join(_NUMBER_WORDS)})\b(?=\W+years?\b)", re.I)
_URL = re.compile(
    r"(?:https?://|www\.)\S+|\b(?:[\w-]+\.)+(?:com|net|org|io|co|ai|me|dev|app|ly|info|biz|xyz|link|site|online|top|ru|cn)"
    r"\b(?:/\S*)?",
    re.I,
)
_PLACEHOLDER = re.compile(r"\[[^\]\n]*\]|\{[^}\n]*\}|<[^>\n]+>|\bX{2,}\b|\bTBD\b|lorem ipsum|\byour name\b", re.I)

# When a post asks for a private field.
_ASKS = {
    "address": re.compile(
        r"\b(?:home|residential|postal|mailing|street|current|full|your) address\b"
        r"|(?:^|[,;:•\n-]|\band|&)[ \t]*address[ \t]*(?=$|[,;.\n]|and\b|&)"
        r"|عنوان (?:السكن|المنزل)|عنوانك(?!\s*(?:ال)?(?:بريد|[إا]لكتروني))|(?:محل|مكان) (?:السكن|الإقامة|الاقامة)",
        re.I | re.M,
    ),
    "nationality": re.compile(
        r"(?<!any )(?<!all )(?<!of )\b(?:nationality|citizenship)\b|الجنسية|جنسيتك", re.I
    ),
    "date_of_birth": re.compile(r"\bdate of birth\b|\bbirth ?date\b|\bdob\b|تاريخ (?:الميلاد|ميلادك)", re.I),
    "expected_salary": re.compile(
        r"\b(?:expected|desired|target) (?:monthly |net |gross )?(?:salary|ctc|compensation|package)\b"
        r"|\bsalary (?:expectations?|requirements?)\b|\byour salary\b"
        r"|(?:الراتب|المرتب) (?:المتوقع|المطلوب)|توقعات(?:ك)? (?:الراتب|المالية|للراتب)",
        re.I,
    ),
}
# When a text states a private field.
_STATES = {
    "address": re.compile(
        r"\b(?:home |residential |postal |my )address\b|^\W*address\s*:|عنوان(?:ي| السكن)", re.I | re.M
    ),
    "nationality": re.compile(r"\bnationality\b|\bcitizenship\b|جنسيتي|الجنسية", re.I),
    "date_of_birth": re.compile(
        r"\bdate of birth\b|\bbirth ?date\b|\bdob\b|\bborn (?:on|in)\b|تاريخ (?:الميلاد|ميلادي)|مواليد", re.I
    ),
    "expected_salary": re.compile(
        r"\b(?:expected|desired) (?:salary|compensation|package)\b|\bsalary (?:expectations?|requirements?)\b"
        r"|(?:الراتب|المرتب) (?:المتوقع|المطلوب)",
        re.I,
    ),
    "current_salary": re.compile(
        r"\b(?:current|present|existing|last) (?:\w+ )?(?:salary|ctc|compensation|package|pay)\b|\bmy salary\b"
        r"|\bsalary\s*:|\bcurrently (?:earn|paid)|\bI (?:currently )?earn\b"
        r"|(?:الراتب|المرتب) الحالي|راتبي|مرتبي|[أا]تقاضى",
        re.I,
    ),
}  # fmt: skip


def _plain(text: str) -> str:
    """Words only, so quotes match whatever their spacing, case or punctuation."""
    return f" {re.sub(r'[\W_]+', ' ', text.translate(_ARABIC).casefold()).strip()} "


def _numbers(text: str) -> set[float]:
    text = text.translate(_ARABIC)
    found = set()
    for digits, thousand in _NUMBER.findall(text):
        grouped = re.fullmatch(r"\d{1,3}(?:[., ]\d{3})+", digits)
        value = float(re.sub(r"\D", "", digits) if grouped else digits)
        found.add(value * 1000 if thousand else value)
    return found | {float(_NUMBER_WORDS.index(word.lower())) for word in _YEARS_IN_WORDS.findall(text)}


def _has_salary_figure(text: str, salary: str) -> bool:
    figures = {number for number in _numbers(salary) if number >= 100}
    return bool(figures & _numbers(text))


def _has_date(text: str, iso_date: str) -> bool:
    try:
        day = date.fromisoformat(iso_date)
    except ValueError:
        return False
    tokens = re.findall(r"\d+|[a-z]+", text.translate(_ARABIC).lower())
    tokens = [t for t in tokens if t not in ("st", "nd", "rd", "th", "of")]
    values = [int(t) if t.isdigit() else _MONTHS.index(t[:3]) + 1 if t[:3] in _MONTHS else 0 for t in tokens]
    wanted = sorted((day.year, day.month, day.day))
    return any(sorted(values[i : i + 3]) == wanted for i in range(len(values) - 2))


def _has_address(text: str, cfg: Config) -> bool:
    public = {_plain(cfg.city), _plain(cfg.country)}
    parts = {_plain(part) for part in re.split(r"[,\n]", cfg.address) if len(part.strip()) > 3} - public
    return any(part in _plain(text) for part in parts)


def _has_value(field: str, text: str, cfg: Config) -> bool:
    match field:
        case "address":
            return _has_address(text, cfg)
        case "nationality":
            return bool(cfg.nationality) and _plain(cfg.nationality) in _plain(text)
        case "date_of_birth":
            return _has_date(text, cfg.date_of_birth)
        case _:
            return _has_salary_figure(text, getattr(cfg, field))


def private_fields(text: str) -> list[str]:
    """Private fields that a CV seems to state."""
    return [field for field, pattern in _STATES.items() if pattern.search(text)]


def visible_profile(cfg: Config) -> dict:
    """The profile without address, nationality, date of birth and salaries."""
    return {key: value for key in PROFILE_KEYS if (value := getattr(cfg, key)) not in ("", None, [])}


def visible_cv(cfg: Config, cv: str) -> str:
    """The CV without the lines that state a private field."""

    def is_private(line: str) -> bool:
        if private_fields(line) or _plain(line) == _plain(cfg.nationality):
            return True
        fields = ("address", "date_of_birth", "expected_salary", "current_salary")
        return any(_has_value(field, line, cfg) for field in fields)

    return "\n".join(line for line in cv.splitlines() if not is_private(line))


def requested(cfg: Config, post: str) -> dict[str, str]:
    """Private values this post asks for. The current salary is never among them."""
    return {field: getattr(cfg, field) for field, asks in _ASKS.items() if getattr(cfg, field) and asks.search(post)}


def problems(cfg: Config, cv: str, post: str, subject: str, body: str, evidence: list[str]) -> list[str]:
    """Why this email must not be sent; empty if it is fine."""
    text = f"{subject}\n{body}"
    allowed = requested(cfg, post)
    source = "\n".join([json.dumps(visible_profile(cfg), ensure_ascii=False), visible_cv(cfg, cv), *allowed.values()])
    found = []
    if not subject.strip() or not body.strip():
        found.append("the subject or body is empty")
    if len(body) > MAX_BODY:
        found.append(f"the body is longer than {MAX_BODY} characters")
    if _PLACEHOLDER.search(text):
        found.append("it contains a placeholder")
    quotes = [quote for quote in evidence if quote.strip()]
    if not quotes:
        found.append("evidence needs at least one exact quote from the profile or CV")
    found += [f"evidence is not in the profile or CV: {q!r}" for q in quotes if _plain(q) not in _plain(source)]
    if unknown := _numbers(text) - _numbers(source):
        found.append(f"numbers that are not in the profile or CV: {', '.join(f'{n:g}' for n in sorted(unknown))}")
    contacts = [match.rstrip(".,;:!?)»\"'") for match in EMAIL.findall(text) + _URL.findall(EMAIL.sub(" ", text))]
    if any(re.sub(r"^https?://|^www\.", "", c.lower()).rstrip("/") not in source.lower() for c in contacts):
        found.append("a link or email address that is not in the profile or CV")
    for field in _ASKS:
        if field not in allowed and (_STATES[field].search(text) or _has_value(field, text, cfg)):
            found.append(f"{field.replace('_', ' ')} is private: this post does not ask for it, or it is not set")
    same_as_expected = _numbers(cfg.current_salary) == _numbers(cfg.expected_salary) and "expected_salary" in allowed
    figure = _has_salary_figure(text, cfg.current_salary) and not same_as_expected
    if figure or _STATES["current_salary"].search(text):
        found.append("the current salary must never be mentioned")
    return found
