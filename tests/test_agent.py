import json
import os
import socket
import subprocess
import sys
from collections import Counter

import httpx
import pytest
from fakes import call, limit_as_429, limit_in_stream, stream
from langchain_core.tools import tool

from antar import agent, chatgpt


@tool
def record_decisions(decisions: list[str]) -> str:
    "Record."
    return "saved"


def run(cfg, message="hello", done=lambda: False):
    tokens = Counter()
    agent.run_agent(cfg, [record_decisions], message, done, tokens)
    return tokens


def test_request_follows_the_plan_usage_rules(cfg, use_openai):
    fake = use_openai([call("record_decisions", decisions=["a"])], "done")
    assert run(cfg) == {"input": 200, "output": 20}
    first, second = fake.requests
    assert set(first) == {"model", "input", "store", "stream", "tools"}
    assert first["store"] is False and first["stream"] is True and first["model"] == "test-model"
    assert [item["role"] for item in first["input"]] == ["developer", "user"]
    assert [item.get("type") for item in second["input"]][-2:] == ["function_call", "function_call_output"]


@pytest.mark.parametrize("model", ["gpt-6.2-sol", "gpt-6.1-sol", "gpt-5.3-codex"])
def test_only_our_tools_are_visible(cfg, use_openai, model):
    fake = use_openai("done")
    cfg.llm_model = model
    run(cfg)
    assert [t["name"] for t in fake.requests[0]["tools"]] == ["record_decisions"]


def test_token_is_read_for_every_request(cfg, use_openai, monkeypatch):
    fake = use_openai([call("record_decisions", decisions=[])], "done")
    tokens = iter(["one", "two"])
    monkeypatch.setattr(chatgpt, "access_token", lambda force=False: next(tokens))
    run(cfg)
    assert [h["authorization"] for h in fake.headers] == ["Bearer one", "Bearer two"]


def test_api_key_is_used_instead_of_the_plan(cfg, use_openai, monkeypatch):
    fake = use_openai("done")
    monkeypatch.setattr(chatgpt, "_api_key", lambda: "sk-key")
    run(cfg)
    assert fake.headers[0]["authorization"] == "Bearer sk-key"


def test_cut_off_stream_raises_and_runs_no_tool(cfg, use_openai):
    arguments = json.dumps({"decisions": ["a"]})
    item = {"type": "function_call", "id": "f", "call_id": "c", "name": "record_decisions", "arguments": arguments,
            "status": "completed"}  # fmt: skip
    fake = use_openai(stream([item], "cut"))
    with pytest.raises(RuntimeError, match="incomplete"):
        run(cfg)
    assert len(fake.requests) == 1


@pytest.mark.parametrize("answer", [limit_in_stream, limit_as_429])
def test_usage_limit_is_recognised(cfg, use_openai, answer):
    use_openai(answer())
    with pytest.raises(Exception) as error:
        run(cfg)
    assert agent.failure_kind(error.value) == "limit"


def test_rejected_token_and_expired_login(cfg, use_openai, monkeypatch):
    use_openai(httpx.Response(401, json={"detail": "no"}))
    with pytest.raises(Exception) as error:
        run(cfg)
    assert agent.failure_kind(error.value) == "expired"

    def expired(force=False):
        raise chatgpt.LoginExpired("gone")

    monkeypatch.setattr(chatgpt, "access_token", expired)
    with pytest.raises(chatgpt.LoginExpired):
        run(cfg)


def test_server_error_is_temporary(cfg, use_openai):
    use_openai(httpx.Response(503, json={"detail": "no"}))
    with pytest.raises(Exception) as error:
        run(cfg)
    assert agent.failure_kind(error.value) == "other"


def test_call_limit(cfg, use_openai):
    cfg.agent_max_calls = 3
    fake = use_openai(*[[call("record_decisions", decisions=[])]] * 10)
    run(cfg)
    assert len(fake.requests) == 3


def test_stop_hook_saves_the_closing_call(cfg, use_openai):
    fake = use_openai([call("record_decisions", decisions=[])])
    run(cfg, done=lambda: len(fake.requests) == 1)
    assert len(fake.requests) == 1


def test_ask_uses_no_tools(cfg, use_openai):
    fake = use_openai("pong")
    assert agent.ask(cfg, "system", "ping") == "pong"
    assert "tools" not in fake.requests[0]


def test_no_telemetry_or_other_connection(cfg, use_openai, monkeypatch):
    attempts = []
    monkeypatch.setattr(socket.socket, "connect", lambda self, address: attempts.append(address))
    use_openai([call("record_decisions", decisions=[])], "done")
    run(cfg)
    assert attempts == []


def test_langsmith_stays_off_when_the_user_has_it_enabled():
    code = "import antar.agent; from langsmith.utils import tracing_is_enabled; print(tracing_is_enabled())"
    env = {**os.environ, "LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "x"}
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_openai_quota_is_a_usage_limit():
    assert agent.failure_kind(ValueError("Error code: 429 - insufficient_quota")) == "limit"
