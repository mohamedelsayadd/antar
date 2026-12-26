# Smoke test

Live checks that need real accounts. The automated tests use fakes only, so **none of this has been tried yet**. Do checks 1–7 in order; stop at the first failure and look at `~/.antar/antar.log`.

Do not test near another scheduled LinkedIn search on the same account.

## Before you start

```sh
npm --prefix web ci && npm --prefix web run build
uv build
uv tool install dist/*.whl
```

## Checks

| # | Do | Expect |
|---|---|---|
| 1 | **ChatGPT:** `antar setup`, Quick Setup, choose ChatGPT | The browser shows "Antar"; after approval the terminal lists `Connected. Using <model>` and then asks for your CV and lists `Filled from your CV:`. Compare the values with the CV. This proves sign-in, model list and a plain call |
| 2 | **Gmail:** enter a wrong app password, then the right one | The wrong one is refused at once; then a test email arrives |
| 3 | **LinkedIn:** sign in inside the window that opens | The window closes, one test search runs, and the terminal says `The search works.` |
| 4 | Turn the schedule off for now: `antar schedule off` | `The schedule is off.` |
| 5 | **ChatGPT tool call and one real run:** see below | Matches the steps below |
| 6 | **Claude:** `antar login claude` with an Anthropic API key, then `antar run` | `Connected. Using claude-…`; the run finishes without a warning. This proves the Claude tool call. Go back with `antar login chatgpt` |

### Check 5: one real run

This can email real employers. To limit it:

1. In `~/.antar/config.json` set `"ask_before_applying": false`, `"max_emails_per_day": 1`, `"max_pages": 1`, and `queries` to one query.
2. Ask a friend to publish a post that matches that query and contains an email address you own (not the Gmail address Antar sends from).
3. `antar run`
4. Check the email: correct facts, right language, CV attached, signature.
5. `antar status` shows the run and its tokens. An empty run should use about 1,000 input tokens and one LLM call; note the real number.
6. `antar run` again. No second email arrives at that address.
7. Restore the settings.

If a real post uses up the one email first, the friend's post waits as "pending". Set the limit to 2 and run again.

### Check 7: the web UI

On Linux, macOS and Windows, with an empty `~/.antar`, once in English and once in Arabic:

1. `antar ui` opens the browser. The address has no token after loading. From another device, `http://<this computer>:8765` does not answer.
2. Go through the setup with real accounts: ChatGPT (and once Claude), CV, Gmail with a test email, LinkedIn. The LinkedIn window opens and the page says that it waits. After the CV upload the fields fill themselves; each filled one is marked and correct.
3. In Arabic, the whole page reads from right to left and has no English sentences.
4. Repeat check 5 with asking turned on: `antar run` sends nothing. The email appears under "Waiting for approval". Add an invented number: it is refused. Correct it and approve: it arrives, and appears under "Applied".
5. Turn on "Tailor my CV to each job" and repeat step 4. "View CV" opens the PDF in Chrome, Firefox and Safari. Send one tailored and one original CV, and compare the attachments with the downloads under "Applied". Click "Download CV for this job" on an "Apply yourself" post, twice: the second time is immediate.
6. Press Ctrl+C. The page says that Antar is not running, and the next hourly run still happens.

### Check 8: install, icon, update, uninstall

On a clean user account of Linux, macOS and Windows:

1. Paste the install line from the README. On Linux without Chromium's libraries, it names them and asks before it uses `sudo`; answer once with No and once with Yes.
2. The icon is in the menu and on the desktop. Click it with the terminal closed: Antar opens in a window without an address bar, and no console window flashes. The taskbar shows the Antar icon (Linux: X11 and Wayland). macOS asks for no Rosetta, and neither Gatekeeper nor SmartScreen blocks the icon.
3. Click it twice, quickly. `ps` or the Task Manager shows one server. Without Chrome, Edge and Chromium it opens a tab.
4. Close all windows. After about 10 minutes the server is gone, and the hourly search still happens.
5. In the Gmail step, both links open the right Google pages.
6. **Run now** outside the active hours searches at once.
7. Start with the version before the released one, and press **Update**. The page loads again by itself with the new version, and all settings are there. Repeat it, and the install line, while a scheduled job waits (`antar status`): the update does not wait.
8. `antar uninstall`, once with No and once with Yes. The icon, the schedule and the command are gone. The data is gone only after Yes.
9. On Windows, repeat 1 and 2 with a user name in Arabic letters.

**If ChatGPT rejects the request** (HTTP 400 in the log), LangChain does not fit the endpoint. The fallback is a small custom chat model over httpx that converts messages and tools and parses the stream.

## Before a public release

- [ ] **Decisions:** save 20 real posts with personal data removed, write down the decision you expect for each, and compare with what Antar decides.
- [ ] **Tailored CVs:** for 3 real posts, compare the tailored CV with the original line by line. Nothing is added, and nothing is missing.
- [ ] **Sleep:** sleep the laptop across two full hours. Exactly one run happens after waking.
- [ ] **Late report:** switch off over the report time. The report arrives after the next start.
- [ ] **Revoked access:** disconnect Antar in ChatGPT's settings. One email says to run `antar setup llm`, and it is not repeated.
- [ ] **Each OS:** `antar schedule on` on Linux, macOS and Windows. On Windows also check battery power, a non-admin user, and that no console window appears. On Linux check that the timer can open the browser.
- [ ] **Time:** Quick Setup on a clean computer takes under 15 minutes, including downloads.
