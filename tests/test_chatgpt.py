import base64
import hashlib
import json
import os
import socket
import threading
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from antar import chatgpt, config

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeOpenAIAuth:
    """Plays the browser, the authorization server and the token endpoint."""

    def __init__(self, monkeypatch):
        self.authorize: list[dict] = []
        self.token_requests: list[dict] = []
        self.callback: dict = {}
        self.claims: dict = {}
        self.tokens: dict = {}
        self.token_error: httpx.Response | None = None
        monkeypatch.setattr(chatgpt, "http", httpx.Client(transport=httpx.MockTransport(self.handle)))

    def handle(self, request):
        if str(request.url) == chatgpt.JWKS_URL:
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "k", "alg": "RS256", "use": "sig"}]})
        assert str(request.url) == chatgpt.TOKEN_URL
        self.token_requests.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        if self.token_error:
            return self.token_error
        nonce = self.authorize[-1]["nonce"] if self.authorize else ""
        claims = {"iss": chatgpt.ISSUER, "aud": "oaiapp_1", "sub": "user", "exp": time.time() + 600, "nonce": nonce}
        id_token = jwt.encode({**claims, **self.claims}, KEY, algorithm="RS256", headers={"kid": "k"})
        number = len(self.token_requests)
        return httpx.Response(200, json={
            "access_token": f"access{number}", "refresh_token": f"refresh{number}", "id_token": id_token,
            "expires_in": 3600, "scope": chatgpt.SCOPES, **self.tokens,
        })  # fmt: skip

    def open_url(self, url):
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.authorize.append(query)
        answer = {"code": "the-code", "state": query["state"], "client_id": "oaiapp_1", **self.callback}

        def visit():
            httpx.get(query["redirect_uri"].replace("/auth/callback", "/other"))
            httpx.get(query["redirect_uri"], params={k: v for k, v in answer.items() if v is not None})

        threading.Thread(target=visit, daemon=True).start()

    def sign_in(self):
        chatgpt.sign_in(show=lambda text: None, open_url=self.open_url)


@pytest.fixture
def auth(home, monkeypatch):
    return FakeOpenAIAuth(monkeypatch)


def test_first_sign_in_registers_with_pkce(auth):
    auth.sign_in()
    query, token = auth.authorize[0], auth.token_requests[0]
    assert query["client_id"] == "dynamic_agent_client" and query["agent_name_hint"] == "Antar"
    assert query["redirect_uri"].startswith("http://127.0.0.1:")
    assert query["ext_agent_host_id"].startswith("urn:uuid:")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(token["code_verifier"].encode()).digest()).rstrip(b"=")
    assert query["code_challenge"] == challenge.decode() and query["code_challenge_method"] == "S256"
    assert token["client_id"] == "oaiapp_1" and token["redirect_uri"] == query["redirect_uri"]
    assert chatgpt.access_token() == "access1"


def test_second_sign_in_reuses_client_and_host(auth):
    auth.sign_in()
    auth.callback = {"client_id": None}  # may be omitted when signing in again
    auth.sign_in()
    first, second = auth.authorize
    assert second["client_id"] == "oaiapp_1" and "agent_name_hint" not in second and second["id_token_hint"]
    assert second["ext_agent_host_id"] == first["ext_agent_host_id"]
    assert second["state"] != first["state"] and second["nonce"] != first["nonce"]


def test_busy_port_falls_back_to_a_free_one(auth):
    with socket.socket() as taken:
        if os.name != "nt":
            taken.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            taken.bind(("127.0.0.1", chatgpt.DEFAULT_PORT))
            taken.listen()
        except OSError:
            pass  # something else already uses it, which is the same situation
        auth.sign_in()
    assert urlsplit(auth.authorize[0]["redirect_uri"]).port != chatgpt.DEFAULT_PORT


@pytest.mark.parametrize(
    "part,values,message",
    [
        ("callback", {"state": "wrong"}, "did not match"),
        ("callback", {"error": "access_denied", "code": None}, "access_denied"),
        ("callback", {"client_id": None}, "registering"),
        ("claims", {"nonce": "other"}, "different sign-in"),
        ("claims", {"aud": "someone-else"}, "could not be verified"),
        ("claims", {"exp": 1}, "could not be verified"),
        ("tokens", {"scope": "openid profile email"}, "plan"),
    ],
)
def test_bad_sign_in_is_refused_and_saves_no_token(auth, part, values, message):
    setattr(auth, part, values)
    with pytest.raises(chatgpt.SignInError, match=message):
        auth.sign_in()
    assert "access_token" not in config.load_secrets()["chatgpt"]


def test_expired_access_token_is_refreshed_and_rotated(auth):
    auth.sign_in()
    saved = config.load_secrets()["chatgpt"]
    config.save_secrets(chatgpt={**saved, "expires_at": time.time() + 10})
    assert chatgpt.access_token() == "access2"
    assert auth.token_requests[1]["refresh_token"] == "refresh1"
    saved = config.load_secrets()["chatgpt"]
    assert saved["refresh_token"] == "refresh2" and saved["client_id"] == "oaiapp_1" and saved["host_id"]
    assert chatgpt.access_token() == "access2" and len(auth.token_requests) == 2
    assert chatgpt.access_token(force=True) == "access3"


@pytest.mark.parametrize("error", [{"error": "invalid_grant"}, {"error": {"code": "refresh_token_reused"}}])
def test_revoked_login_needs_a_new_sign_in(auth, error):
    auth.sign_in()
    auth.token_error = httpx.Response(400, json=error)
    with pytest.raises(chatgpt.LoginExpired):
        chatgpt.access_token(force=True)


def test_temporary_refresh_error_keeps_the_login(auth):
    auth.sign_in()
    auth.token_error = httpx.Response(503, text="busy")
    with pytest.raises(RuntimeError, match="HTTP 503"):
        chatgpt.access_token(force=True)
    assert config.load_secrets()["chatgpt"]["refresh_token"] == "refresh1"


def test_not_signed_in(home):
    with pytest.raises(chatgpt.LoginExpired):
        chatgpt.access_token()


def test_only_listed_models(home, monkeypatch):
    models = {"models": [{"slug": "a", "visibility": "list"}, {"slug": "b", "visibility": "hide"}]}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=models))
    monkeypatch.setattr(chatgpt, "http", httpx.Client(transport=transport))
    monkeypatch.setattr(chatgpt, "access_token", lambda: "t")
    assert chatgpt.list_models() == ["a"]


def test_api_key_lists_only_chat_models_and_replaces_the_plan_tokens(auth, monkeypatch):
    auth.sign_in()
    models = {"data": [{"id": i} for i in ("gpt-5", "gpt-5-mini", "gpt-4o-realtime", "gpt-image-1", "whisper-1", "o3")]}
    seen = []

    def handle(request):
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json=models)

    monkeypatch.setattr(chatgpt, "http", httpx.Client(transport=httpx.MockTransport(handle)))
    chatgpt.save_key("sk-good")
    saved = config.load_secrets()
    assert saved["openai_api_key"] == "sk-good" and not chatgpt.is_oauth()
    assert "refresh_token" not in saved["chatgpt"] and saved["chatgpt"]["client_id"] == "oaiapp_1"
    assert chatgpt.list_models() == ["gpt-5-mini", "gpt-5"]
    assert seen == ["Bearer sk-good"] * 2


def test_refused_key_is_not_saved(home, monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(401, json={"error": {"code": "invalid_api_key"}}))
    monkeypatch.setattr(chatgpt, "http", httpx.Client(transport=transport))
    with pytest.raises(httpx.HTTPStatusError):
        chatgpt.save_key("sk-bad")
    assert config.load_secrets() == {}


def test_plan_sign_in_after_a_key_drops_the_key(auth):
    config.save_secrets(openai_api_key="sk-old")
    auth.sign_in()
    assert chatgpt.is_oauth() and config.load_secrets()["openai_api_key"] == ""
