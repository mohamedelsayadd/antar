# Settings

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

!!! warning
    Raising `max_queries`, `max_pages` or the number of runs raises the risk for your LinkedIn account.

Change them on the Settings page or with `antar setup settings`.
