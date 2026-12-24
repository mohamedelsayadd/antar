"""Questions asked in the terminal."""

from getpass import getpass

import httpx

from antar import config, db
from antar.config import Config, UserError

CLAUDE_KEY_HELP = (
    "Claude uses an Anthropic API key from https://platform.claude.com/settings/keys\n"
    "It is billed per token, separately from any Claude Pro or Max subscription."
)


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
    print("A browser window opens now. Sign in to LinkedIn there. Antar never sees or stores your password.")
    linkedin.sign_in()
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "ok")
    print("LinkedIn is connected.")
