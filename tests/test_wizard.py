import httpx
import pytest

from antar import agent, chatgpt, claude, config, wizard


@pytest.fixture
def answers(monkeypatch):
    """Answer the wizard's questions in order; fails if it asks more."""

    def use(*values):
        queue = list(values)
        questions = []

        def answer(question=""):
            questions.append(question)
            return queue.pop(0)

        monkeypatch.setattr("builtins.input", answer)
        monkeypatch.setattr(wizard, "getpass", answer)
        return questions

    return use


@pytest.fixture
def providers(monkeypatch):
    monkeypatch.setattr(chatgpt, "sign_in", lambda: None)
    monkeypatch.setattr(chatgpt, "list_models", lambda: ["gpt-a", "gpt-b"])
    monkeypatch.setattr(claude, "save_key", lambda key: config.save_secrets(anthropic_api_key=key))
    monkeypatch.setattr(claude, "list_models", lambda: ["claude-opus-x", "claude-haiku-x"])
    monkeypatch.setattr(agent, "ask", lambda cfg, system, text: "OK")


def test_login_switches_provider(cfg, providers, answers, capsys):
    answers("2")
    wizard.login_llm(cfg, "chatgpt", choose_model=True)
    assert (config.load().llm_provider, config.load().llm_model) == ("chatgpt", "gpt-b")
    answers("sk-secret")
    wizard.login_llm(cfg, "claude", choose_model=False)
    assert (config.load().llm_provider, config.load().llm_model) == ("claude", "claude-haiku-x")
    output = capsys.readouterr().out
    assert "billed per token" in output and "sk-secret" not in output


def test_failed_test_call_changes_nothing(cfg, providers, answers, monkeypatch):
    def fail(*args):
        raise ValueError("subscription_sharing_user_not_eligible")

    monkeypatch.setattr(agent, "ask", fail)
    with pytest.raises(config.UserError, match="cannot share its plan"):
        wizard.login_llm(cfg, "chatgpt", choose_model=False)
    assert config.load().llm_model == "test-model"


def test_refused_claude_key(cfg, answers, monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(401, json={}))
    monkeypatch.setattr(claude, "http", httpx.Client(transport=transport))
    answers("bad")
    with pytest.raises(config.UserError, match="refused the key"):
        wizard.login_llm(cfg, "claude", choose_model=False)
    assert config.load_secrets() == {}
