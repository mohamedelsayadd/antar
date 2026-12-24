"""The setup wizard and the logins."""

import io
import re
from collections.abc import Callable
from datetime import date
from getpass import getpass
from pathlib import Path

import httpx

from antar import config, db, guard, mail, posts, schedule
from antar.config import Config, UserError

CLAUDE_SUBSCRIPTION = "Claude subscription (Pro/Max) — sign in"
CLAUDE_API_KEY = "Anthropic API key"
CLAUDE_SUBSCRIPTION_WARNING = (
    "Warning: Anthropic's terms forbid using Claude subscriptions in third-party apps.\n"
    "Your Claude account may be restricted or closed."
)
CLAUDE_KEY_HELP = (
    "Claude API keys come from https://platform.claude.com/settings/keys\n"
    "It is billed per token, separately from any Claude Pro or Max subscription."
)
RISKS = """Before you start:
- Automation breaks LinkedIn's terms of service. LinkedIn may restrict or close your account.
- An AI writes and sends application emails from your Gmail WITHOUT asking you first. It can make mistakes.
- Your profile, CV text and the posts found are sent to the LLM provider you choose.
- Your CV file is attached to applications as it is."""
GMAIL_HELP = """Antar sends email with a Gmail app password, not your normal password.
It needs 2-Step Verification. Create one here: https://myaccount.google.com/apppasswords"""
LABELS = {
    "name": "Full name", "email": "Email", "phone": "Phone", "city": "City", "country": "Country",
    "address": "Address", "nationality": "Nationality", "date_of_birth": "Date of birth (YYYY-MM-DD)",
    "institute": "University or institute", "major": "Major", "education_start": "Education start",
    "education_end": "Education end", "graduation_year": "Graduation year", "grade": "Grade", "gpa": "GPA",
    "current_company": "Current company", "current_title": "Current title", "current_start": "Started there",
    "years_experience": "Years of experience", "current_salary": "Current salary (never sent)",
    "expected_salary": "Expected salary (sent only if a post asks)",
}  # fmt: skip
REQUIRED_FIELDS = ("name", "email", "phone", "city", "country")
MAX_CV_BYTES = 10_000_000


# Questions


def _email(text: str) -> str:
    if not posts.EMAIL.fullmatch(text):
        raise ValueError("That is not an email address.")
    return text


def _phone(text: str) -> str:
    if len(re.findall(r"\d", text)) < 7:
        raise ValueError("Please enter the full phone number.")
    return text


def _date(text: str) -> str:
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise ValueError("Please use the form 1999-03-12.") from None


def _years(text: str) -> float:
    try:
        years = float(text)
    except ValueError:
        years = -1
    if not 0 <= years <= 60:
        raise ValueError("Please enter a number of years, such as 2 or 2.5.")
    return years


def _list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


CHECKS: dict[str, Callable] = {"email": _email, "phone": _phone, "date_of_birth": _date, "years_experience": _years}


def ask(question: str, current: object = "", check: Callable = str, optional: bool = False) -> object:
    """Enter keeps the current value; '-' clears an optional one."""
    shown = ", ".join(current) if isinstance(current, list) else "" if current is None else f"{current}"
    hint = f" [{shown}]" if shown else " (optional)" if optional else ""
    while True:
        answer = input(f"{question}{hint}: ").strip()
        if not answer and (shown or optional):
            return current
        if answer == "-" and optional:
            return type(current)() if current is not None else None
        if not answer:
            print("This is needed.")
            continue
        try:
            return check(answer)
        except ValueError as e:
            print(e)


def confirm(question: str, default: bool = True) -> bool:
    while True:
        answer = input(f"{question} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes", "n", "no"):
            return answer.startswith("y")


def ask_fields(cfg: Config, fields: tuple[str, ...]) -> None:
    for field in fields:
        optional = field not in config.REQUIRED and field != "years_experience"
        setattr(cfg, field, ask(LABELS[field], getattr(cfg, field), CHECKS.get(field, str), optional))


def choose(question: str, options: list[str], current: str) -> str:
    """Pick from a numbered list; Enter keeps the current option."""
    print(question)
    for number, option in enumerate(options, 1):
        print(f"  {number}. {option}{'  (current)' if option == current else ''}")
    while True:
        answer = input("> ").strip()
        if not answer and current in options:
            return current
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        print(f"Please enter a number from 1 to {len(options)}.")


def login_llm(cfg: Config, provider: str, choose_model: bool) -> None:
    """Sign in, pick a model, make a test call, then save the choice."""
    from antar import agent, chatgpt, claude

    if provider == "claude":
        method = choose(
            "How should Antar connect to Claude?", [CLAUDE_SUBSCRIPTION, CLAUDE_API_KEY], CLAUDE_SUBSCRIPTION
        )
        if method == CLAUDE_SUBSCRIPTION:
            print(CLAUDE_SUBSCRIPTION_WARNING)
            if input("Type yes to continue: ").strip().lower() != "yes":
                raise UserError("Claude sign-in stopped.")
            claude.sign_in()
        else:
            print(CLAUDE_KEY_HELP)
            key = getpass("Anthropic API key (hidden): ").strip()
            try:
                claude.save_key(key)
            except httpx.HTTPStatusError as e:
                raise UserError(f"Anthropic refused the key (HTTP {e.response.status_code}).") from e
            except httpx.InvalidURL as e:
                raise UserError("That does not look like an API key.") from e
        models = claude.list_models()
        default = next((m for m in models if "haiku" in m), models[0] if models else "")
    else:
        chatgpt.sign_in()
        models = chatgpt.list_models()
        default = models[0] if models else ""
    if not models:
        raise UserError("This account has no model that Antar can use.")
    if provider == cfg.llm_provider and cfg.llm_model in models:
        default = cfg.llm_model
    model = choose("Which model should Antar use?", models, default) if choose_model else default
    candidate = Config(llm_provider=provider, llm_model=model)
    try:
        agent.ask(candidate, "Reply with the word OK.", "Are you there?")
    except Exception as e:
        raise UserError(f"The test call to {model} failed: {_reason(e)}") from e
    cfg.llm_provider, cfg.llm_model = provider, model
    config.save(cfg)
    with db.connect() as conn:
        db.set_state(conn, "llm", "ok")
    print(f"Connected. Using {model}.")


def _reason(error: Exception) -> str:
    from antar import agent

    if "user_not_eligible" in str(error) or getattr(error, "code", None) == "subscription_sharing_user_not_eligible":
        return "this ChatGPT account cannot share its plan with apps."
    return {
        "limit": "the usage limit is reached. See https://chatgpt.com/settings/usage",
        "expired": "the sign-in was refused. Please sign in again.",
        "other": f"{type(error).__name__}. Please try again later.",
    }[agent.failure_kind(error)]


def login_linkedin() -> None:
    from antar import linkedin

    linkedin.install_browser()
    print(
        "A browser window opens now. Sign in to LinkedIn there and finish any check it shows"
        " (captcha, code, confirm it is you). Antar never sees or stores your password."
    )
    linkedin.sign_in()
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "ok")
    print("LinkedIn is connected.")


# Setup


def setup(cfg: Config, step: str | None) -> None:
    """All steps, or one. Each step is saved, so an interrupted setup can continue."""
    accept_risks(cfg)
    if step:
        {
            "profile": lambda: profile_step(cfg),
            "cv": lambda: cv_step(cfg, full=True),
            "llm": lambda: login_llm(cfg, choose_provider(cfg), choose_model=True),
            "search": lambda: search_step(cfg, full=True),
            "gmail": lambda: gmail_step(cfg),
            "linkedin": lambda: linkedin_step(cfg),
            "settings": lambda: settings_step(cfg),
            "schedule": lambda: schedule_step(ask_first=True),
        }[step]()
        config.save(cfg)
        return

    full = choose("Which setup?", ["Quick Setup", "Full Setup"], "Quick Setup") == "Full Setup"
    old_country = cfg.country
    ask_fields(cfg, REQUIRED_FIELDS)
    if cfg.countries == [old_country]:
        cfg.countries = [cfg.country]
    config.save(cfg)
    has_cv = (config.HOME / "cv.txt").exists()
    if not (has_cv and confirm("Keep the CV you gave before?")):
        read_cv()
    has_own_queries = bool(cfg.queries) and cfg.queries != _generated_queries(cfg)
    cfg.job_titles = ask("Job titles you want, separated by commas", cfg.job_titles, _list)
    config.save(cfg)
    with db.connect() as conn:
        llm_works = db.get_state(conn, "llm") == "ok"
        linkedin_works = db.get_state(conn, "linkedin") == "ok"
    if not (llm_works and confirm(f"Keep using {cfg.llm_provider} ({cfg.llm_model})?")):
        login_llm(cfg, choose_provider(cfg), choose_model=full)
    prefill_step(cfg, full)
    config.save(cfg)
    search_step(cfg, full, has_own_queries)
    config.save(cfg)
    address = config.load_secrets().get("gmail_address")
    if not (address and confirm(f"Keep sending from {address}?")):
        gmail_step(cfg)
    if not (linkedin_works and confirm("Keep the saved LinkedIn sign-in?")):
        linkedin_step(cfg)
    if full:
        settings_step(cfg)
        config.save(cfg)
    schedule_step(ask_first=full)
    print("\nAntar is ready. Try it now with: antar run")


def accept_risks(cfg: Config) -> None:
    if cfg.accepted_risks:
        return
    print(RISKS)
    if input("Type yes to accept these risks: ").strip().lower() != "yes":
        raise UserError("Setup stopped. Nothing was changed.")
    cfg.accepted_risks = True


def choose_provider(cfg: Config) -> str:
    names = {"ChatGPT (sign in with your plan)": "chatgpt", "Claude (subscription or API key)": "claude"}
    current = next(name for name, provider in names.items() if provider == cfg.llm_provider)
    return names[choose("Which AI should Antar use?", list(names), current)]


def profile_step(cfg: Config) -> None:
    ask_fields(cfg, tuple(LABELS))


def read_cv() -> None:
    """Copy the CV and its text into Antar's folder."""
    from pypdf import PdfReader

    def check(answer: str) -> bytes:
        path = Path(answer.strip("'\"")).expanduser()
        try:
            data = path.read_bytes()
        except OSError:
            raise ValueError(f"Cannot read {path}.") from None
        if len(data) > MAX_CV_BYTES:
            raise ValueError("The file is larger than 10 MB.")
        try:
            text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
        except Exception:  # pypdf raises many types for damaged files
            raise ValueError("This is not a readable PDF.") from None
        if len(text.split()) < 20:
            raise ValueError("This PDF has no text, so it is probably a scan. Please export your CV as a text PDF.")
        config.write_private("cv.txt", text)
        return data

    config.write_private("cv.pdf", ask("Path of your CV (PDF)", check=check))


def cv_step(cfg: Config, full: bool) -> None:
    read_cv()
    prefill_step(cfg, full)


def prefill_step(cfg: Config, full: bool) -> None:
    """Fill the profile from the CV and let the user correct it."""
    from antar import prefill

    print("Reading your CV...")
    cv = (config.HOME / "cv.txt").read_text(encoding="utf-8")
    try:
        found = prefill.extract(cfg, cv)
    except Exception as e:  # the profile can be typed instead
        print(f"The CV could not be read automatically: {_reason(e)}")
        found = {}
    prefill.fill(cfg, found)
    if full:
        ask_fields(cfg, prefill.FIELDS)
    else:
        _review(cfg, [field for field in prefill.FIELDS if getattr(cfg, field) not in ("", None)])
        if cfg.years_experience is None:
            ask_fields(cfg, ("years_experience",))
    private = {f for f in ("address", "nationality", "date_of_birth") if f in found} | set(guard.private_fields(cv))
    if private:
        names = ", ".join(sorted(field.replace("_", " ") for field in private))
        print(
            f"Note: your CV seems to show: {names}. Every employer will see it, because the file is attached "
            "unchanged. To replace it, run: antar setup cv"
        )


def _review(cfg: Config, fields: list[str]) -> None:
    while fields:
        print("From your CV:")
        for number, field in enumerate(fields, 1):
            note = "  (estimated, please check)" if field == "years_experience" else ""
            print(f"  {number}. {LABELS[field]}: {getattr(cfg, field)}{note}")
        answer = input("Press Enter if this is right, or type the number of a line to correct: ").strip()
        if not answer:
            return
        if answer.isdigit() and 1 <= int(answer) <= len(fields):
            ask_fields(cfg, (fields[int(answer) - 1],))


def _generated_queries(cfg: Config) -> list[str]:
    return posts.default_queries(cfg.job_titles, cfg.countries, cfg.remote) if cfg.job_titles else []


def search_step(cfg: Config, full: bool, has_own_queries: bool | None = None) -> None:
    if has_own_queries is None:  # this step runs alone
        has_own_queries = bool(cfg.queries) and cfg.queries != _generated_queries(cfg)
        cfg.job_titles = ask("Job titles you want, separated by commas", cfg.job_titles, _list)
    if not cfg.countries and not cfg.remote:
        cfg.countries, cfg.remote = [cfg.country], True
    if full:
        cfg.countries = ask("Countries to search, separated by commas", cfg.countries, _list, optional=True)
        cfg.remote = confirm("Search for remote jobs too?", cfg.remote) if cfg.countries else True
        cfg.excluded_countries = ask("Countries to leave out", cfg.excluded_countries, _list, optional=True)
        ask_fields(cfg, ("current_salary", "expected_salary"))
    if not has_own_queries:
        cfg.queries = _generated_queries(cfg)[: cfg.max_queries]
    print("LinkedIn searches:")
    for query in cfg.queries:
        print(f"  {query}")
    if full and confirm("Change them?", default=False):
        cfg.queries = _edit_queries(cfg)


def _edit_queries(cfg: Config) -> list[str]:
    print("Enter keeps a search, '-' removes it.")
    kept = [ask("Search", query, optional=True) for query in cfg.queries]
    queries = [query for query in kept if query]
    while len(queries) < cfg.max_queries and (new := ask("Another search", optional=True)):
        queries.append(new)
    if len(queries) == cfg.max_queries:
        print(f"{cfg.max_queries} is the maximum.")
    return queries or _generated_queries(cfg)[: cfg.max_queries]


def gmail_step(cfg: Config) -> None:
    print(GMAIL_HELP)
    while True:
        address = ask("Gmail address", config.load_secrets().get("gmail_address") or cfg.email, _email)
        password = getpass("App password (hidden): ").replace(" ", "")
        try:
            mail.check_login(address, password)
            break
        except UserError as e:
            print(e)
    config.save_secrets(gmail_address=address, gmail_app_password=password)
    try:
        mail.notify(cfg, "test email", "Antar can send email from your account.")
    except (mail.NotSent, mail.DeliveryUnknown) as e:
        raise UserError(f"The test email was not sent: {e}") from e
    print(f"A test email is on its way to {cfg.email}.")


def linkedin_step(cfg: Config) -> None:
    """Sign in, then try one search. Posts it finds are kept for the first run."""
    from antar.tools import Toolbox

    login_linkedin()
    if not (cfg.queries and (config.HOME / "cv.txt").exists()):
        return
    print("Trying one search...")
    box = Toolbox(cfg)
    box.searching = True
    answer = box.search_linkedin([0])
    if box.search_stopped or answer.startswith("Refused"):
        raise UserError("LinkedIn did not allow the test search. Run antar status for the reason.")
    print("\n".join(box.warnings) or "The search works.")


def settings_step(cfg: Config) -> None:
    def number(text: str) -> int:
        if not text.isdigit():
            raise ValueError("Please enter a whole number.")
        return int(text)

    def hours(text: str) -> list[int]:
        match = re.fullmatch(r"(\d{1,2})\s*-\s*(\d{1,2})", text)
        if not match or not int(match[1]) <= int(match[2]) <= 23:
            raise ValueError("Please use the form 8-23.")
        return [int(match[1]), int(match[2])]

    def clock(text: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text):
            raise ValueError("Please use the form 23:30.")
        return text

    cfg.max_emails_per_day = ask("Most emails per day", cfg.max_emails_per_day, number)
    cfg.max_pages = ask("Result pages to read per search", cfg.max_pages, lambda text: max(1, number(text)))
    shown = "-".join(map(str, cfg.active_hours))
    answer = ask("Active hours", shown, hours)
    cfg.active_hours = cfg.active_hours if answer == shown else answer
    cfg.report_time = ask("Time of the daily report", cfg.report_time, clock)
    cfg.headless = confirm("Hide the browser completely? LinkedIn may notice this more easily.", cfg.headless)


def schedule_step(ask_first: bool) -> None:
    if ask_first and not confirm("Search every hour in the background?"):
        schedule.turn_off()
        return
    schedule.turn_on()
    print("Antar now searches every hour while this computer is on.")
