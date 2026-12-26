# How it works

Antar is one Python package (`src/antar/`) plus a small web page (`web/`). It has no server of its own: the CLI, the scheduler and the local page all call the same functions.

## One run

```mermaid
flowchart TD
    T[Scheduler<br/>every 15 min] --> D{Run due?<br/>active hours + jitter}
    D -->|yes| S[Search LinkedIn posts<br/>read-only browser]
    S --> P[Parse posts<br/>drop obvious misses]
    P --> A[AI agent<br/>decide per post]
    A -->|email in post| E[Draft email<br/>+ optional tailored CV]
    A -->|form / click| Y[Apply yourself list]
    E --> G{Code checks<br/>guard}
    G --> Q[Waiting for approval]
    Q -->|approved| M[Send from Gmail]
    M --> R[Daily report]
    Y --> R
```

1. **Schedule** (`schedule.py`): the OS scheduler starts `antar tick` every 15 minutes. A run starts only inside `active_hours`, after a random delay.
2. **Search** (`linkedin.py`): a hidden Chromium with your saved sign-in opens each query's "past 24 hours" results and stops at the first checkpoint, restriction or throttling page. It never tries to pass one.
3. **Parse** (`posts.py`): page text becomes posts; duplicates and obvious misses are dropped without the AI. Every post ever seen is kept in SQLite (`db.py`).
4. **Decide** (`agent.py`, `tools.py`): an AI agent reads the posts in batches and calls three tools: search, record decisions, send email. **Every hard limit lives in the tools**, whatever the model asks for.
5. **Check** (`guard.py`): pure functions decide what the model may see and what an email may contain. No LLM.
6. **Send** (`approvals.py`, `mail.py`): emails wait for your approval (unless automatic applying is on), then leave through Gmail SMTP, within the daily cap.

## Modules

| Module | Role |
|---|---|
| `__main__.py`, `wizard.py`, `steps.py` | CLI and setup steps, shared with the web page |
| `ui.py`, `window.py`, `shortcut.py` | Local web page, its window and the desktop icon |
| `job.py`, `running.py` | One complete run, locks, health overview |
| `schedule.py` | OS scheduler and what is due |
| `linkedin.py` | Read-only post search in your signed-in browser |
| `posts.py`, `db.py` | Parsing and the SQLite store |
| `agent.py`, `tools.py` | The agent and its limited tools |
| `chatgpt.py`, `claude.py` | LLM providers |
| `guard.py` | What the model sees and what an email may say |
| `approvals.py`, `mail.py` | Approvals, sending, alerts, daily report |
| `prefill.py`, `tailor.py` | Profile from your CV, CV per job |
| `update.py`, `helper.py` | Updates and uninstall |
| `config.py` | Config, secrets, logging, process lock |

## Design rules

- **The AI proposes, code decides.** Limits, recipients and email contents are checked in code.
- **Stop, never fight.** Any LinkedIn warning pauses searching for `cooldown_hours`.
- **Local only.** No telemetry, no Antar server; data stays in `~/.antar/`.
