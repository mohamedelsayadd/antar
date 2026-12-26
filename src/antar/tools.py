"""The agent's three tools. Every hard limit lives here, whatever the model asks for."""

import functools
import json
import logging
import random
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from antar import config, db, guard, linkedin, mail, posts, tailor
from antar.config import Config
from antar.running import RUN_LIMIT

MAX_CV_CHARS = 12_000
MAX_TAILOR_SECONDS = 600  # in one run; later emails get the original CV
SEARCH_HELP = (
    "Search LinkedIn posts from the last 24 hours. `queries` are numbers from the QUERIES list; pass all of them in "
    "one call. Returns the candidate's profile and only new posts, or says there are none."
)
RECORD_HELP = (
    "Record link or skip for posts. Call once with every post you will not email. `reason` is one short, plain line "
    "for the candidate. For link it says why the job fits and how to apply, such as 'Remote AI Engineer, worldwide. "
    "Apply through their form.' Never put a URL in it. `apply_url` is the address where the candidate applies, copied "
    "exactly from the post text; leave it empty if the post has none."
)
SEND_HELP = (
    "Send one application email with the CV attached. `to` must be an address listed for that post. `evidence` holds "
    "an exact quote from the profile or CV for each claim in the body. Returns sent, queued, refused, or problems to "
    "fix; you may fix and retry once. `reason` says in one line why the job fits."
)

logger = logging.getLogger(__name__)


class Decision(BaseModel):
    post_id: str
    decision: Literal["link", "skip"]
    reason: str
    role: str = ""
    company: str = ""
    apply_url: str = ""


def add_alert(conn: sqlite3.Connection, text: str) -> None:
    db.set_state(conn, "alert", "\n".join(filter(None, [db.get_state(conn, "alert"), text])))


def can_search(conn: sqlite3.Connection) -> bool:
    in_cooldown = db.get_state(conn, "cooldown_until") > db.iso(datetime.now(UTC))
    return not in_cooldown and db.get_state(conn, "linkedin") != "expired"


def deliver(conn: sqlite3.Connection, cfg: Config, key: str, to: str, subject: str, body: str) -> str:
    """Send one application and return the post's new status."""
    cv, kind = tailor.attachment(cfg, db.get_post(conn, key))
    message = mail.application(cfg, to, subject, body, cv)
    try:
        # Written before sending: a crash can lose an email, but never send it twice.
        db.update_post(conn, key, status="sending", recipient=to, sent_at=db.iso(datetime.now(UTC)), cv=kind)
    except sqlite3.IntegrityError:
        db.update_post(conn, key, status="skipped", reason="already applied")
        return "skipped"
    try:
        mail.send(message)
    except mail.NotSent as e:
        logger.warning("Email for post %s not sent: %s", key, e)
        db.update_post(conn, key, status="pending", reason=str(e), recipient=None, sent_at=None)
        return "pending"
    except mail.DeliveryUnknown as e:
        logger.warning("Email for post %s may not have arrived: %s", key, e)
        db.update_post(conn, key, status="failed", reason="delivery unknown")
        return "failed"
    db.update_post(conn, key, status="applied", reason="")
    logger.info("Email for post %s sent", key)
    return "applied"


def already_applied(conn: sqlite3.Connection, cfg: Config, to: str, company: str, role: str) -> str:
    """Why this application would be a repetition, or an empty string."""
    if db.address_used(conn, to):
        return "already applied"
    if db.applied_to_job(conn, company, role, cfg.same_job_days):
        return "already applied to this job"
    return ""


def under_daily_cap(conn: sqlite3.Connection, cfg: Config) -> bool:
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.sent_since(conn, midnight) < cfg.max_emails_per_day


class Toolbox:
    """The tools and progress of one run."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.cv = (config.HOME / "cv.txt").read_text(encoding="utf-8")
        self.searching = False
        self.searched: set[int] = set()
        self.search_stopped = False
        self.browser_closed = False
        self.batch: list[str] = []
        self.warnings: list[str] = []
        self.cvs: Counter[str] = Counter()  # tailored CVs and fallbacks
        self._deadline = time.monotonic() + RUN_LIMIT
        self._tailor_seconds = 0.0
        self._rewrites: set[str] = set()
        self._lock = threading.Lock()  # the model may call tools in parallel

    def tools(self) -> list[BaseTool]:
        def tool(function: Callable[..., str], description: str) -> BaseTool:
            @functools.wraps(function)
            def one_at_a_time(*args: object, **kwargs: object) -> str:
                with self._lock:
                    if self.out_of_time():
                        return "Refused: the time of this run is over."
                    return function(*args, **kwargs)

            return StructuredTool.from_function(one_at_a_time, description=description)

        found = [tool(self.record_decisions, RECORD_HELP), tool(self.send_email, SEND_HELP)]
        return [tool(self.search_linkedin, SEARCH_HELP), *found] if self.searching else found

    # Progress

    def out_of_time(self, needed: float = 0) -> bool:
        return time.monotonic() + needed > self._deadline

    def unsearched(self) -> list[int]:
        return [number for number in range(len(self.cfg.queries)) if number not in self.searched]

    def open_posts(self) -> list[str]:
        with db.connect() as conn:
            return [key for key in self.batch if db.get_post(conn, key)["status"] == "new"]

    def is_done(self) -> bool:
        if self.out_of_time():
            return True
        search_finished = not self.searching or self.search_stopped or not self.unsearched()
        return search_finished and not self.open_posts()

    def next_batch(self) -> str:
        """Start a new batch from the stored posts; empty if none is left."""
        self.batch = []
        return self._add_to_batch()

    def close_batch(self) -> None:
        """The user still sees posts the agent did not decide, and the run always ends."""
        with db.connect() as conn:
            for key in self.open_posts():
                db.update_post(conn, key, status="link", reason="no decision")

    def _add_to_batch(self) -> str:
        is_first = not self.batch
        places = self.cfg.agent_batch_size - len(self.open_posts())
        with db.connect() as conn:
            rows = [row for row in db.with_status(conn, "new") if row["key"] not in self.batch][:places]
        if not rows:
            return ""
        self.batch += [row["key"] for row in rows]
        result: dict[str, object] = {}
        if is_first:
            result["profile"] = guard.visible_profile(self.cfg)
            result["cv"] = guard.visible_cv(self.cfg, self.cv)[:MAX_CV_CHARS]
        result["posts"] = [self._post_view(row) for row in rows]
        return json.dumps(result, ensure_ascii=False)

    def _post_view(self, row: sqlite3.Row) -> dict[str, object]:
        return {
            "post_id": row["key"],
            "author": row["author"],
            "headline": row["headline"],
            "age": row["age"],
            "emails": self._recipients(row),
            "requested": guard.requested(self.cfg, row["body"]),
            "text": row["body"][: self.cfg.post_max_chars],
        }

    def _recipients(self, row: sqlite3.Row) -> list[str]:
        own = {self.cfg.email.lower(), config.load_secrets().get("gmail_address", "").lower()}
        found = dict.fromkeys(address.lower() for address in posts.EMAIL.findall(row["body"]))
        return [address for address in found if address not in own]

    # Tools

    def search_linkedin(self, queries: list[int]) -> str:
        unknown = [number for number in queries if number not in range(len(self.cfg.queries))]
        if unknown:
            return f"Refused: {unknown} are not in the QUERIES list. Only the user's own queries can be searched."
        with db.connect() as conn:
            if self.search_stopped or not can_search(conn):
                return "Refused: LinkedIn searching is paused. Do not search again."
        todo = [number for number in dict.fromkeys(queries) if number not in self.searched]
        if not todo:
            return "Refused: these queries were already searched in this run."
        random.shuffle(todo)
        logger.info("Search order: %s, at most %d pages each", todo, self.cfg.max_pages)
        try:
            while todo and not self.search_stopped:
                with linkedin.open_browser() as context:
                    self._search_all(context, todo)
        except linkedin.Error as e:
            logger.exception("The browser failed")
            self.warnings.append(f"The browser failed ({type(e).__name__}). Run: antar setup linkedin")
            self.search_stopped = True
        notes = ""
        if self.search_stopped:
            notes = " LinkedIn searching stopped. Do not search again."
        elif self.unsearched():
            notes = f" Queries not searched yet: {self.unsearched()}."
        return (self._add_to_batch() or "No new posts.") + notes

    def _search_all(self, context: linkedin.BrowserContext, todo: list[int]) -> None:
        """Take queries from `todo` until it is empty, the search must stop, or the browser closes."""
        with linkedin.time_limit(context, linkedin.START_LIMIT, "Opening a page"):
            if not linkedin.is_signed_in(context):
                self._session_expired("no sign-in cookie")
                return
            page = context.new_page()
        while todo:
            pause = random.uniform(*self.cfg.query_sleep_seconds) if self.searched else 0
            if self.out_of_time(pause + linkedin.QUERY_LIMIT):
                self.search_stopped = True
                self.warnings.append("There was no time left for every query, so Antar stopped searching in this run.")
                return
            number = todo.pop(0)
            if pause:
                logger.info("Waiting %.1f s before the next query", pause)
                time.sleep(pause)
            self.searched.add(number)
            query = self.cfg.queries[number]
            try:
                with linkedin.time_limit(page, linkedin.QUERY_LIMIT, f"Query {number}"):
                    text, urns, slugs = linkedin.search_posts(page, query, self.cfg.max_pages)
            except linkedin.SessionExpired as e:
                self._session_expired(str(e))
                return
            except linkedin.Blocked as e:
                self._blocked(str(e))
                return
            except Exception as e:  # one failed query must not end the run
                logger.exception("Query %d failed", number)
                self.warnings.append(f"Query failed ({type(e).__name__}): {query}")
                if isinstance(e, linkedin.TimedOut) or page.is_closed():
                    self._page_closed()
                    return
                continue
            self._store(query, text, urns, slugs)

    def _page_closed(self) -> None:
        """The browser is opened again once in a run."""
        if self.browser_closed:
            self.search_stopped = True
            self.warnings.append("The browser closed twice, so Antar stopped searching in this run.")
        self.browser_closed = True

    def _store(self, query: str, text: str, urns: list[tuple[str, str]], slugs: list[str]) -> None:
        found = posts.parse_posts(text)
        links = posts.links_by_key(urns)
        if not found and "no results" not in text.lower():
            self.warnings.append(f"No posts recognised for: {query}. LinkedIn's language must be English.")
        added = rejected = 0
        with db.connect() as conn:
            for post in found:
                reason = posts.reject_reason(post, self.cfg)
                link = links.get(post["key"]) or posts.match_link(post, slugs)
                row = {**post, "query": query, "link": link}
                if db.add_post(conn, row, "skipped" if reason else "new", reason):
                    added += 1
                    rejected += bool(reason)
        logger.info("Query '%s': %d posts, %d not seen before, %d rejected", query, len(found), added, rejected)

    def _session_expired(self, detail: str) -> None:
        logger.warning("LinkedIn session expired: %s", detail)
        self.search_stopped = True
        with db.connect() as conn:
            db.set_state(conn, "linkedin", "expired")
            add_alert(conn, "Your LinkedIn sign-in expired, so Antar stopped searching. Run: antar login linkedin")

    def _blocked(self, detail: str) -> None:
        logger.warning("LinkedIn search stopped: %s", detail)
        self.search_stopped = True
        until = datetime.now(UTC) + timedelta(hours=self.cfg.cooldown_hours)
        with db.connect() as conn:
            db.set_state(conn, "cooldown_until", db.iso(until))
            add_alert(
                conn,
                f"{detail}. Antar stopped and will not search until {until.astimezone():%d %b %H:%M}. "
                "Open LinkedIn in your normal browser to see if it needs something from you.",
            )

    def _open_post(self, conn: sqlite3.Connection, post_id: str) -> sqlite3.Row | None:
        row = db.get_post(conn, post_id) if post_id in self.batch else None
        return row if row and row["status"] == "new" else None

    def record_decisions(self, decisions: list[Decision]) -> str:
        refused = []
        with db.connect() as conn:
            for item in decisions:
                row = self._open_post(conn, item.post_id)
                if not row:
                    refused.append(item.post_id)
                    continue
                db.update_post(
                    conn, item.post_id, status="link" if item.decision == "link" else "skipped",
                    reason=item.reason[:200], role=item.role[:100], company=item.company[:100],
                    apply_url=item.apply_url if posts.has_url(row["body"], item.apply_url) else "",
                )  # fmt: skip
                logger.info("Post %s: %s (%s)", item.post_id, item.decision, item.reason[:200])
        saved = f"Saved {len(decisions) - len(refused)}."
        return f"{saved} Refused, unknown or already decided: {refused}" if refused else saved

    def _tailor(self, key: str, role: str, post: str) -> str:
        """Write the CV for this post. Whatever goes wrong, the application continues with the original."""
        if not self.cfg.tailor_cv:
            return ""
        start = time.monotonic()
        try:
            if self._tailor_seconds > MAX_TAILOR_SECONDS:
                raise tailor.TailorError("Tailoring took too long in this run")
            tailor.create(self.cfg, key, role, post)
            kind = "tailored"
        except Exception as e:
            reason = str(e) if isinstance(e, tailor.TailorError) else type(e).__name__  # others may quote the CV
            logger.warning("Post %s gets the original CV: %s", key, reason)
            kind = "fallback"
        self._tailor_seconds += time.monotonic() - start
        self.cvs[kind] += 1
        return kind

    def send_email(
        self,
        post_id: str,
        to: str,
        role: str,
        company: str,
        subject: str,
        body: str,
        evidence: list[str],
        reason: str = "",
    ) -> str:
        with db.connect() as conn:
            row = self._open_post(conn, post_id)
            if not row:
                return "Refused: this post is unknown or already decided."
            to = to.strip().lower()
            if to not in self._recipients(row):
                return "Refused: `to` is not an address listed for this post."
            db.update_post(conn, post_id, role=role[:100], company=company[:100])
            if repeated := already_applied(conn, self.cfg, to, company, role):
                db.update_post(conn, post_id, status="skipped", reason=repeated)
                return f"Skipped: {repeated}."
            if found := guard.problems(self.cfg, self.cv, row["body"], subject, body, evidence):
                logger.info("Email for post %s refused by the guard: %d problems", post_id, len(found))
                if post_id in self._rewrites:
                    db.update_post(conn, post_id, status="link", reason="failed safety check")
                    return "Refused twice. The user will apply to this post themselves."
                self._rewrites.add(post_id)
                return "Not sent. Fix these problems and retry once: " + "; ".join(found)
            cv = self._tailor(post_id, role, row["body"])
            db.update_post(conn, post_id, to_email=to, subject=subject, email_body=body, cv=cv)
            if self.cfg.ask_before_applying:
                db.update_post(conn, post_id, status="pending", approval="waiting", reason=reason[:200])
                logger.info("Email for post %s waits for approval", post_id)
                return "Saved. The user decides whether it is sent."
            if not under_daily_cap(conn, self.cfg):
                db.update_post(conn, post_id, status="pending", reason="daily limit")
                return "Queued: the daily limit is reached."
            status = deliver(conn, self.cfg, post_id, to, subject, body)
        return {
            "applied": "Sent.",
            "pending": "Queued: Gmail is not available now.",
            "failed": "Delivery is unknown. Do not retry.",
            "skipped": "Skipped: already applied.",
        }[status]
