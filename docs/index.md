---
hide: [navigation]
---

![Antar: Catch your next job](assets/banner.png)

# Antar

**A self-hosted job-hunting agent for your own computer**, with a local web page in English and Arabic. Every hour it searches recent LinkedIn posts for jobs that fit you, and applies by email with your CV. Everything runs on your own computer.

[Install Antar](install.md){ .md-button .md-button--primary } [View on GitHub](https://github.com/mohamedelsayadd/antar){ .md-button }

<div class="grid cards" markdown>

- **It does**

    ---

    Search posts with your own queries, skip what does not fit, write a short email in the post's language, show it to you for approval, send it from your Gmail, and email you a daily report.

- **It never does**

    ---

    Apply on LinkedIn, send LinkedIn messages, solve a captcha, email the same address twice, or mention your current salary.

</div>

!!! warning "Read before you install"
    - Automation breaks LinkedIn's terms of service. **Your account may be restricted.** Antar reads slowly and stops at the first warning, but nothing is guaranteed.
    - **An AI writes emails in your name.** New installs ask you before each one is sent. If you choose automatic applying, they leave without asking you. Code checks every email, but mistakes are possible and an email cannot be recalled.
    - Using a Claude Pro or Max subscription in third-party apps breaks Anthropic's terms of service. **Your Claude account may be restricted or closed.** Use ChatGPT or an Anthropic API key if you do not want that risk.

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
