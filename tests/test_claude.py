from collections import Counter

import httpx
import httpx2
import pytest
from fakes import FakeAnthropic, call
from langchain_core.tools import tool

from antar import agent, claude, config


@tool
def record_decisions(decisions: list[str]) -> str:
    "Record."
    return "saved"


@pytest.fixture
def models(monkeypatch):
    def handle(request):
        assert request.url.host == "api.anthropic.com"
        if request.headers["x-api-key"] != "good":
            return httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})
        return httpx.Response(200, json={"data": [{"id": "claude-a"}, {"id": "claude-b"}]})

    monkeypatch.setattr(claude, "http", httpx.Client(transport=httpx.MockTransport(handle)))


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
