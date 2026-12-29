"""What each setup step does, without asking or showing anything. Used by the wizard and the web UI."""

import io
import re
from collections.abc import Callable
from dataclasses import asdict, fields, replace
from datetime import date

import httpx
from pydantic import TypeAdapter, ValidationError

from antar import config, db, guard, mail, posts
from antar.config import Config, UserError

MAX_CV_BYTES = 10_000_000


class InvalidInput(UserError, ValueError):
    """An answer that the user must correct."""

    code = "invalid"


class InvalidFields(UserError):
    """Config changes that were not saved."""

    code = "invalid"

    def __init__(self, names: list[str]):
        super().__init__(f"Invalid values: {', '.join(names)}")
        self.fields = names


# Profile and settings


def check_email(text: str) -> str:
    if not posts.EMAIL.fullmatch(text):
        raise InvalidInput("That is not an email address.")
    return text


def _phone(text: str) -> str:
    if len(re.findall(r"\d", text)) < 7:
        raise InvalidInput("Please enter the full phone number.")
    return text


def _date(text: str) -> str:
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise InvalidInput("Please use the form 1999-03-12.") from None


def _years(text: str) -> float:
    try:
        years = float(text)
    except ValueError:
        years = -1
    if not 0 <= years <= 60:
        raise InvalidInput("Please enter a number of years, such as 2 or 2.5.")
    return years


CHECKS: dict[str, Callable] = {
    "email": check_email, "phone": _phone, "date_of_birth": _date, "years_experience": _years,
}  # fmt: skip


def update(changes: dict) -> Config:
    """Save some fields from the web UI. Fields that are not set yet may stay so. The caller holds the lock."""
    old = config.load()
    not_editable = {"llm_provider", "llm_model"}  # only a working sign-in sets these
    invalid = set(changes) - ({f.name for f in fields(Config)} - not_editable)
    if changes.get("accepted_risks") is False:
        invalid.add("accepted_risks")
    try:
        cfg = TypeAdapter(Config).validate_python({**asdict(old), **changes})
    except ValidationError as e:
        raise InvalidFields(sorted(invalid | {str(error["loc"][0]) for error in e.errors()})) from e

    for name in changes.keys() & CHECKS.keys():
        value = getattr(cfg, name)
        if value not in ("", None):
            try:
                setattr(cfg, name, CHECKS[name](value))
            except InvalidInput:
                invalid.add(name)
    if cfg.country != old.country and "countries" not in changes and cfg.countries == [old.country]:
        cfg.countries = [cfg.country]
    if cfg.country and not {"countries", "remote"} & changes.keys():
        default_places(cfg)
    if not cfg.queries or ("queries" not in changes and not has_own_queries(old)):
        cfg.queries = generated_queries(cfg)

    invalid |= config.errors(cfg).keys() & changes.keys()
    if invalid:
        raise InvalidFields(sorted(invalid))
    config.save(cfg)
    return cfg


# CV


def save_cv(data: bytes) -> None:
    """Copy the CV and its text into Antar's folder."""
    from pypdf import PdfReader

    if len(data) > MAX_CV_BYTES:
        raise InvalidInput("The file is larger than 10 MB.", "cv_too_large")
    try:
        text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    except Exception:  # pypdf raises many types for damaged files
        raise InvalidInput("This is not a readable PDF.", "cv_unreadable") from None
    if len(text.split()) < 20:
        raise InvalidInput(
            "This PDF has no text, so it is probably a scan. Please export your CV as a text PDF.", "cv_scan"
        )
    config.write_private("cv.txt", text)
    config.write_private("cv.pdf", data)


def private_in_cv(found: dict, cv: str) -> list[str]:
    """Private fields that every employer will see in the attached file."""
    extracted = {field for field in ("address", "nationality", "date_of_birth") if field in found}
    return sorted(extracted | set(guard.private_fields(cv)))


# LLM


def models(cfg: Config, provider: str) -> tuple[list[str], str]:
    """The models of a signed-in account, and the one to use unless the user picks another."""
    from antar import chatgpt, claude

    if provider == "claude":
        found = claude.list_models()
        default = next((m for m in found if "haiku" in m), found[0] if found else "")
    else:
        found = chatgpt.list_models()
        cheap = next((m for m in found if "mini" in m), "") if not chatgpt.is_oauth() else ""
        default = cheap or (found[0] if found else "")
    if not found:
        raise UserError("This account has no model that Antar can use.", "llm_no_model")
    if provider == cfg.llm_provider and cfg.llm_model in found:
        default = cfg.llm_model
    return found, default


def use_model(cfg: Config, provider: str, model: str) -> None:
    """Make a test call, then save the choice."""
    from antar import agent

    try:
        agent.ask(replace(cfg, llm_provider=provider, llm_model=model), "Reply with the word OK.", "Are you there?")
    except Exception as e:
        code, reason = llm_problem(e)
        raise UserError(f"The test call to {model} failed: {reason}", code) from e
    cfg.llm_provider, cfg.llm_model = provider, model
    config.save(cfg)
    with db.connect() as conn:
        db.set_state(conn, "llm", "ok")


def llm_problem(error: Exception) -> tuple[str, str]:
    """Why an LLM call failed, as a code and as text."""
    from antar import agent

    if "user_not_eligible" in str(error) or getattr(error, "code", None) == "subscription_sharing_user_not_eligible":
        return "llm_not_eligible", "this ChatGPT account cannot share its plan with apps."
    return {
        "limit": ("llm_limit", "the usage limit is reached. See https://chatgpt.com/settings/usage"),
        "expired": ("llm_expired", "the sign-in was refused. Please sign in again."),
        "other": ("llm_failed", f"{type(error).__name__}. Please try again later."),
    }[agent.failure_kind(error)]


def save_key(provider: str, key: str) -> None:
    """Check an API key with its provider, then store it."""
    from antar import chatgpt, claude

    module, company = (claude, "Anthropic") if provider == "claude" else (chatgpt, "OpenAI")
    try:
        module.save_key(key)
    except httpx.HTTPStatusError as e:
        raise UserError(f"{company} refused the key (HTTP {e.response.status_code}).", "key_refused") from e
    except httpx.InvalidURL as e:
        raise UserError("That does not look like an API key.", "key_refused") from e


# Search


def generated_queries(cfg: Config) -> list[str]:
    found = posts.default_queries(cfg.job_titles, cfg.countries, cfg.remote) if cfg.job_titles else []
    return found[: cfg.max_queries]


def has_own_queries(cfg: Config) -> bool:
    return bool(cfg.queries) and cfg.queries != generated_queries(cfg)


def default_places(cfg: Config) -> None:
    if not cfg.countries and not cfg.remote:
        cfg.countries, cfg.remote = [cfg.country], True


# Gmail and LinkedIn


def save_gmail(address: str, password: str) -> None:
    mail.check_login(address, password)
    config.save_secrets(gmail_address=address, gmail_app_password=password)


def send_test_email(cfg: Config) -> None:
    try:
        mail.notify(cfg, "test email", "Antar can send email from your account.")
    except (mail.NotSent, mail.DeliveryUnknown) as e:
        raise UserError(f"The test email was not sent: {e}", "test_email_failed") from e


def connect_linkedin(before_sign_in: Callable[[], None] = lambda: None) -> None:
    from antar import linkedin

    linkedin.install_browser()
    before_sign_in()
    linkedin.sign_in()
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "ok")


def can_test_search(cfg: Config) -> bool:
    return bool(cfg.queries) and (config.HOME / "cv.txt").exists()


def test_search(cfg: Config) -> list[str]:
    """Try one search and return its warnings. Posts it finds are kept for the first run."""
    from antar.tools import Toolbox

    box = Toolbox(cfg)
    box.searching = True
    answer = box.search_linkedin([0])
    if box.search_stopped or answer.startswith("Refused"):
        raise UserError("LinkedIn did not allow the test search. Run antar status for the reason.", "linkedin_search")
    return box.warnings
