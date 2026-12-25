<p align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/banner.png" alt="Antar — your open-source AI job hunter" width="100%">
</p>

<h1 align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/logo.png" alt="" width="64" valign="middle"> Antar
</h1>

<p align="center">
  <a href="https://pypi.org/project/antar-agent/"><img src="https://img.shields.io/pypi/v/antar-agent?color=1b3a6b" alt="PyPI"></a>
  <a href="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml"><img src="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/pypi/pyversions/antar-agent?color=1e3a5f" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e0a526" alt="MIT"></a>
</p>

A self-hosted job-hunting agent for your own computer, with a local web page in English and Arabic. Every hour it searches recent LinkedIn posts for jobs that fit you, and applies by email with your CV. Everything runs on your own computer.

**It does:** search posts with your own queries, skip what does not fit, write a short email in the post's language, show it to you for approval, send it from your Gmail, and email you a daily report with links to jobs you must apply to yourself.

**It never does:** apply on LinkedIn, send LinkedIn messages, solve a captcha, email the same address twice, or mention your current salary.

> [!WARNING]
> - Automation breaks LinkedIn's terms of service. **Your account may be restricted.** Antar reads slowly and stops at the first warning, but nothing is guaranteed.
> - **An AI writes emails in your name.** New installs ask you before each one is sent. If you choose automatic applying, they leave without asking you. Code checks every email, but mistakes are possible and an email cannot be recalled.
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
antar ui
```

Your browser opens a page on your own computer that guides you through the setup. Prefer the terminal? Use `antar setup`; both share the same settings.

- **Quick Setup** asks only what is needed, fills the rest from your CV, and turns on the hourly search.
- **Full Setup** also asks for salaries, excluded countries, queries, model, limits and hours.

Everything can be changed later under Settings on the page, or with `antar setup`, where Enter keeps the current value.

## Approving applications

By default Antar **asks before applying**. Each email it writes waits on the dashboard (`antar ui`), where you can edit, approve or reject it. Edited text passes the same checks. Emails you do not decide within 3 days expire, and approved emails over the daily limit leave the next day. The daily report says how many are waiting.

The dashboard also shows the emails that were sent, and the posts you must apply to yourself. The hourly search runs whether or not the page is open.

You can switch to **automatic applying** in Settings. Emails that already wait still need your approval. If you upgrade from v0.1, applying stays automatic until you change it.

**Notes to Antar** (in Settings) are free text such as "skip jobs that need relocation". The AI follows them as best it can; they never override the limits.

## A CV for each job

Off by default. Turn on **Tailor my CV to each job** in Settings, and the AI rewrites your CV for each job: the headline, the summary, the order of skills and projects, and the wording of bullets. Antar prints it as a plain PDF of at most 2 pages, in the language of your CV. The design of your own CV is not kept.

- **Emails** carry the tailored CV. While an email waits for approval you can read its CV, or send your original instead. "Applied" keeps the file that was sent.
- **Apply yourself** has a button that writes a CV for that job when you click it.
- If anything goes wrong, the email is sent with your original CV. The daily report counts both.

The AI is told to use only what your CV and profile say, but **no code checks that**. Read the CVs, above all before you combine this with automatic applying. It costs one or two more AI requests per CV. For an Arabic CV, Linux needs an Arabic font such as Noto Sans Arabic.

## Commands

| Command | What it does |
|---|---|
| `antar ui [--port N]` | Setup, settings and approvals in your browser. Runs until you press Ctrl+C |
| `antar setup [step]` | Everything, or one step: `profile`, `cv`, `llm`, `search`, `gmail`, `linkedin`, `settings`, `schedule` |
| `antar run` | Search and apply once, now |
| `antar status` | Last run, today's numbers, health of each login |
| `antar login chatgpt\|claude\|linkedin` | Sign in again. `chatgpt` or `claude` also switches the AI |
| `antar schedule on\|off` | Turn the hourly search on or off |

## Settings

`~/.antar/config.json` holds your profile and these settings:

| Key | Default | Meaning |
|---|---|---|
| `ask_before_applying` | `true` for new installs | `false` sends without asking you |
| `tailor_cv` | `false` | `true` writes a CV for each job |
| `notes` | empty | Guidance for the AI, at most 2,000 characters |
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

Raising `max_queries`, `max_pages` or the number of runs raises the risk for your LinkedIn account.

## Data and privacy

- Everything is stored in `~/.antar/`, readable only by you. Passwords and tokens are in `secrets.json` in plain text. Antar has no server and no telemetry.
- Antar contacts only LinkedIn, Gmail and the AI provider you chose.
- The web page is reachable only from your own computer, and only with the link that `antar ui` opens. It never shows saved passwords or keys.
- **Setup** sends your whole CV text to the AI provider, to fill your profile.
- **Runs** send the posts, your profile, your notes and your CV text. Address, nationality, date of birth and expected salary are left out, and added only for a post that asks for them. Your current salary is never put in these requests or in an email.
- **Your CV file is attached as it is**, unless `tailor_cv` is on. Anything printed in it reaches every employer.
- **Tailored CVs** are stored in `~/.antar/cvs/`. They show your name, email, phone, city and links. Address, nationality and date of birth are added only if the post asks for them, and salaries never.

## AI usage

Every hourly run uses your AI plan or key, even when there is nothing new: about 1,000 input tokens for an empty run and 5,000 to 8,000 for a run with 5 to 15 new posts. These are estimates; the daily report shows the real numbers. To use less, shorten `active_hours`.

If the plan's limit is reached or the login expires, Antar cannot search, so posts from those hours may be missed.

## Troubleshooting

- `antar status` shows what is wrong and which command fixes it. Details are in `~/.antar/antar.log`.
- **"No posts recognised":** set LinkedIn's language to English.
- **LinkedIn shows a security check:** Antar stops for 24 hours. Open LinkedIn in your normal browser and finish the check there.
- **"Antar is busy" on the page:** a search is running. Try again in a moment.
- **Going back to v0.1:** it does not know approvals and would send waiting emails. Reject them first.
- **The schedule does not start:** Antar prints a command that you can run every 15 minutes with any scheduler.

**Uninstall:** `antar schedule off`, then `uv tool uninstall antar-agent`, and delete `~/.antar`.

## Development

```sh
uv sync
uv run patchright install --no-shell chromium
uv run pytest -q
uv run ruff check
```

The web page is in `web/` and needs Node 24 (`web/.nvmrc`). It is built into `src/antar/ui_static/`, which is not in git but is part of the released package:

```sh
npm --prefix web ci
npm --prefix web test
npm --prefix web run build   # add "-- --watch" while working, and refresh the page of `antar ui`
```

Tests use fake services only. Checks with real accounts are in [docs/smoke-test.md](docs/smoke-test.md).

## Licence

MIT, except `src/antar/linkedin.py`, which is modified from [mcp-server-linkedin](https://github.com/stickerdaniel/linkedin-mcp-server) by Daniel Sticker under Apache-2.0. See `NOTICE`.
