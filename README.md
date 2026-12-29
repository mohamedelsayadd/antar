<p align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/banner.png" alt="Antar: Catch your next job" width="100%">
</p>

<h1 align="center">
  <img src="https://raw.githubusercontent.com/mohamedelsayadd/antar/main/assets/logo_dark.png" alt="" width="64" valign="middle"> Antar
</h1>

<p align="center">
  <a href="https://pypi.org/project/antar-agent/"><img src="https://img.shields.io/pypi/v/antar-agent?color=3f8f4f" alt="PyPI"></a>
  <a href="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml"><img src="https://github.com/mohamedelsayadd/antar/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3f8f4f" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8bbf5a" alt="MIT"></a>
</p>

<p align="center"><b>Catch your next job</b></p>

A self-hosted job-hunting agent for your own computer, with a local web page in English and Arabic. Every hour it searches recent LinkedIn posts for jobs that fit you, and applies by email with your CV. Everything runs on your own computer.

**It does:** search posts with your own queries, skip what does not fit, write a short email in the post's language, show it to you for approval, send it from your Gmail, and email you a daily report with links to jobs you must apply to yourself.

**It never does:** apply on LinkedIn, send LinkedIn messages, solve a captcha, email the same address twice, or mention your current salary.

> [!WARNING]
> - Automation breaks LinkedIn's terms of service. **Your account may be restricted.** Antar reads slowly and stops at the first warning, but nothing is guaranteed.
> - **An AI writes emails in your name.** New installs ask you before each one is sent. If you choose automatic applying, they leave without asking you. Code checks every email, but mistakes are possible and an email cannot be recalled.
> - Using a Claude Pro or Max subscription in third-party apps breaks Anthropic's terms of service. **Your Claude account may be restricted or closed.** Use ChatGPT or an Anthropic API key if you do not want that risk.

## Requirements

- A computer with Linux, macOS or Windows, and a desktop
- An LLM login, one of:
  - a ChatGPT plan that lets apps use it ("Sign in with ChatGPT", default),
  - an OpenAI API key (billed per token, separately from any ChatGPT plan),
  - a Claude Pro or Max subscription (sign in by pasting an authorization code; breaks Anthropic's terms and risks account restriction), or
  - an Anthropic API key for Claude (billed per token, separately from a Claude Pro or Max subscription).
- Gmail with 2-Step Verification and an [app password](https://myaccount.google.com/apppasswords)
- A LinkedIn account with its language set to English
- About 300 MB, plus 400 MB for the browser that Antar searches with

## Install

Open a terminal once and paste one line.

**macOS and Linux**

```sh
curl -LsSf https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.sh | sh
```

**Windows** (PowerShell or Command Prompt)

```powershell
powershell -ExecutionPolicy ByPass -c "(iwr -useb https://raw.githubusercontent.com/mohamedelsayadd/antar/main/install.ps1).Content | iex"
```

It installs [uv](https://docs.astral.sh/uv/) if you do not have it, Antar, a Chromium browser and an **Antar icon**, and then opens Antar. You can read the scripts first: [install.sh](install.sh), [install.ps1](install.ps1). They need no administrator rights. Only on Linux, if system libraries for Chromium are missing, you are asked before your password is used to install them.

From then on, click the icon. Antar opens in its own window if you have Chrome, Edge or Chromium, and otherwise in a tab of your browser. The page guides you through the setup and ends with a **Start** button. Prefer the terminal? Use `antar setup`; both share the same settings.

- You sign in to your AI first. Then you add your CV, and Antar fills your profile from it. You check the values before they are saved.
- **Quick Setup** asks only what is needed.
- **Full Setup** also asks for salaries, excluded countries, queries, model, limits and hours.

**Updates:** the page tells you about a new version and installs it when you press **Update**. You can also run the install line again. Your settings and data stay. If you installed Antar with `uv tool install`, run the line once to get the icon.

Everything can be changed later under Settings on the page, or with `antar setup`, where Enter keeps the current value.

## Approving applications

By default Antar **asks before applying**. Each email it writes waits under **Waiting for approval**, where you can edit, approve or reject it. Edited text passes the same checks. Emails you do not decide within 3 days expire, and approved emails over the daily limit leave the next day. The daily report says how many are waiting.

**Applied** shows the emails that were sent, and **Apply yourself** the posts that need a form or a click of your own. **Home** shows how many of each there were per day, over 7 or 30 days. The hourly search runs whether or not the page is open. Home also shows the last and the next search, and **Run now** searches at once, also outside the active hours. All limits still apply.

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
| `antar open` | What the icon does: open the page, and start it in the background if needed. It stops 10 minutes after you close the last window |
| `antar stop` | Stop the page in the background. The schedule is not changed |
| `antar ui [--port N]` | The same page, started in the terminal. Runs until you press Ctrl+C |
| `antar setup [step]` | Everything, or one step: `profile`, `cv`, `llm`, `search`, `gmail`, `linkedin`, `settings`, `schedule` |
| `antar run` | Search and apply once, now |
| `antar status` | What runs now, last run, today's numbers, health of each login |
| `antar login chatgpt\|claude\|linkedin` | Sign in again. `chatgpt` or `claude` also switches the AI |
| `antar schedule on\|off` | Turn the hourly search on or off |
| `antar shortcut` | Create the icon again |
| `antar install-browser` | Install the browser that Antar searches with |
| `antar uninstall` | Remove Antar, and your data if you want |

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
- Antar contacts only LinkedIn, Gmail and the AI provider you chose. While its page is open, it also asks PyPI every few hours for the latest version, without any data about you.
- The web page is reachable only from your own computer, and only with the link that the icon or `antar ui` opens. It never shows saved passwords or keys.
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
- **"Antar is busy" or "running a job" on the page:** another step or a run is not finished. A run takes at most 33 minutes; `antar status` says when it started.
- **A search hangs:** a query is stopped after 3 minutes and a run after 30, and the next run continues. The last lines of the log show the step that hung.
- **Going back to v0.1:** it does not know approvals and would send waiting emails. Reject them first.
- **The icon does nothing or is missing:** run `antar shortcut`, then `antar open`, and read the message. On Linux, a new icon may appear only after you sign in again.
- **The update did not work:** run the install line again. Details are in `~/.antar/update.log`.
- **The schedule does not start:** Antar prints a command that you can run every 15 minutes with any scheduler.

## Uninstall

```sh
antar uninstall
```

It turns the schedule off and removes the icon, the browser and Antar. It asks whether to delete your data in `~/.antar` too; the default is No. `uv` stays, because other programs may use it.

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
