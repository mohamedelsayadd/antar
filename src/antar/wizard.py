"""The setup wizard and the logins."""

import re
from collections.abc import Callable
from getpass import getpass
from pathlib import Path

from antar import config, db, schedule, steps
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
CHATGPT_PLAN = "ChatGPT plan — sign in"
OPENAI_API_KEY = "OpenAI API key"
OPENAI_KEY_HELP = (
    "OpenAI API keys come from https://platform.openai.com/api-keys\n"
    "It is billed per token, separately from any ChatGPT plan."
)
RISKS = """Before you start:
- Automation breaks LinkedIn's terms of service. LinkedIn may restrict or close your account.
- An AI writes the application emails that leave from your Gmail. It can make mistakes. New installs ask you
  before sending (antar ui); if you turn that off, emails leave WITHOUT asking you first.
- Your profile, CV text and the posts found are sent to the LLM provider you choose.
- Your CV file is attached to applications as it is, unless you let the AI tailor it to each job (off by default)."""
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


# Questions


def _list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _shown(value: object) -> str:
    return ", ".join(value) if isinstance(value, list) else "" if value is None else f"{value}"


def ask(question: str, current: object = "", check: Callable = str, optional: bool = False) -> object:
    """Enter keeps the current value; '-' clears an optional one."""
    shown = _shown(current)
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
        setattr(cfg, field, ask(LABELS[field], getattr(cfg, field), steps.CHECKS.get(field, str), optional))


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
    from antar import chatgpt, claude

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
            steps.save_key("claude", key)
    elif choose("How should Antar connect to ChatGPT?", [CHATGPT_PLAN, OPENAI_API_KEY], CHATGPT_PLAN) == CHATGPT_PLAN:
        chatgpt.sign_in()
    else:
        print(OPENAI_KEY_HELP)
        steps.save_key("chatgpt", getpass("OpenAI API key (hidden): ").strip())
    models, default = steps.models(cfg, provider)
    model = choose("Which model should Antar use?", models, default) if choose_model else default
    steps.use_model(cfg, provider, model)
    print(f"Connected. Using {model}.")


def login_linkedin() -> None:
    steps.connect_linkedin(
        before_sign_in=lambda: print(
            "A browser window opens now. Sign in to LinkedIn there and finish any check it shows"
            " (captcha, code, confirm it is you). Antar never sees or stores your password."
        )
    )
    print("LinkedIn is connected.")


# Setup


def setup(cfg: Config, step: str | None) -> None:
    """All steps, or one. Each step is saved, so an interrupted setup can continue."""
    is_new = bool(config.problems(cfg))
    accept_risks(cfg)
    if step:
        {
            "profile": lambda: profile_step(cfg),
            "cv": lambda: cv_step(cfg),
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
    with db.connect() as conn:
        llm_works = db.get_state(conn, "llm") == "ok"
        linkedin_works = db.get_state(conn, "linkedin") == "ok"
    if not (llm_works and confirm(f"Keep using {cfg.llm_provider} ({cfg.llm_model})?")):
        login_llm(cfg, choose_provider(cfg), choose_model=full)
    has_cv = (config.HOME / "cv.txt").exists()
    keeps_cv = has_cv and confirm("Keep the CV you gave before?")
    if not keeps_cv:
        read_cv()
    old_country, has_own_queries = cfg.country, steps.has_own_queries(cfg)
    if is_new and (not keeps_cv or cfg.years_experience is None):
        prefill_step(cfg)
    ask_fields(cfg, REQUIRED_FIELDS)
    if cfg.countries == [old_country]:
        cfg.countries = [cfg.country]
    cfg.job_titles = ask("Job titles you want, separated by commas", cfg.job_titles, _list)
    config.save(cfg)
    details_step(cfg, full)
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
    if cfg.ask_before_applying:
        print("\nAntar asks before it applies. Read and approve the emails with: antar ui")
    print("\nAntar is ready. Try it now with: antar run")


def accept_risks(cfg: Config) -> None:
    if cfg.accepted_risks:
        return
    print(RISKS)
    if input("Type yes to accept these risks: ").strip().lower() != "yes":
        raise UserError("Setup stopped. Nothing was changed.")
    cfg.accepted_risks = True


def choose_provider(cfg: Config) -> str:
    names = {"ChatGPT (plan or OpenAI API key)": "chatgpt", "Claude (subscription or API key)": "claude"}
    current = next(name for name, provider in names.items() if provider == cfg.llm_provider)
    return names[choose("Which AI should Antar use?", list(names), current)]


def profile_step(cfg: Config) -> None:
    ask_fields(cfg, tuple(LABELS))


def read_cv() -> None:
    def save(answer: str) -> None:
        path = Path(answer.strip("'\"")).expanduser()
        try:
            data = path.read_bytes()
        except OSError:
            raise ValueError(f"Cannot read {path}.") from None
        steps.save_cv(data)

    ask("Path of your CV (PDF)", check=save)


def cv_step(cfg: Config) -> None:
    """Only replaces the file: the profile is filled from the CV once, during the first setup."""
    read_cv()
    _warn_private({})


def prefill_step(cfg: Config) -> None:
    """Fill the empty fields from the CV. The questions that follow show these values, so Enter accepts them."""
    from antar import prefill

    found = _read_with_ai(cfg)
    if found is None and confirm("Try again?"):
        found = _read_with_ai(cfg)
    if found is None:
        print("Please type your details instead.")
        found = {}
    if filled := prefill.fill(cfg, found):
        print("Filled from your CV:")
        for field, value in filled.items():
            print(f"  {LABELS.get(field, 'Job titles')}: {_shown(value)}")
    _warn_private(found)


def _read_with_ai(cfg: Config) -> dict | None:
    from antar import prefill

    print("Reading your CV...")
    try:
        return prefill.extract(cfg, _cv_text())
    except Exception as e:  # the profile can be typed instead
        reason = e if isinstance(e, UserError) else steps.llm_problem(e)[1]
        print(f"The CV could not be read automatically: {reason}")
        return None


def _cv_text() -> str:
    return (config.HOME / "cv.txt").read_text(encoding="utf-8")


def _warn_private(found: dict) -> None:
    if private := steps.private_in_cv(found, _cv_text()):
        names = ", ".join(field.replace("_", " ") for field in private)
        print(
            f"Note: your CV seems to show: {names}. Every employer will see it, because the file is attached "
            "unchanged. To replace it, run: antar setup cv"
        )


def details_step(cfg: Config, full: bool) -> None:
    from antar import prefill

    if full:
        ask_fields(cfg, prefill.DETAILS)
        return
    _review(cfg, [field for field in prefill.DETAILS if getattr(cfg, field) not in ("", None)])
    if cfg.years_experience is None:
        ask_fields(cfg, ("years_experience",))


def _review(cfg: Config, fields: list[str]) -> None:
    while fields:
        print("Your details:")
        for number, field in enumerate(fields, 1):
            note = "  (estimated, please check)" if field == "years_experience" else ""
            print(f"  {number}. {LABELS[field]}: {getattr(cfg, field)}{note}")
        answer = input("Press Enter if this is right, or type the number of a line to correct: ").strip()
        if not answer:
            return
        if answer.isdigit() and 1 <= int(answer) <= len(fields):
            ask_fields(cfg, (fields[int(answer) - 1],))


def search_step(cfg: Config, full: bool, has_own_queries: bool | None = None) -> None:
    if has_own_queries is None:  # this step runs alone
        has_own_queries = steps.has_own_queries(cfg)
        cfg.job_titles = ask("Job titles you want, separated by commas", cfg.job_titles, _list)
    steps.default_places(cfg)
    if full:
        cfg.countries = ask("Countries to search, separated by commas", cfg.countries, _list, optional=True)
        cfg.remote = confirm("Search for remote jobs too?", cfg.remote) if cfg.countries else True
        cfg.excluded_countries = ask("Countries to leave out", cfg.excluded_countries, _list, optional=True)
        ask_fields(cfg, ("current_salary", "expected_salary"))
    if not has_own_queries:
        cfg.queries = steps.generated_queries(cfg)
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
    return queries or steps.generated_queries(cfg)


def gmail_step(cfg: Config) -> None:
    print(GMAIL_HELP)
    while True:
        address = ask("Gmail address", config.load_secrets().get("gmail_address") or cfg.email, steps.check_email)
        password = getpass("App password (hidden): ").replace(" ", "")
        try:
            steps.save_gmail(address, password)
            break
        except UserError as e:
            print(e)
    steps.send_test_email(cfg)
    print(f"A test email is on its way to {cfg.email}.")


def linkedin_step(cfg: Config) -> None:
    """Sign in, then try one search. Posts it finds are kept for the first run."""
    login_linkedin()
    if not steps.can_test_search(cfg):
        return
    print("Trying one search...")
    print("\n".join(steps.test_search(cfg)) or "The search works.")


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
    cfg.tailor_cv = confirm("Let the AI tailor your CV to each job? The design of your CV is not kept.", cfg.tailor_cv)


def schedule_step(ask_first: bool) -> None:
    if ask_first and not confirm("Search every hour in the background?"):
        schedule.turn_off()
        return
    schedule.turn_on()
    print("Antar now searches every hour while this computer is on.")
