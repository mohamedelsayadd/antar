# Antar

Open-source, self-hosted LinkedIn job-hunting agent (terminal CLI and local web UI). Source of truth: `docs/requirements.md`.

- Python 3.12, uv only (`uv add`, `uv run`), no pip, no Docker.
- Minimal codebase is a hard requirement: no speculative abstractions.
- Type hints, `logging` (never print for logs), no secrets in logs or git.
- Web UI: `web/` (React, Vite, Node 24). Every text goes in both `en.json` and `ar.json`.
- Tests: pytest, and `npm --prefix web test`. Work on short-lived branches from `main`, merged by PR once CI passes; `main` is protected and releases are `v*` tags.
