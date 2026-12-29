"""One complete run, and the health overview."""

import json
import logging
import os
import sqlite3
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx

from antar import agent, chatgpt, claude, config, db, mail, running, schedule
from antar.config import Config, ConfigError, UserError
from antar.running import HARD_LIMIT, RUN_LIMIT
from antar.tools import Toolbox, add_alert, can_search, deliver, under_daily_cap

logger = logging.getLogger(__name__)


@contextmanager
def _hard_limit() -> Iterator[None]:
    """The last resort for a run that hangs where no other limit works: ending the process releases its locks."""

    def stop() -> None:
        logger.critical("The run did not end after %d s; ending this process", HARD_LIMIT)
        try:
            with db.connect() as conn:
                db.set_state(conn, "last_run_summary", "Warning: the run hung, so Antar stopped it.")
                db.set_state(conn, "last_run_result", json.dumps({"counts": {}, "warnings": 1}))
        finally:
            os._exit(1)

    timer = threading.Timer(HARD_LIMIT, stop)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


def run(cfg: Config) -> str:
    """Search, decide and apply once. The caller holds the process lock."""
    if found := config.problems(cfg):
        raise ConfigError("Antar is not ready: " + "; ".join(found) + ". Run: antar setup")
    now = datetime.now(UTC)
    tokens: Counter[str] = Counter()
    with _hard_limit(), running.recorded("running"), db.connect() as conn:
        db.set_state(conn, "last_run", db.iso(now))
        db.set_state(conn, "last_run_result", "")
        _clean_up(conn, cfg, now)
        _send_pending(conn, cfg)
        box = Toolbox(cfg)
        try:
            if db.get_state(conn, "llm") == "expired":
                raise UserError("The LLM login stopped working. Run: antar setup llm", "llm_expired")
            _run_agents(conn, box, tokens)
        finally:
            mail.add_usage(conn, tokens, box.warnings)
            counts = _counts(conn, now)
            summary = _summary(counts, tokens, box)
            db.set_state(conn, "last_run_summary", summary)
            result = {"counts": counts, "warnings": len(box.warnings)}  # for the page, which translates it
            db.set_state(conn, "last_run_result", json.dumps(result))
            logger.info("Run finished: %s", summary)
            send_alert(conn, cfg)
    return summary


def _clean_up(conn: sqlite3.Connection, cfg: Config, now: datetime) -> None:
    for row in db.with_status(conn, "sending"):
        db.update_post(conn, row["key"], status="failed", reason="delivery unknown")
    expire_old(conn, cfg, now)


def expire_old(conn: sqlite3.Connection, cfg: Config, now: datetime) -> None:
    oldest = db.iso(now - timedelta(days=cfg.pending_max_days))
    for row in db.with_status(conn, "new") + db.with_status(conn, "pending"):
        # The user gets the full time to decide, and an approved email the full time to leave.
        if (row["updated_at"] if row["approval"] else row["found_at"]) < oldest:
            db.update_post(conn, row["key"], status="skipped", reason="expired")


def _send_pending(conn: sqlite3.Connection, cfg: Config) -> None:
    """These drafts passed every check when they were written. Nothing leaves that still needs the user's approval."""
    for row in db.with_status(conn, "pending"):
        if row["approval"] == "waiting":
            continue
        if cfg.ask_before_applying and row["approval"] != "approved":  # queued before the user turned asking on
            db.update_post(conn, row["key"], approval="waiting", reason="")
            continue
        if not under_daily_cap(conn, cfg):
            return
        if deliver(conn, cfg, row["key"], row["to_email"], row["subject"], row["email_body"]) == "pending":
            return  # Gmail is not available


def _run_agents(conn: sqlite3.Connection, box: Toolbox, tokens: Counter[str]) -> None:
    """One agent searches and handles the first batch; a fresh one handles each further batch."""
    box.searching = can_search(conn)
    if box.searching:
        queries = "\n".join(f"{number}: {query}" for number, query in enumerate(box.cfg.queries))
        message = f"Run the hourly search. QUERIES:\n{queries}"
    else:
        is_expired = db.get_state(conn, "linkedin") == "expired"
        reason = "the LinkedIn sign-in has expired" if is_expired else "LinkedIn searching is paused"
        logger.info("No search in this run, because %s; only stored posts are handled", reason)
        message = box.next_batch()
    while message:
        if not _run_agent(conn, box, message, tokens):
            return
        if box.out_of_time():  # undecided posts stay new for the next run
            box.warnings.append(f"The run was stopped after {RUN_LIMIT // 60} minutes; the next one continues.")
            return
        box.close_batch()
        if box.searching and not box.search_stopped:
            box.warnings += [f"Query not searched: {box.cfg.queries[number]}" for number in box.unsearched()]
        box.searching = False
        message = box.next_batch()


def _run_agent(conn: sqlite3.Connection, box: Toolbox, message: str, tokens: Counter[str]) -> bool:
    """False if the LLM failed; undecided posts then stay new for the next run."""
    for attempt in (1, 2):
        try:
            agent.run_agent(box.cfg, box.tools(), message, box.is_done, tokens)
            return True
        except Exception as e:
            kind = agent.failure_kind(e)
            logger.exception("The agent failed (%s)", kind)
            if attempt == 1 and _refreshed(box.cfg, kind, e):
                if box.batch:  # the search is over; continue with what is still undecided
                    message = box.next_batch()
                if message:
                    continue
                return True
            _llm_failed(conn, box, kind, e)
            return False
    return False


def _refreshed(cfg: Config, kind: str, error: Exception) -> bool:
    if kind != "expired" or isinstance(error, chatgpt.LoginExpired):
        return False
    if cfg.llm_provider == "chatgpt" and chatgpt.is_oauth():
        refresh = chatgpt.access_token
    elif cfg.llm_provider == "claude" and claude.is_oauth():
        refresh = claude.access_token
    else:
        return False
    try:
        refresh(force=True)
    except Exception:
        logger.exception("The %s token could not be refreshed", cfg.llm_provider)
        return False
    return True


def _llm_failed(conn: sqlite3.Connection, box: Toolbox, kind: str, error: Exception) -> None:
    if kind == "expired":
        db.set_state(conn, "llm", "expired")
        add_alert(conn, "Your LLM login stopped working, so Antar cannot search or apply. Run: antar setup llm")
    elif kind == "limit":
        if box.cfg.llm_provider == "chatgpt":
            place = "chatgpt.com/settings/usage" if chatgpt.is_oauth() else "platform.openai.com/usage"
        else:
            place = "claude.ai/settings/usage" if claude.is_oauth() else "platform.claude.com"
        box.warnings.append(f"The LLM usage limit was reached, so some hours were not searched. See https://{place}")
    else:
        box.warnings.append(f"The LLM did not answer ({type(error).__name__}); Antar tries again every hour.")


def _counts(conn: sqlite3.Connection, start: datetime) -> dict[str, int]:
    query = "SELECT status, count(*) FROM posts WHERE updated_at >= ? GROUP BY status"
    return dict(tuple(row) for row in conn.execute(query, (db.iso(start),)))


def _summary(counts: dict[str, int], tokens: Counter[str], box: Toolbox) -> str:
    listed = ", ".join(f"{number} {status}" for status, number in counts.items()) or "nothing new"
    text = f"{listed}; {tokens['input']:,} input and {tokens['output']:,} output tokens"
    if cvs := mail.cv_counts(box.cvs):
        text += f"; CVs written: {cvs}"
    return "\n".join([text, *(f"Warning: {warning}" for warning in box.warnings)])


def send_alert(conn: sqlite3.Connection, cfg: Config) -> None:
    if not (text := db.get_state(conn, "alert")):
        return
    try:
        mail.notify(cfg, "action needed", text)
    except (mail.NotSent, mail.DeliveryUnknown) as e:
        logger.warning("Alert not sent, trying again later: %s", e)
        return
    db.set_state(conn, "alert", "")


def status(cfg: Config) -> str:
    """Last run, today's numbers and the health of each login."""
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    with db.connect() as conn:
        last_run = db.get_state(conn, "last_run")
        when = f"{datetime.fromisoformat(last_run).astimezone():%d %b %H:%M}" if last_run else "never"
        today = _counts(conn, midnight)
        applying = f"asks first, {db.waiting(conn)} waiting (antar ui)" if cfg.ask_before_applying else "automatic"
        lines = [
            f"Last run:  {when}  {db.get_state(conn, 'last_run_summary')}".rstrip(),
            f"Today:     {', '.join(f'{number} {status}' for status, number in today.items()) or 'no posts'}",
            f"Now:       {running.current() or 'no job is running'}",
            f"Schedule:  {'on' if schedule.is_on() else 'off. Run: antar schedule on'}",
            f"Applying:  {applying}",
            f"LLM:       {cfg.llm_provider} {cfg.llm_model}: {_llm_health(cfg)}",
            f"Gmail:     {_gmail_health()}",
            f"LinkedIn:  {_linkedin_health(conn)}",
        ]
    return "\n".join(lines + [f"Problem:   {problem}" for problem in config.problems(cfg)])


def _llm_health(cfg: Config) -> str:
    try:
        with config.lock():
            models = (claude if cfg.llm_provider == "claude" else chatgpt).list_models()
    except config.Busy:
        return "in use now, so it was not checked"
    except chatgpt.LoginExpired as e:
        return f"{e}. Run: antar setup llm"
    except httpx.HTTPStatusError as e:
        return f"refused (HTTP {e.response.status_code}). Run: antar setup llm"
    except (httpx.HTTPError, RuntimeError) as e:
        return f"not reachable ({type(e).__name__})"
    return "ok" if cfg.llm_model in models else "the chosen model is no longer available. Run: antar setup llm"


def _gmail_health() -> str:
    try:
        mail.check_login()
    except UserError as e:
        return str(e)
    return "ok"


def _linkedin_health(conn: sqlite3.Connection) -> str:
    """From saved state only, so that checking causes no LinkedIn traffic."""
    warnings = [w for w in mail.session_warnings(conn) if "LinkedIn" in w]
    if warnings:
        return " ".join(warnings)
    return "ok" if db.get_state(conn, "linkedin") else "not signed in. Run: antar setup linkedin"
