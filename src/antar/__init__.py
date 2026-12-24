"""Antar: a self-hosted LinkedIn job-hunting agent."""

import os

# Stray SDK variables could turn on LangSmith tracing or redirect API keys to another host.
for _name in list(os.environ):
    if _name.startswith(("LANGSMITH_", "LANGCHAIN_", "OPENAI_", "ANTHROPIC_")):
        del os.environ[_name]
