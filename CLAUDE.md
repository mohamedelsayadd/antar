# Antar

Open-source, self-hosted LinkedIn job-hunting agent (terminal CLI). Source of truth: `docs/requirements.md` (+ decisions in `docs/notes.md`; later decisions win).

- Python 3.12, uv only (`uv add`, `uv run`), no pip, no Docker.
- Minimal codebase is a hard requirement: no speculative abstractions.
- Type hints, `logging` (never print for logs), no secrets in logs or git.
- Tests: pytest. Commit locally on feature branches from `develop`; Mohamed pushes.
