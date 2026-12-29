"""The deep agent: provider choice, trimmed harness and one agent run."""

import logging
from collections import Counter
from collections.abc import Callable
from importlib.resources import files
from typing import Any

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile
from langchain.agents.middleware import ModelCallLimitMiddleware, before_model
from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from antar import chatgpt, claude
from antar.config import Config

logger = logging.getLogger(__name__)

# The agent needs only our own tools; the built-in ones would add ~2,500 tokens to every call.
_PROFILE = HarnessProfile(
    excluded_tools=frozenset(
        {"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "execute", "task", "write_todos"}
    ),
    excluded_middleware=frozenset({"SummarizationMiddleware"}),
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
)
register_harness_profile("openai", _PROFILE)
register_harness_profile("anthropic", _PROFILE)


def prompt(name: str) -> str:
    return files("antar").joinpath("prompts", name).read_text(encoding="utf-8")


def instructions(cfg: Config) -> str:
    """The agent's instructions, with the user's notes if there are any."""
    notes = cfg.notes.strip()
    return prompt("agent.md") + (prompt("notes.md").replace("{notes}", notes) if notes else "")


def chat_model(cfg: Config) -> BaseChatModel:
    provider = claude if cfg.llm_provider == "claude" else chatgpt
    return provider.chat_model(cfg.llm_model)


def ask(cfg: Config, system: str, text: str) -> str:
    """One question without tools."""
    return str(chat_model(cfg).invoke([("system", system), ("user", text)]).text)


def run_agent(
    cfg: Config, tools: list[BaseTool], message: str, is_done: Callable[[], bool], tokens: Counter[str]
) -> None:
    """Run one agent until is_done, the call limit, or its own stop. Adds token usage to `tokens`."""

    @before_model(can_jump_to=["end"])
    def stop_when_done(state: Any, runtime: Any) -> dict | None:
        return {"jump_to": "end"} if is_done() else None

    agent = create_deep_agent(
        model=chat_model(cfg),
        tools=tools,
        system_prompt=instructions(cfg),
        middleware=[stop_when_done, ModelCallLimitMiddleware(run_limit=cfg.agent_max_calls)],
    )
    usage = UsageMetadataCallbackHandler()
    try:
        agent.invoke({"messages": [("user", message)]}, {"callbacks": [usage]})
    finally:
        for model_usage in usage.usage_metadata.values():
            tokens.update(input=model_usage["input_tokens"], output=model_usage["output_tokens"])
        logger.info("LLM tokens so far in this run: %s in, %s out", tokens["input"], tokens["output"])


def failure_kind(error: Exception) -> str:
    """expired: sign in again; limit: quota used up; other: try again next hour."""
    text = f"{error} {getattr(error, 'code', None)}"  # HTTP errors carry the code, stream errors only text
    if isinstance(error, chatgpt.LoginExpired) or getattr(error, "status_code", None) == 401:
        return "expired"
    if "subscription_sharing_invalid_user" in text:
        return "expired"
    limits = ("usage_limit_exceeded", "insufficient_quota", "credit balance is too low", "out of extra usage")
    if any(limit in text for limit in limits):
        return "limit"
    return "other"
