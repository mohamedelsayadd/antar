import base64
import hashlib
import json
import os
import time
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import httpx
import httpx2
import pytest
from fakes import FakeAnthropic, call
from langchain_core.tools import tool

from antar import agent, claude, config, db, job


@tool
def record_decisions(decisions: list[str]) -> str:
    "Record."
    return "saved"


class FakeAnthropicAuth:
    """Plays the browser and Anthropic's OAuth token endpoint."""

    def __init__(self, monkeypatch):
        self.authorize: list[tuple[str, dict[str, str]]] = []
        self.token_requests: list[tuple[str, httpx.Headers, dict]] = []
        self.pasted: str | None = None
        self.token_responses: list[httpx.Response] = []
        monkeypatch.setattr(claude, "http", httpx.Client(transport=httpx.MockTransport(self.handle)))

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            assert request.headers["authorization"].startswith("Bearer ")
            assert "x-api-key" not in request.headers
            assert "oauth-2025-04-20" in request.headers["anthropic-beta"]
            assert request.headers["user-agent"].startswith("claude-code/")
            assert request.headers["x-app"] == "cli"
            return httpx.Response(200, json={"data": [{"id": "claude-sonnet-4-6"}, {"id": "claude-haiku-4-5"}]})
        assert str(request.url) in claude.TOKEN_URLS
        if request.headers.get("content-type", "").startswith("application/json"):
            body = json.loads(request.content)
        else:
            body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.token_requests.append((str(request.url), request.headers, body))
        if self.token_responses:
            return self.token_responses.pop(0)
        number = len(self.token_requests)
        return httpx.Response(
            200,
            json={"access_token": f"oat-access{number}", "refresh_token": f"oat-refresh{number}", "expires_in": 3600},
        )

    def sign_in(self) -> None:
        def open_url(url: str) -> None:
            parsed = urlsplit(url)
            self.authorize.append((f"{parsed.scheme}://{parsed.netloc}{parsed.path}", {
                k: v[0] for k, v in parse_qs(parsed.query).items()
            }))

        def ask(_prompt: str) -> str:
            if self.pasted is not None:
                return self.pasted
            return f"auth-code#{self.authorize[-1][1]['state']}"

        claude.sign_in(show=lambda _text: None, open_url=open_url, ask=ask)


@pytest.fixture
def models(monkeypatch):
    def handle(request):
        assert request.url.host == "api.anthropic.com"
        if request.headers["x-api-key"] != "good":
            return httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})
        return httpx.Response(200, json={"data": [{"id": "claude-a"}, {"id": "claude-b"}]})

    monkeypatch.setattr(claude, "http", httpx.Client(transport=httpx.MockTransport(handle)))


@pytest.fixture
def oauth(home, monkeypatch):
    return FakeAnthropicAuth(monkeypatch)


def test_key_is_checked_before_it_is_saved(home, models):
    with pytest.raises(httpx.HTTPStatusError):
        claude.save_key("bad")
    assert config.load_secrets() == {}
    claude.save_key("good")
    assert claude.list_models() == ["claude-a", "claude-b"]


@pytest.mark.parametrize("model", ["claude-test", "claude-haiku-4-5", "claude-sonnet-4-6"])
def test_agent_run_with_claude(cfg, monkeypatch, model):
    config.save_secrets(anthropic_api_key="good")
    cfg.llm_provider, cfg.llm_model = "claude", model
    fake = FakeAnthropic([call("record_decisions", decisions=["a"])], "done")
    original = claude.chat_model
    monkeypatch.setattr(claude, "chat_model", lambda m: original(m, http_client=fake.client()))
    tokens = Counter()
    agent.run_agent(cfg, [record_decisions], "hello", lambda: False, tokens)
    assert tokens == {"input": 200, "output": 20}
    assert [t["name"] for t in fake.requests[0]["tools"]] == ["record_decisions"]
    assert fake.headers[0]["authorization"] == "Bearer good"
    assert fake.requests[1]["messages"][-1]["content"][0]["type"] == "tool_result"


def test_claude_failures(cfg, monkeypatch):
    config.save_secrets(anthropic_api_key="bad")
    cfg.llm_provider = "claude"
    answers = {
        "expired": httpx2.Response(401, json={"error": {"type": "authentication_error", "message": "invalid"}}),
        "limit": httpx2.Response(
            400, json={"error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}}
        ),
        "other": httpx2.Response(529, json={"error": {"type": "overloaded_error", "message": "busy"}}),
    }
    original = claude.chat_model
    for kind, answer in answers.items():
        fake = FakeAnthropic(answer)
        monkeypatch.setattr(claude, "chat_model", lambda m, f=fake: original(m, http_client=f.client()))
        with pytest.raises(Exception) as error:
            agent.ask(cfg, "s", "u")
        assert agent.failure_kind(error.value) == kind


def test_oauth_sign_in_pkce_and_exchange(oauth):
    oauth.sign_in()
    base, query = oauth.authorize[0]
    url, headers, body = oauth.token_requests[0]
    assert base == claude.AUTHORIZE_URL
    assert query["client_id"] == claude.CLIENT_ID and query["scope"] == claude.SCOPES
    assert query["redirect_uri"] == claude.REDIRECT_URI and query["response_type"] == "code" and query["code"] == "true"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert query["code_challenge_method"] == "S256" and query["code_challenge"] == challenge
    assert url == claude.TOKEN_URLS[0] and headers["user-agent"] == claude.TOKEN_USER_AGENT
    assert body["grant_type"] == "authorization_code" and body["code"] == "auth-code"
    assert body["state"] == query["state"] and body["redirect_uri"] == claude.REDIRECT_URI
    assert claude.is_oauth() and claude.access_token() == "oat-access1"
    if os.name != "nt":  # POSIX permissions
        assert ((config.HOME / "secrets.json").stat().st_mode & 0o777) == 0o600
    assert claude.list_models() == ["claude-sonnet-4-6", "claude-haiku-4-5"]


@pytest.mark.parametrize("pasted", ["", "code-only", "#state-only", "auth-code#wrong-state"])
def test_oauth_bad_code_or_state_mismatch_rejected(oauth, pasted):
    oauth.pasted = pasted
    with pytest.raises(claude.SignInError):
        oauth.sign_in()
    assert oauth.token_requests == [] and config.load_secrets() == {}


def test_oauth_refresh_rotates_token_and_falls_back_url(oauth):
    oauth.sign_in()
    saved = config.load_secrets()["claude"]
    config.save_secrets(claude={**saved, "expires_at": time.time() + 10})
    oauth.token_responses = [
        httpx.Response(404, json={"error": "not_found"}),
        httpx.Response(200, json={"access_token": "oat-access2", "refresh_token": "oat-refresh2", "expires_in": 3600}),
    ]
    assert claude.access_token() == "oat-access2"
    assert [req[0] for req in oauth.token_requests[1:]] == list(claude.TOKEN_URLS)
    for _url, headers, body in oauth.token_requests[1:]:
        assert headers["user-agent"] == claude.TOKEN_USER_AGENT
        assert body == {"grant_type": "refresh_token", "client_id": claude.CLIENT_ID, "refresh_token": "oat-refresh1"}
    assert config.load_secrets()["claude"]["refresh_token"] == "oat-refresh2"
    assert claude.access_token() == "oat-access2" and len(oauth.token_requests) == 3
    assert claude.access_token(force=True) == "oat-access4"


@pytest.mark.parametrize(
    "status,error",
    [
        (400, {"error": "invalid_grant"}),
        (401, {"error": "invalid_token"}),
        (400, {"error": {"code": "refresh_token_reused"}}),
    ],
)
def test_oauth_dead_grant_maps_to_expired_state(oauth, cfg, site, use_smtp, status, error):
    use_smtp()
    oauth.sign_in()
    cfg.llm_provider, cfg.llm_model = "claude", "claude-sonnet-4-6"
    config.save_secrets(claude={**config.load_secrets()["claude"], "expires_at": time.time() - 10})
    oauth.token_responses = [httpx.Response(status, json=error)]
    before = len(oauth.token_requests)
    with pytest.raises(claude.LoginExpired) as exc:
        claude.access_token()
    assert agent.failure_kind(exc.value) == "expired"
    assert len(oauth.token_requests) == before + 1  # dead grant is not replayed to fallback URL

    oauth.token_responses = [httpx.Response(status, json=error)]
    job.run(cfg)
    with db.connect() as conn:
        assert db.get_state(conn, "llm") == "expired"
    with pytest.raises(config.UserError):
        job.run(cfg)


def test_oauth_temporary_refresh_error_keeps_tokens(oauth):
    oauth.sign_in()
    oauth.token_responses = [httpx.Response(503, text="busy"), httpx.Response(503, text="busy")]
    with pytest.raises(RuntimeError, match="HTTP 503"):
        claude.access_token(force=True)
    assert config.load_secrets()["claude"]["refresh_token"] == "oat-refresh1"


def test_oauth_chat_model_headers_and_system_block(cfg, oauth, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-must-not-leak")
    oauth.sign_in()
    cfg.llm_provider, cfg.llm_model = "claude", "claude-sonnet-4-6"
    fake = FakeAnthropic("OK", [call("record_decisions", decisions=["a"])], "done")
    original = claude.chat_model
    monkeypatch.setattr(claude, "chat_model", lambda m: original(m, http_client=fake.client()))

    assert agent.ask(cfg, "Reply with OK.", "Hi") == "OK"
    tokens = Counter()
    agent.run_agent(cfg, [record_decisions], "hello", lambda: False, tokens)

    for headers, req in zip(fake.headers, fake.requests, strict=True):
        assert headers["authorization"] == "Bearer oat-access1"
        assert "x-api-key" not in headers
        assert headers["user-agent"] == claude.OAUTH_USER_AGENT
        assert headers["x-app"] == "cli"
        betas = {b.strip() for b in headers["anthropic-beta"].split(",")}
        assert set(claude.OAUTH_BETAS).issubset(betas)
        assert isinstance(req["system"], list)
        assert req["system"][0] == {"type": "text", "text": claude.CLAUDE_CODE_SYSTEM}
    assert fake.requests[0]["system"][1] == {"type": "text", "text": "Reply with OK."}
    assert len(fake.requests[1]["system"]) >= 2


def test_switching_between_oauth_and_api_key(oauth, monkeypatch):
    oauth.sign_in()
    assert claude.is_oauth()
    monkeypatch.setattr(
        claude, "http", httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": []})))
    )
    claude.save_key("sk-ant-api-123")
    assert not claude.is_oauth() and config.load_secrets()["anthropic_api_key"] == "sk-ant-api-123"
    monkeypatch.setattr(claude, "http", httpx.Client(transport=httpx.MockTransport(oauth.handle)))
    oauth.sign_in()
    assert claude.is_oauth() and config.load_secrets()["anthropic_api_key"] == ""
