# Using Antar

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

## AI usage

Every hourly run uses your AI plan or key, even when there is nothing new: about 1,000 input tokens for an empty run and 5,000 to 8,000 for a run with 5 to 15 new posts. These are estimates; the daily report shows the real numbers. To use less, shorten `active_hours`.

If the plan's limit is reached or the login expires, Antar cannot search, so posts from those hours may be missed.
