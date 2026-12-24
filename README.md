<p align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/banner.png" alt="Antar — your open-source AI job hunter" width="100%">
</p>

<h1 align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/logo.png" alt="" width="64" valign="middle"> Antar
</h1>

<p align="center">
  <a href="https://pypi.org/project/antar-agent/"><img src="https://img.shields.io/pypi/v/antar-agent?color=0f766e" alt="PyPI"></a>
  <a href="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml"><img src="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/pypi/pyversions/antar-agent?color=1e3a5f" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-d4a017" alt="MIT"></a>
</p>

A self-hosted job-hunting agent for your terminal. Every hour it searches recent LinkedIn posts for jobs that fit you, and applies by email with your CV. Everything runs on your own computer.

**It does:** search posts with your own queries, skip what does not fit, write a short email in the post's language, send it from your Gmail, and email you a daily report with links to jobs you must apply to yourself.

**It never does:** apply on LinkedIn, send LinkedIn messages, solve a captcha, email the same address twice, or mention your current salary.

> [!WARNING]
> - Automation breaks LinkedIn's terms of service. **Your account may be restricted.** Antar reads slowly and stops at the first warning, but nothing is guaranteed.
> - **An AI sends emails in your name without asking you first.** Code checks every email, but mistakes are possible and an email cannot be recalled.
> - Using a Claude Pro or Max subscription in third-party apps breaks Anthropic's terms of service. **Your Claude account may be restricted or closed.** Use ChatGPT or an Anthropic API key if you do not want that risk.

## Requirements

- [uv](https://docs.astral.sh/uv/) and a desktop with a browser window (Linux, macOS or Windows)
- An LLM login, one of:
  - a ChatGPT plan that lets apps use it ("Sign in with ChatGPT", default),
  - a Claude Pro or Max subscription (sign in by pasting an authorization code; breaks Anthropic's terms and risks account restriction), or
  - an Anthropic API key for Claude (billed per token, separately from a Claude Pro or Max subscription).
- Gmail with 2-Step Verification and an [app password](https://myaccount.google.com/apppasswords)
- A LinkedIn account with its language set to English
- About 300 MB, plus Chromium (setup installs it)

## Install

```sh
uv tool install antar-agent
antar setup
```

- **Quick Setup** asks only what is needed, fills the rest from your CV, and turns on the hourly search.
- **Full Setup** also asks for salaries, excluded countries, queries, model, limits and hours.

Run `antar setup` again at any time; Enter keeps the current value.

## Commands

| Command | What it does |
|---|---|
| `antar setup [step]` | Everything, or one step: `profile`, `cv`, `llm`, `search`, `gmail`, `linkedin`, `settings`, `schedule` |
| `antar run` | Search and apply once, now |
| `antar status` | Last run, today's numbers, health of each login |
| `antar login chatgpt\|claude\|linkedin` | Sign in again. `chatgpt` or `claude` also switches the AI |
| `antar schedule on\|off` | Turn the hourly search on or off |

## Settings

`~/.antar/config.json` holds your profile and these settings:

| Key | Default | Meaning |
|---|---|---|
| `queries` | 3 generated | LinkedIn searches. Nothing else is ever searched |
| `max_queries` | 5 | Most queries allowed |
| `max_pages` | 2 | Result pages per query |
| `query_sleep_seconds` | `[3, 8]` | Random pause between queries |
| `jitter_minutes` | 10 | Random delay before a scheduled run |
| `active_hours` | `[8, 23]` | First and last hour of the day with a run |
| `cooldown_hours` | 24 | Pause after a LinkedIn warning |
| `max_emails_per_day` | 15 | Further emails wait for the next day |
| `pending_max_days` | 3 | Waiting posts and emails are dropped after this |
| `same_job_days` | 14 | Do not apply again to the same role and company |
| `report_time` | `"23:30"` | Daily report |
| `post_max_chars` | 1000 | Post text sent to the AI |
| `agent_batch_size` | 15 | Posts per AI conversation |
| `agent_max_calls` | 12 | Most AI calls per conversation |
| `llm_provider`, `llm_model` | `"chatgpt"`, first listed | Change with `antar setup llm` |
| `headless` | `false` | `true` hides the browser; by default it starts minimised |

Raising `max_queries`, `max_pages` or the number of runs raises the risk for your LinkedIn account.

## Data and privacy

- Everything is stored in `~/.antar/`, readable only by you. Passwords and tokens are in `secrets.json` in plain text. Antar has no server and no telemetry.
- Antar contacts only LinkedIn, Gmail and the AI provider you chose.
- **Setup** sends your whole CV text to the AI provider, to fill your profile.
- **Runs** send the posts, your profile and your CV text. Address, nationality, date of birth and expected salary are left out, and added only for a post that asks for them. Your current salary is never put in these requests or in an email.
- **Your CV file is attached as it is.** Anything printed in it reaches every employer.

## AI usage

Every hourly run uses your AI plan or key, even when there is nothing new: about 1,000 input tokens for an empty run and 5,000 to 8,000 for a run with 5 to 15 new posts. These are estimates; the daily report shows the real numbers. To use less, shorten `active_hours`.

If the plan's limit is reached or the login expires, Antar cannot search, so posts from those hours may be missed.

## Troubleshooting

- `antar status` shows what is wrong and which command fixes it. Details are in `~/.antar/antar.log`.
- **"No posts recognised":** set LinkedIn's language to English.
- **LinkedIn shows a security check:** Antar stops for 24 hours. Open LinkedIn in your normal browser and finish the check there.
- **The schedule does not start:** Antar prints a command that you can run every 15 minutes with any scheduler.

**Uninstall:** `antar schedule off`, then `uv tool uninstall antar-agent`, and delete `~/.antar`.

## Development

```sh
uv sync
uv run patchright install --no-shell chromium
uv run pytest -q
uv run ruff check
```

Tests use fake services only. Checks with real accounts are in [docs/smoke-test.md](docs/smoke-test.md).

## Licence

MIT, except `src/antar/linkedin.py`, which is modified from [mcp-server-linkedin](https://github.com/stickerdaniel/linkedin-mcp-server) by Daniel Sticker under Apache-2.0. See `NOTICE`.
