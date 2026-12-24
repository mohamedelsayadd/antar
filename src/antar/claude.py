"""Claude through the user's own Anthropic API key."""

from typing import Any

import httpx
from langchain_anthropic import ChatAnthropic

from antar import config

API_URL = "https://api.anthropic.com"

http = httpx.Client(timeout=30)


def list_models(api_key: str = "") -> list[str]:
    key = api_key or config.load_secrets().get("anthropic_api_key", "")
    response = http.get(
        f"{API_URL}/v1/models", params={"limit": 100}, headers={"x-api-key": key, "anthropic-version": "2023-06-01"}
    )
    response.raise_for_status()
    return [m["id"] for m in response.json()["data"]]


def save_key(api_key: str) -> None:
    """Check the key with Anthropic, then store it."""
    list_models(api_key)
    config.save_secrets(anthropic_api_key=api_key)


def chat_model(model: str, **options: Any) -> ChatAnthropic:
    return ChatAnthropic(
        model=model, api_key=config.load_secrets().get("anthropic_api_key", ""), base_url=API_URL,
        max_tokens=16_000, max_retries=0, timeout=120, **options,
    )  # fmt: skip
