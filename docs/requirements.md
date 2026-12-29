# Antar (عنتر) — Requirements

Date: 2026-12-24 · Source: maintainer design interview · Status: Draft

## Goal
An open-source, self-hosted job-hunting agent that people install on their own laptop and run from the terminal. It does for each user exactly what the maintainer's private job-hunting agent already does for him:
- it searches recent LinkedIn **posts**, read-only;
- it applies **by email** from the user's own Gmail whenever a post contains an address;
- it emails the user a daily report.

Success = a non-technical user can go from install to their first automatic email application in under 15 minutes, with no account restrictions caused by Antar's behaviour.

## Users & Scope
Users: job seekers (Egypt-first, any country) with a laptop, a LinkedIn account, a Gmail account and a ChatGPT plan (Go/Plus/Pro/Business).

In scope (MVP):
- Terminal CLI: `antar setup`, `antar run`, a scheduler, and the daily report.
- LinkedIn as the only source. The agent searches and reads posts only.
- Auto-apply by email via Gmail SMTP (app password).
- LLM through "Sign in with ChatGPT" (the user's own plan).
- Linux, macOS, Windows.

Out of scope (MVP):
- A website, hosted service, accounts on our side, or subscriptions/billing.
- Applying on LinkedIn itself (Easy Apply, forms, ATS) and DMs.
- Wuzzuf, Bayt, ATS boards, Facebook/Telegram groups.
- Chat with the agent, Telegram bot, approval-before-send mode.
- Other LLM providers (Claude subscription is not allowed — see Risks; API-key providers later).
- Docker.

## Functional Requirements

### Install & setup
- FR-1: The system shall install with `uv tool install antar-agent` and expose an `antar` command. (`antar` is taken on PyPI.) (Acceptance: on a clean machine with uv, the install succeeds and `antar --help` works on Linux, macOS and Windows.)
- FR-2a: `antar setup` shall first ask for **Quick Setup** (only required inputs: name, email, phone, city+country, CV, job titles, LLM login, Gmail, LinkedIn login; years of experience only if the CV does not show it; own country + remote by default; everything else at defaults, auto queries accepted, schedule on) or **Full Setup** (every step, incl. expected salary, excluded countries, query editing, model, caps, active hours, report time). (Acceptance: Quick Setup finishes without asking any optional field; Full Setup shows all.)
- FR-2: `antar setup` shall be a step-by-step terminal wizard that collects and validates every input, and it can be re-run to edit any step. (Acceptance: re-running it shows the current values and changes only what the user edits.)
- FR-3: Setup shall install the Playwright Chromium browser automatically. (Acceptance: no manual browser or Docker install is needed.)
- FR-4a Profile v2: Personal — full name, email, phone, city+country, address, nationality, date of birth. Education — university/institute, major, start/end years, graduation year, grade, GPA (optional). Work — current company, title, start date, years of experience, current salary, expected salary; plus target job titles, countries/remote, excluded countries. After the CV is given, the agent extracts and pre-fills every field it can and the user reviews/corrects (Acceptance: fields present in the CV are pre-filled). Quick Setup asks only name, email, phone, city+country, CV, job titles; the rest comes from the prefill or Full Setup. Address, nationality and date of birth appear in an email only if the post explicitly asks for them; current salary is never sent — enforced by the email guard in code (Acceptance: a post asking for current salary yields an email without it).
- FR-4 Profile: the wizard shall collect name, phone, email, CV (PDF path, copied into Antar's data dir), target job titles (list), countries and/or remote, years of experience, expected salary, and excluded countries. (Acceptance: all are stored in a local config file; a missing required field blocks `antar run` with a clear message.)
- FR-5 LLM login: the wizard shall run "Sign in with ChatGPT", using the OSS/local flow with a persisted `ext_agent_host_id` per machine. It stores the tokens locally and refreshes them automatically. (Acceptance: after login, a test Responses API call succeeds; an expired access token is refreshed without user action; revoked consent produces a clear "run `antar setup` → LLM" message.)
- FR-5b: The wizard shall offer a second LLM login, "Sign in with Claude" (Claude Pro/Max subscription OAuth, PKCE, like other open-source agents), with tokens stored locally and refreshed automatically. Setup shows an explicit warning that Anthropic forbids this in third-party apps and the account may be restricted; the user must confirm. (Acceptance: after login, a test agent call succeeds on a Claude model; the user can switch provider with `antar login claude|chatgpt`.)
- FR-5c: Each provider offers two ways to connect: ChatGPT by plan sign-in or an OpenAI API key; Claude by subscription sign-in or an Anthropic API key. A key is checked by listing the models before it is saved, and saving one way removes the other's credentials. With an OpenAI key, only GPT chat models are offered and a "mini" model is the default.
- FR-6 Gmail: the wizard shall take the Gmail address and an app password (with an inline how-to link) and send a test email to the user. (Acceptance: a wrong password fails at setup, not at run time.)
- FR-7 LinkedIn login: the wizard shall open a visible Chromium window where the user signs in to LinkedIn themselves. Antar saves the browser profile locally; the password is never stored. (Acceptance: after login, a probe search succeeds.)

### Scheduled run
- FR-7b: Setup shall auto-generate search queries from job titles + countries/remote (e.g. `hiring "AI Engineer"`, `... Egypt`, `... remote`), show them, and let the user edit them, capped at `MAX_QUERIES` (default 5). (Acceptance: a 6th query is rejected.)
- FR-8: A run shall search LinkedIn posts for each configured query. Each search is sorted by date, limited to the past 24 h, and reads at most `MAX_PAGES` pages (default 2). Queries run in shuffled order with a random 3–8 s sleep between them. (Acceptance: the logs show the shuffled order, the sleeps, and the page budget.)
- FR-9: Each run shall start after a random jitter of 0–10 min and only within active hours (default 08:00–23:00 local, hourly). (Acceptance: the schedule and jitter are configurable; runs outside active hours are skipped.)
- FR-10: Before any LLM call, the run shall drop posts already seen (local dedupe store) and posts that hit the regex prefilter for excluded countries. (Acceptance: posts rejected by the prefilter are recorded as `skipped` with a reason; a run with no new candidates makes **zero** LLM calls.) — SUPERSEDED: the agent itself runs the hourly search through its search tool, so empty runs do cost LLM tokens; the dedupe/prefilter still happen inside the search tool before results reach the model.
- FR-11: For each new candidate, the LLM shall decide whether it is a real job post matching the profile (title, seniority, location) and return `apply` / `link` / `skip` with a one-line reason. (Acceptance: the decision is stored for every candidate.)
- FR-12: When the decision is `apply` and the post contains an email, Antar shall write a short tailored email in the post's language and send it with the user's **original** CV attached (no CV tailoring in MVP) from the user's Gmail. **No approval step.** (Acceptance: the email arrives with the attachment; the record stores the recipient and the time sent.)
- FR-13: Antar shall never email the same address twice. (Acceptance: a second post with the same address is recorded as `skipped: already applied`.)
- FR-14: The LLM shall not invent facts. Emails may use only data from the profile and CV, with no new skills, employers, dates or salary figures beyond the profile. (Acceptance: test prompts with missing data produce emails that omit the data instead of inventing it.)
- FR-15: Posts with Easy Apply, a form, an ATS or careers link, or no email shall be recorded as `link` with the URL, for the user to apply manually. (Acceptance: they appear in the daily report.)
- FR-16: A daily cap on sent emails (`MAX_EMAILS_PER_DAY`, default 15) shall be enforced. (Acceptance: posts over the cap stay pending for the next day.)
- FR-17: If LinkedIn shows a login, checkpoint, captcha, "unusual search traffic" or restricted page, the run shall stop immediately. It pauses searching for a cooldown (default 24 h) and notifies the user by email. It never tries to solve or bypass the page. (Acceptance: a simulated checkpoint stops the run and sends one alert email.)
- FR-18: Expired LinkedIn session: detected before each run → runs pause and the user gets one email "run `antar login linkedin`". (Acceptance: no repeated alert emails while it stays expired.)

### Scheduling & report
- FR-19: `antar` shall register a background schedule on each OS (Linux systemd user timer or cron, macOS launchd, Windows Task Scheduler) through `antar setup` / `antar schedule on|off`. (Acceptance: a run happens hourly while the laptop is on; a missed run executes once on wake, not once per missed hour.)
- FR-20: `antar run` shall trigger a run manually.
- FR-21: A daily report shall be emailed to the user at `REPORT_TIME` (default 23:30). It contains counts, the applied list (role, company, recipient), the "apply yourself" links, and session or ban warnings. (Acceptance: if the laptop was off at report time, the report is sent at the next wake and covers the last 24 h.)
- FR-22: `antar status` shall show the last run, today's counts, and the session, LLM and Gmail health.

### Data
- FR-23: All state shall be local: config, tokens, the LinkedIn browser profile, and the seen/applications store in SQLite (stdlib `sqlite3`). Antar runs no telemetry and has no server of ours. (Acceptance: no network calls go anywhere other than LinkedIn, OpenAI and Gmail SMTP; since v0.5 also PyPI, at most every 6 hours, or every hour when the user opens the page with the icon.)

## Non-Functional Requirements
- NFR-1a [Architecture]: Antar is a real tool-calling agent built on LangChain Deep Agents (`deepagents`). The agent runs the search with the user's configured queries only and decides which posts fit, whom to email and what to write. LinkedIn search, the store, email sending and the report are tools; every hard limit (search budget, daily cap, never-twice, recipient must appear in the post, stop on login/captcha) is enforced inside the tools, never left to the model.
- NFR-1 [Simplicity]: The codebase stays minimal and is written from scratch. It is a small CLI plus the job plus only the LinkedIn code we need (login + `search_posts` with our "Load more" patch), vendored from `stickerdaniel/linkedin-mcp-server` (Apache-2.0, Patchright) with its NOTICE kept. We may copy the ChatGPT OAuth code from Hermes (MIT) with attribution.
- NFR-2 [Portability]: Python 3.12 + uv, with no Docker. Supports Linux, macOS and Windows; CI runs the tests on all three.
- NFR-3 [Security]: Tokens, the app password and the browser profile are stored in the user's data dir with owner-only permissions (OS keyring for secrets where available). They are never logged.
- NFR-4 [Reliability]: Network timeouts on LinkedIn, OpenAI and SMTP calls. A query may take 3 minutes and a run 30; if a run still hangs after 33 minutes, its process ends, so the locks are never held for hours. One failing query doesn't kill the run. An SMTP failure leaves the post pending, not marked applied.
- NFR-5 [Anti-ban]: Human-like pacing only: caps, jitter, active hours, sleeps, a real browser (hidden during searches, visible only for the LinkedIn sign-in), and the same profile and IP (the user's own machine). No fingerprint spoofing, no captcha solving. The README states that automation breaks LinkedIn's ToS and nothing is guaranteed.
- NFR-6 [Cost]: The prefilter and dedupe run inside the search tool, so the model only sees new, unfiltered posts (empty hourly runs still cost one short agent loop). The search tool accepts only the user's configured queries. Post text sent to the LLM is truncated (default 1000 chars).
- NFR-7 [Config]: Every cap and threshold is set in the config file with a default: `MAX_QUERIES`, `MAX_PAGES`, `MAX_EMAILS_PER_DAY`, active hours, jitter, cooldown, `REPORT_TIME`, and the LLM model id.
- NFR-8 [Observability]: Python `logging` to a rotating local log file, with a run id for each run.
- NFR-9 [Usability]: The setup wizard and the report are in English (an Arabic UI is a later option). The language of each email follows its post.

## Assumptions
- Users have a ChatGPT plan that supports "Sign in with ChatGPT" plan usage. OpenAI documents the OSS/locally-hosted flow as open, with no waitlist (developers.openai.com/siwc/token-sharing-open-source).
- Gmail app passwords need 2-Step Verification on the account; the wizard explains this.
- The LinkedIn MCP code we use is a patched subset of `stickerdaniel/linkedin-mcp-server` (Apache-2.0). Its patch for `search_posts` "Load more" is required for results to come back.
- The search logic, filters and email rules come from a proven private prototype.

## Dependencies & Integrations
- LinkedIn web (Playwright Chromium, user session).
- OpenAI Responses API via Sign in with ChatGPT.
- Gmail SMTP (`smtp.gmail.com:587`, app password).
- The OS schedulers (systemd/cron, launchd, Task Scheduler).
- PyPI (`antar-agent`), and the GitHub repo `mohamedelsayadd/antar` (public).

## v0.3: local web UI
- `antar ui` serves a page on 127.0.0.1 for the whole setup, the settings and approvals, in English and Arabic (RTL). The CLI stays and shares the same core (`steps.py`, `approvals.py`).
- **Ask before applying** (default for new installs; existing configs stay automatic): FR-12 emails are drafted, checked and stored as `pending` until the user approves, edits or rejects them. This supersedes "No approval step" and the approval mode listed as out of scope above. Undecided drafts expire after `pending_max_days`.
- **Notes to Antar**: free text given to the agent as guidance. Hard limits stay in code.
- **Security**: loopback only, Host and Origin checks, a random token per launch in an HttpOnly cookie, and no secret is ever returned.
- **Packaging**: the page (`web/`, React and Vite) is built in CI into `src/antar/ui_static/` and shipped in the wheel. Users need no Node.

## v0.4: a CV for each job
- **`tailor_cv`** (off by default; Settings and Full Setup): each application email carries a new PDF made only from the user's CV text and profile. This supersedes "no CV tailoring" in FR-12. When it is off, `cv.pdf` is attached unchanged.
- **Allowed:** the posted title as headline, the summary, the order of skills, projects and bullets, and their wording. **Forbidden:** any new fact. The prompt alone enforces this; the maintainer declined a check in code.
- **Private fields:** code builds the contact block. Address, nationality and date of birth appear only if the post asks; salaries never.
- **Format:** one plain template printed with Chromium, in the language of the CV (Arabic from right to left), at most 2 pages, with one retry to shorten it.
- **Reliability:** any failure sends the original CV. After 10 minutes of tailoring in one run, later emails get the original.
- **Ask mode** shows the CV and can send the original instead. **Apply yourself** writes a CV on click and keeps it. **Applied** offers the file that was sent.

## v0.5: easy install
- **One line** (`install.sh`, `install.ps1`) installs uv, Antar, Chromium and an icon, and opens Antar. Running it again upgrades and keeps the data. No admin rights, except on Linux after asking, for libraries that Chromium needs.
- **The icon** runs `antar open`: one background server per user, opened as an app window of Chrome, Edge or Chromium, or as a tab. The window uses the user's normal browser profile, so that links open where the user is signed in.
- **Locks** (`config.lock`): `server` is held by the UI server, `tick` by a scheduled job, `lock` by whatever changes data. The OS releases them after a crash. `job.json` names the process of the current job, only for messages and to end it (v0.7.2).
- **Session:** `server.json` (owner only) holds the port and the token. The browser's command line only gets a code that works once, for 2 minutes.
- **Auto-stop:** open pages ask for the status every minute; after 10 minutes without a request the background server stops. `antar ui` in a terminal does not stop by itself.
- **Update and uninstall** are done by a copy of `helper.py`, with the Python outside the tool's environment, after Antar has ended: Windows locks the files of running programs. The new server keeps the port and the token, so the open page continues.
- **A job in the way of an update** (v0.7.2): whoever holds `lock` knows that no job works, so a scheduled job in its random delay is ended at once; the next tick runs it. A job older than its hard limit is ended too. Any other job is waited for. The installers run `antar stop --for-update` of the *new* version, so this also works for older ones.
- **On the page:** a status line, Run now (outside active hours too; every limit applies), an update notice, and a Start button at the end of setup. The schedule is never turned on by the installer.

## v0.6: professional UI
- **Layout:** a sidebar with Home, Waiting for approval, Applied, Apply yourself and Settings, each with its own address. During setup it lists the steps. On phones it is a menu.
- **Home:** a greeting, the last and next search, Run now, three numbers and a chart of the applied, apply yourself and skipped posts per day.
- **`GET /api/stats?days=7|30`:** days are those of the computer's timezone. Applied posts count on the day the email was sent, the others on the day of the decision. "This week" is the last 7 days.
- **Themes:** light and dark, from the system until the user chooses. Colours are tokens in `web/src/style.css`; a test checks their contrast (WCAG AA).
- **No new dependency:** the chart is our own, because Recharts would add more JavaScript than the whole page has.
- **Review by eye:** `scripts/screenshots.py` takes pictures of every screen, in both themes and languages, with invented data.

## v0.7: the CV fills the profile
- **Order**, on the page and in `antar setup`: welcome, AI sign-in, CV, about you, details, search, Gmail, LinkedIn, applying, start. This supersedes the order in FR-2a and FR-4a.
- **On upload**, during the first setup only, the AI proposes every field that the CV states, and up to 5 job titles. Salaries are never filled. Only empty fields are filled.
- **Code checks every value:** its quote must be in the CV and contain the value; emails, phones, dates and years have their own checks. What fails is dropped.
- **Review:** filled fields are marked until they are edited or saved. The terminal prints them and offers them as defaults.
- **If the reading fails**, the user can try once more per upload, or fill in the fields.
- **After setup** a new CV changes no field.

## Decided (former open questions)
- LinkedIn code: vendor only login + `search_posts` from upstream.
- Store: SQLite. License: MIT + upstream NOTICE.
- Queries: auto-generated, editable, max 5. CV: original only in the MVP, tailoring since v0.4.

## Open Questions
- None blocking. PyPI name `antar-agent` to reserve at release.

## Risks
- **LinkedIn account restriction**: automation breaks LinkedIn's ToS. Mitigated by the read-only design, low caps and pacing, but it can't be guaranteed. Users must accept this at setup.
- **Irreversible auto-send**: there is no approval step, so a bad LLM match or a hallucinated sentence goes straight to a recruiter. Mitigated by FR-13, FR-14 and the caps.
- **Gmail spam flags / sending limits** from repeated outbound emails. Mitigated by the daily cap.
- **LinkedIn UI changes** break the scraper (it has happened: "Load more"). We own the patch, so we own the fixes.
- **Sign in with ChatGPT** is a preview feature; its terms or API may change. We keep the LLM layer small so another provider can be added.
- **Claude subscription login** — Anthropic forbids third-party apps from offering Claude.ai login or using plan OAuth (code.claude.com/docs/en/legal-and-compliance). Users' Claude accounts may be restricted, and Anthropic may ask GitHub to take the feature or repo down.
- **Laptop-off gaps**: fewer runs mean fewer posts within the 24 h window.
- **Windows**: background scheduling and Playwright on Windows need real testing.
