"""ChatGPT through the user's plan (Sign in with ChatGPT) or an OpenAI API key.

Plan flow: https://developers.openai.com/siwc/token-sharing-open-source
"""

import base64
import hashlib
import logging
import os
import re
import secrets
import time
import uuid
import webbrowser
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt
from langchain_openai import ChatOpenAI

from antar import config

ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = f"{ISSUER}/api/accounts/authorize"
TOKEN_URL = f"{ISSUER}/api/accounts/oauth/token"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
API_URL = "https://api.openai.com/v1"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
CHAT_MODEL = re.compile(r"gpt-\d[\w.-]*")
NOT_CHAT = ("audio", "realtime", "transcribe", "tts", "image", "search")
CALLBACK_PATH = "/auth/callback"
DEFAULT_PORT = 1455
SIGN_IN_TIMEOUT = 300
SIGN_IN_AGAIN = {
    "invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
    "refresh_token_invalidated", "refresh_token_reused",
}  # fmt: skip

logger = logging.getLogger(__name__)
http = httpx.Client(timeout=30)


class SignInError(config.UserError):
    """Sign-in did not finish."""

    code = "sign_in_failed"


class LoginExpired(config.UserError):
    """The saved login no longer works; the user must sign in again."""

    code = "login_expired"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _callback_server() -> tuple[HTTPServer, dict[str, str]]:
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlsplit(self.path)
            if url.path != CALLBACK_PATH:
                self.send_error(404)
                return
            result.update({key: values[0] for key, values in parse_qs(url.query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Antar received the sign-in. You can close this tab.")

        def log_message(self, *args: object) -> None:
            """The default handler would print the authorization code."""

    class Server(HTTPServer):
        allow_reuse_address = os.name != "nt"  # on Windows it would share a port that is in use

    try:
        server = Server(("127.0.0.1", DEFAULT_PORT), Handler)
    except OSError:
        server = Server(("127.0.0.1", 0), Handler)
    server.timeout = 1
    return server, result


def sign_in(show: Callable[[str], None] = print, open_url: Callable[[str], object] = webbrowser.open) -> None:
    saved = config.load_secrets().get("chatgpt", {})
    if "host_id" not in saved:
        saved["host_id"] = f"urn:uuid:{uuid.uuid4()}"
        config.save_secrets(chatgpt=saved)
    verifier, state, nonce = (secrets.token_urlsafe(48) for _ in range(3))
    server, result = _callback_server()
    try:
        redirect_uri = f"http://127.0.0.1:{server.server_port}{CALLBACK_PATH}"
        params = {
            "client_id": saved.get("client_id", "dynamic_agent_client"),
            "ext_agent_host_id": saved["host_id"],
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "resource": API_URL,
            "state": state,
            "nonce": nonce,
            "code_challenge_method": "S256",
            "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        }
        if "client_id" not in saved:
            params["agent_name_hint"] = "Antar"
        elif "id_token" in saved:
            params["id_token_hint"] = saved["id_token"]
        url = f"{AUTHORIZE_URL}?{urlencode(params)}"
        show(f"Continue in your browser. If it did not open, use this link:\n{url}")
        open_url(url)
        deadline = time.monotonic() + SIGN_IN_TIMEOUT
        while not result:
            if time.monotonic() > deadline:
                raise SignInError("Sign-in timed out. Please try again.", "sign_in_timeout")
            server.handle_request()
    finally:
        server.server_close()

    if not secrets.compare_digest(result.get("state", ""), state):
        raise SignInError("The sign-in answer did not match this request. Please try again.")
    if "error" in result:
        raise SignInError(f"ChatGPT sign-in was not approved ({result['error']}).")
    client_id = result.get("client_id") or saved.get("client_id")
    if not client_id or "code" not in result:
        raise SignInError("ChatGPT did not finish registering Antar. Please try again.")
    response = http.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": result["code"],
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "resource": API_URL,
        },
    )
    if response.status_code != 200:
        raise SignInError(f"ChatGPT sign-in failed ({_error_code(response)}). Please try again.")
    tokens = response.json()
    _check_id_token(tokens.get("id_token", ""), client_id, nonce)
    if PLAN_SCOPE not in tokens.get("scope", "").split():
        raise SignInError("Antar was not allowed to use your ChatGPT plan. Sign in again and approve plan usage.")
    _save_tokens({**saved, "client_id": client_id}, tokens)


def _check_id_token(id_token: str, client_id: str, nonce: str) -> None:
    try:
        keys = jwt.PyJWKSet.from_dict(http.get(JWKS_URL).raise_for_status().json())
        key = keys[jwt.get_unverified_header(id_token)["kid"]]
        claims = jwt.decode(
            id_token, key, algorithms=["RS256"], audience=client_id, issuer=ISSUER, leeway=60,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )  # fmt: skip
    except (jwt.PyJWTError, KeyError) as e:
        raise SignInError("ChatGPT returned an identity that could not be verified.") from e
    if claims.get("nonce") != nonce:
        raise SignInError("ChatGPT returned an identity for a different sign-in.")


TOKENS = ("access_token", "refresh_token", "id_token")


def _save_tokens(saved: dict, tokens: dict) -> None:
    kept = {key: tokens[key] for key in TOKENS if tokens.get(key)}
    updates: dict[str, Any] = {"chatgpt": {**saved, **kept, "expires_at": time.time() + tokens["expires_in"]}}
    if config.load_secrets().get("openai_api_key"):
        updates["openai_api_key"] = ""
    config.save_secrets(**updates)


def _api_key() -> str:
    return config.load_secrets().get("openai_api_key", "")


def is_oauth() -> bool:
    return not _api_key()


def _error_code(response: httpx.Response) -> str:
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    code = error.get("code") if isinstance(error, dict) else error
    return str(code or f"HTTP {response.status_code}")


def access_token(force: bool = False) -> str:
    """A valid access token, refreshed when needed. Callers hold the process lock."""
    saved = config.load_secrets().get("chatgpt", {})
    if not saved.get("refresh_token"):
        raise LoginExpired("Not signed in to ChatGPT")
    if not force and saved["expires_at"] - time.time() > 300:
        return saved["access_token"]
    response = http.post(
        TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "client_id": saved["client_id"],
            "refresh_token": saved["refresh_token"],
            "resource": API_URL,
        },
    )
    if response.status_code != 200:
        code = _error_code(response)
        if code in SIGN_IN_AGAIN:
            raise LoginExpired(f"ChatGPT sign-in expired ({code})")
        raise RuntimeError(f"Could not refresh the ChatGPT sign-in ({code})")
    tokens = response.json()
    _save_tokens(saved, tokens)
    logger.info("ChatGPT token refreshed")
    return tokens["access_token"]


def list_models(api_key: str = "") -> list[str]:
    key = api_key or _api_key()
    response = http.get(f"{API_URL}/models", headers={"Authorization": f"Bearer {key or access_token()}"})
    response.raise_for_status()
    if key:  # the API lists every model; only GPT chat models can run the agent
        found = [m["id"] for m in response.json()["data"] if CHAT_MODEL.fullmatch(m["id"])]
        return sorted((m for m in found if not any(word in m for word in NOT_CHAT)), reverse=True)
    return [m["slug"] for m in response.json()["models"] if m.get("visibility") == "list"]


def save_key(api_key: str) -> None:
    """Check the key with OpenAI, then store it. The plan's registration is kept for a later sign-in."""
    list_models(api_key)
    saved = config.load_secrets().get("chatgpt", {})
    config.save_secrets(openai_api_key=api_key, chatgpt={k: v for k, v in saved.items() if k not in TOKENS})


class SiwcChat(ChatOpenAI):
    """ChatOpenAI adapted to the rules for ChatGPT plan usage."""

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        for item in payload["input"]:
            if item.get("role") == "system":  # rejected by the endpoint
                item["role"] = "developer"
        return payload

    def _stream(self, *args: Any, **kwargs: Any) -> Iterator[Any]:
        """LangChain accepts a cut-off stream as a full answer; half an email must never be sent."""
        completed = False
        for chunk in super()._stream(*args, **kwargs):
            completed = completed or chunk.message.response_metadata.get("status") == "completed"
            yield chunk
        if not completed:
            raise RuntimeError("The model's answer was incomplete")


def chat_model(model: str, **options: Any) -> SiwcChat:
    return SiwcChat(
        model=model, api_key=_api_key() or access_token, base_url=API_URL, use_responses_api=True, store=False,
        streaming=True, max_retries=0, timeout=120, **options,
    )  # fmt: skip
