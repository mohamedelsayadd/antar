"""Claude through a Claude Pro/Max subscription (OAuth) or an Anthropic API key."""

import base64
import hashlib
import logging
import secrets
import time
import webbrowser
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

import httpx
from langchain_anthropic import ChatAnthropic

from antar import config
from antar.chatgpt import LoginExpired, SignInError

API_URL = "https://api.anthropic.com"
AUTHORIZE_URL = "https://claude.ai/oauth/authorize"
TOKEN_URLS = (
    "https://platform.claude.com/v1/oauth/token",
    "https://console.anthropic.com/v1/oauth/token",
)
REDIRECT_URI = "https://console.anthropic.com/oauth/code/callback"
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"
SCOPES = "org:create_api_key user:profile user:inference"
TOKEN_USER_AGENT = "axios/1.7.9"  # Anthropic 429s claude-code/ or browser UAs on the token endpoint
OAUTH_BETAS = ("claude-code-20250219", "oauth-2025-04-20")
OAUTH_USER_AGENT = "claude-code/2.1.74 (external, cli)"
CLAUDE_CODE_SYSTEM = "You are Claude Code, Anthropic's official CLI for Claude."
DEAD_GRANTS = frozenset({"invalid_grant", "invalid_token", "refresh_token_reused"})

logger = logging.getLogger(__name__)
http = httpx.Client(timeout=30)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def is_oauth() -> bool:
    return bool(config.load_secrets().get("claude"))


def authorize_url() -> tuple[str, str, str]:
    """Return (url, pkce_verifier, state) for the Claude OAuth PKCE flow."""
    verifier = _b64(secrets.token_bytes(32))
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    state = secrets.token_urlsafe(32)
    params = {
        "code": "true",
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(params)}", verifier, state


def _error_code(response: httpx.Response) -> str:
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    code = error.get("code") if isinstance(error, dict) else error
    return str(code or f"HTTP {response.status_code}")


def _post_token(*, what: str, json: dict[str, Any] | None = None, data: dict[str, Any] | None = None) -> dict[str, Any]:
    last_code = "network error"
    for url in TOKEN_URLS:
        try:
            response = http.post(url, json=json, data=data, headers={"User-Agent": TOKEN_USER_AGENT})
        except httpx.HTTPError as e:
            last_code = type(e).__name__
            continue
        if response.status_code == 200:
            return response.json()
        last_code = _error_code(response)
        if response.status_code in (400, 401) and last_code in DEAD_GRANTS:
            if what == "refresh":
                raise LoginExpired(f"Claude sign-in expired ({last_code})")
            raise SignInError(f"Claude sign-in failed ({last_code}). Please try again.")
    if what == "refresh":
        raise RuntimeError(f"Could not refresh the Claude sign-in ({last_code})")
    raise SignInError(f"Claude sign-in failed ({last_code}). Please try again.")


def _save_tokens(tokens: dict[str, Any], fallback_refresh: str = "") -> None:
    saved = {
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token") or fallback_refresh,
        "expires_at": time.time() + tokens.get("expires_in", 3600),
    }
    updates: dict[str, Any] = {"claude": saved}
    if config.load_secrets().get("anthropic_api_key"):
        updates["anthropic_api_key"] = ""
    config.save_secrets(**updates)


def sign_in(
    show: Callable[[str], None] = print,
    open_url: Callable[[str], object] = webbrowser.open,
    ask: Callable[[str], str] = input,
) -> None:
    url, verifier, state = authorize_url()
    show(f"Continue in your browser. If it did not open, use this link:\n{url}")
    open_url(url)
    finish_sign_in(ask("After authorizing, paste the code here: "), verifier, state)


def finish_sign_in(pasted: str, verifier: str, state: str) -> None:
    """Exchange the code that the user copied from the Claude page."""
    code, _, received_state = pasted.strip().partition("#")
    if not code or not received_state or not secrets.compare_digest(received_state, state):
        raise SignInError("The authorization code did not match this sign-in. Please try again.")
    tokens = _post_token(
        what="sign-in",
        json={
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": code,
            "state": received_state,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
        },
    )
    if not tokens.get("access_token"):
        raise SignInError("Claude sign-in returned no access token. Please try again.")
    _save_tokens(tokens)


def access_token(force: bool = False) -> str:
    """A valid OAuth access token, refreshed when needed. Callers hold the process lock."""
    saved = config.load_secrets().get("claude", {})
    if not saved.get("refresh_token"):
        raise LoginExpired("Not signed in to Claude")
    if not force and saved.get("expires_at", 0) - time.time() > 300:
        return saved["access_token"]
    tokens = _post_token(
        what="refresh",
        data={"grant_type": "refresh_token", "client_id": CLIENT_ID, "refresh_token": saved["refresh_token"]},
    )
    if not tokens.get("access_token"):
        raise RuntimeError("Could not refresh the Claude sign-in (missing access_token)")
    _save_tokens(tokens, fallback_refresh=saved["refresh_token"])
    logger.info("Claude token refreshed")
    return tokens["access_token"]


def list_models(api_key: str = "") -> list[str]:
    if not api_key and is_oauth():
        headers = {
            "Authorization": f"Bearer {access_token()}",
            "anthropic-version": "2023-06-01",
            "anthropic-beta": ",".join(OAUTH_BETAS),
            "User-Agent": OAUTH_USER_AGENT,
            "x-app": "cli",
        }
    else:
        key = api_key or config.load_secrets().get("anthropic_api_key", "")
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    response = http.get(f"{API_URL}/v1/models", params={"limit": 100}, headers=headers)
    response.raise_for_status()
    return [m["id"] for m in response.json()["data"]]


def save_key(api_key: str) -> None:
    """Check the key with Anthropic, then store it."""
    list_models(api_key)
    updates: dict[str, Any] = {"anthropic_api_key": api_key}
    if "claude" in config.load_secrets():
        updates["claude"] = {}
    config.save_secrets(**updates)


class OAuthClaude(ChatAnthropic):
    """ChatAnthropic adapted to Claude Pro/Max subscription OAuth."""

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        system = payload.get("system")
        blocks = [{"type": "text", "text": system}] if isinstance(system, str) and system else list(system or [])
        payload["system"] = [{"type": "text", "text": CLAUDE_CODE_SYSTEM}, *blocks]
        return payload


def chat_model(model: str, **options: Any) -> ChatAnthropic:
    if is_oauth():
        headers = {"User-Agent": OAUTH_USER_AGENT, "x-app": "cli", **options.pop("default_headers", {})}
        return OAuthClaude(
            model=model, api_key="", auth_token=access_token(), base_url=API_URL, betas=list(OAUTH_BETAS),
            default_headers=headers, max_tokens=16_000, max_retries=0, timeout=120, **options,
        )  # fmt: skip
    return ChatAnthropic(
        model=model, api_key=config.load_secrets().get("anthropic_api_key", ""), base_url=API_URL,
        max_tokens=16_000, max_retries=0, timeout=120, **options,
    )  # fmt: skip
