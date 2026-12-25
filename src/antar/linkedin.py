"""Read-only LinkedIn post search in the user's own signed-in browser.

Modified from mcp-server-linkedin v4.33.0 (commit 8f12c5c), Copyright 2025-2026 Daniel Sticker,
Apache License 2.0 (see LICENSE-APACHE and NOTICE). Changes: reduced to post search and manual
sign-in, ported to the synchronous API, "Load more" and permalink fixes, stops on throttled pages, post URNs
read per search result, time limits.
"""

import logging
import re
import shlex
import subprocess
import sys
import threading
import time
from asyncio.subprocess import Process
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from urllib.parse import quote_plus, urlsplit
from weakref import WeakSet

from patchright.sync_api import Browser, BrowserContext, Error, Page, Playwright, Request, Response, sync_playwright

from antar import config, window

HOME_URL = "https://www.linkedin.com/feed/"
LOGIN_URL = "https://www.linkedin.com/login"
LOGIN_TIMEOUT = 600
CLICKS_PER_PAGE = 5
# Seconds
START_LIMIT = 90
CLOSE_LIMIT = 30
QUERY_LIMIT = 180
LOAD_MORE_LIMIT = 90  # leaves enough of QUERY_LIMIT to read the results
BODY_WAIT = 5

_HOST = re.compile(r"^(?:[a-z0-9-]+\.)*linkedin\.com$")
_BLOCKED_PATHS = ("/checkpoint", "/challenge", "/uas/consumer-email-challenge")
_SIGNED_OUT_PATHS = ("/login", "/authwall", "/uas/login")
_SIGNED_OUT_TITLES = ("linkedin login", "sign in | linkedin")
_PAUSED = re.compile(r"unusual search traffic|search activity on your account has been paused", re.I)
_THROTTLED = re.compile(r"too many requests|rate limit|slow down|try again later", re.I)
_LOAD_MORE = re.compile(r"^\s*(Load more|Show more results)\s*$", re.I)
_PERMALINK = re.compile(
    r"linkedin\.com(?:\\u002[fF]|/)posts(?:\\u002[fF]|/)"
    r"(?P<slug>[A-Za-z0-9_-]+?-(?:ugcPost|activity|share)-\d+-[A-Za-z0-9_-]+)"
)
_READABLE = ("text/html", "application/json", "application/vnd.linkedin.normalized+json")
_PAGINATION_PATH = "/rsc-action/actions/pagination"
# Each result's text with its own URN. A post that embeds another one names two URNs and is left out: never guess.
_POST_URNS = r"""() => {
  const main = document.querySelector('main');
  const posts = new Map();
  for (const element of main?.querySelectorAll('[data-urn],[data-id]') ?? []) {
    const urn = [element.dataset.urn, element.dataset.id].find(
      value => /^urn:li:(activity|share|ugcPost):\d+$/.test(value ?? ''));
    if (!urn) continue;
    const count = node => node.innerText.split('Feed post').length - 1;
    let post = element;
    while (post.parentElement !== main && count(post.parentElement) <= 1) post = post.parentElement;
    if (count(post) === 1) posts.set(post, (posts.get(post) ?? new Set()).add(urn));
  }
  return [...posts].filter(([, urns]) => urns.size === 1).map(([post, urns]) => [post.innerText, [...urns][0]]);
}"""
_FOOTER = [
    re.compile(r"^About\n+(?:Accessibility|Talent Solutions)", re.M),
    re.compile(r"^(?:More profiles for you|Explore premium profiles)$", re.M),
    re.compile(
        r"^(?:Careers|Privacy & Terms|Questions\?|Select language)\n+"
        r"(?:Privacy & Terms|Questions\?|Select language|Advertising|Ad Choices|[A-Za-z]+ \([A-Za-z]+\))",
        re.M,
    ),
]

logger = logging.getLogger(__name__)
_stopped: WeakSet = WeakSet()  # the drivers that a time limit has ended


class SessionExpired(Exception):
    """LinkedIn asks the user to sign in again."""


class Blocked(Exception):
    """LinkedIn shows a checkpoint, restriction or throttling page. Never try to pass it."""


class TimedOut(Error):
    """A step took too long, so its browser was closed."""


def _driver(target: Playwright | Browser | BrowserContext | Page) -> Process:
    return target._impl_obj._connection._transport._proc  # there is no public way to it


@contextmanager
def time_limit(target: Playwright | Browser | BrowserContext | Page, seconds: float, step: str) -> Iterator[None]:
    """Stop the browser if the step takes longer.

    Many Playwright calls wait forever, and only the thread that waits may use Playwright. So a timer ends the driver
    process: the waiting call then fails, and the browser closes because its driver is gone.
    """
    driver = _driver(target)
    timed_out = threading.Event()

    def stop() -> None:
        timed_out.set()
        _stopped.add(driver)
        logger.warning("%s took longer than %g s; stopping the browser", step, seconds)
        try:
            if sys.platform == "win32":  # Chromium could live on for a moment and keep the profile
                command = ["taskkill", "/T", "/F", "/PID", str(driver.pid)]
                subprocess.run(command, timeout=10, **window.hidden())
        finally:
            with suppress(ProcessLookupError):
                driver.kill()

    timer = threading.Timer(seconds, stop)
    timer.daemon = True
    timer.start()
    try:
        yield
    except Exception as e:
        if not timed_out.is_set():
            raise
        raise TimedOut(f"{step} took longer than {seconds:g} s") from e
    finally:
        timer.cancel()
    if timed_out.is_set():  # it ended in the same moment, but its browser is gone
        raise TimedOut(f"{step} took longer than {seconds:g} s")


@contextmanager
def _logged(step: str) -> Iterator[None]:
    """A step that never ends is then the last line in the log."""
    logger.info("%s...", step)
    start = time.monotonic()
    yield
    logger.info("%s: done in %.1f s", step, time.monotonic() - start)


def install_browser() -> None:
    command = [sys.executable, "-m", "patchright", "install", "chromium", "--no-shell"]
    if subprocess.run(command).returncode != 0:
        raise config.UserError(
            "Chromium could not be installed. Check your connection and try again.", "browser_install"
        )


def set_up_browser() -> None:
    """Install Chromium and, on Linux after asking, the system libraries it needs."""
    install_browser()
    if sys.platform != "linux" or not (problem := _start_problem()):
        return
    command = [sys.executable, "-m", "patchright", "install-deps", "chromium"]
    listing = subprocess.run([*command, "--dry-run"], capture_output=True, text=True)
    packages = re.findall(r"^  (\S+)$", listing.stdout, re.M) if listing.returncode else []
    print("Antar searches LinkedIn with its own Chromium, which does not start because system libraries are missing.")
    if not packages:  # not Debian or Ubuntu
        missing = sorted(set(re.findall(r"lib[\w.+-]+\.so[\w.]*", problem)))
        print(f"Install them with your package manager: {', '.join(missing) or problem.strip()[:300]}")
        return
    print(f"Missing packages: {', '.join(packages)}")
    if sys.stdin and sys.stdin.isatty():
        answer = input("Install them now? This needs the password of this computer [y/N] ")
        if answer.strip().lower() in ("y", "yes") and subprocess.run(command).returncode == 0 and not _start_problem():
            print("Chromium works now.")
            return
    print(f"Searching will not work until you run this command:\n  {shlex.join(command)}")


def _start_problem() -> str:
    """Trying is the only sure test: the list of packages also has some that Chromium can start without."""
    try:
        with sync_playwright() as playwright:
            playwright.chromium.launch(channel="chromium").close()
    except Error as e:
        logger.warning("Chromium does not start: %s", e)
        return str(e)
    return ""


@contextmanager
def open_browser(headless: bool = True) -> Iterator[BrowserContext]:
    """Open the saved profile, hidden unless the user must sign in. Must be closed in the thread that opened it."""
    config.ensure_home()
    with sync_playwright() as playwright:
        with _logged("Starting the browser"), time_limit(playwright, START_LIMIT, "Starting the browser"):
            context = playwright.chromium.launch_persistent_context(
                config.HOME / "browser",
                channel="chromium",
                headless=headless,
                locale="en-US",
                **({} if headless else {"no_viewport": True}),
            )
        try:
            yield context
        finally:
            try:
                with _logged("Closing the browser"), time_limit(context, CLOSE_LIMIT, "Closing the browser"):
                    context.close()
            except Exception as e:  # what was read is still good
                # A driver that is gone gives a plain Exception until Playwright has noticed its end (seen on Windows).
                if not isinstance(e, Error) and _driver(context) not in _stopped:
                    raise
                logger.info("The browser did not close normally: %s", e)


def is_signed_in(context: BrowserContext) -> bool:
    return any(cookie["name"] == "li_at" for cookie in context.cookies(HOME_URL))


def _is_linkedin(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.username is None and bool(_HOST.match(parts.hostname or ""))


def _under(path: str, routes: tuple[str, ...]) -> bool:
    return any(path == route or path.startswith(route + "/") for route in routes)


def check_page(page: Page) -> None:
    """Raise if this is not a normal signed-in LinkedIn page."""
    path = urlsplit(page.url).path.rstrip("/")
    if path.endswith("/login-restriction") or _under(path, _BLOCKED_PATHS):
        raise Blocked(f"LinkedIn shows a security check ({path})")
    if _under(path, _SIGNED_OUT_PATHS) or page.title().strip().lower().startswith(_SIGNED_OUT_TITLES):
        raise SessionExpired("LinkedIn shows the sign-in page")
    if page.locator("#rememberme-div").count():
        raise SessionExpired("LinkedIn asks who is signing in")
    if not _is_linkedin(page.url):
        raise RuntimeError(f"Unexpected page outside LinkedIn: {urlsplit(page.url).hostname}")
    body = page.evaluate("document.body ? document.body.innerText : ''")
    # Only text before the first post: a post may quote the same words.
    if _PAUSED.search(body.split("Feed post")[0]):
        raise Blocked("LinkedIn paused searching for this account")
    if len(body) < 2000 and not page.locator("main").count() and _THROTTLED.search(body):
        raise Blocked("LinkedIn asks to slow down")


def search_url(query: str) -> str:
    return (
        f"https://www.linkedin.com/search/results/content/?keywords={quote_plus(query)}&origin=FACETED_SEARCH"
        "&datePosted=%5B%22past-24h%22%5D&sortBy=%5B%22date_posted%22%5D"
    )


def search_posts(page: Page, query: str, max_pages: int) -> tuple[str, list[tuple[str, str]], list[str]]:
    """Return the visible text of the newest results, (text, URN) of posts that name one, and the permalink slugs."""
    responses: list[Response] = []
    ended: set[Request] = set()

    def remember(response: Response) -> None:
        responses.append(response)

    def remember_end(request: Request) -> None:
        ended.add(request)

    page.on("response", remember)
    page.on("requestfinished", remember_end)
    page.on("requestfailed", remember_end)
    try:
        try:
            with _logged("Opening the result page"):
                page.goto(search_url(query), wait_until="domcontentloaded", timeout=30_000)
        except Error:
            _check_status(responses)  # an empty 429 page is a navigation error
            raise
        _check(page, responses)
        try:
            page.wait_for_function("(document.querySelector('main')?.innerText || '').length > 100", timeout=10_000)
        except Error:
            logger.info("The result page stayed almost empty")
        _check(page, responses)
        with _logged("Loading more results"):
            clicks = _load_more(page, responses, max_pages * CLICKS_PER_PAGE)
        with _logged("Reading the results"):
            text = page.evaluate("document.querySelector('main')?.innerText || ''")
            urns = [(post, urn) for post, urn in page.evaluate(_POST_URNS)]
        with _logged("Reading the permalinks"):
            slugs = _permalinks(page, responses, ended)
    finally:
        page.remove_listener("response", remember)
        page.remove_listener("requestfinished", remember_end)
        page.remove_listener("requestfailed", remember_end)
    logger.info("LinkedIn page read: %d clicks of at most %d", clicks, max_pages * CLICKS_PER_PAGE)
    return _strip_footer(text), urns, slugs


def _check_status(responses: list[Response]) -> None:
    for response in responses:
        is_page = response.request.resource_type == "document" or _PAGINATION_PATH in response.url
        if response.status in (429, 999) and is_page and _is_linkedin(response.url):
            raise Blocked(f"LinkedIn answered HTTP {response.status}")


def _check(page: Page, responses: list[Response]) -> None:
    _check_status(responses)
    check_page(page)


def _load_more(page: Page, responses: list[Response], limit: int) -> int:
    button = page.locator("main button").filter(has_text=_LOAD_MORE).first
    deadline = time.monotonic() + LOAD_MORE_LIMIT
    for click in range(limit):
        if time.monotonic() > deadline:
            logger.info("Loading more took too long; keeping the results so far")
            return click
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(500)
        if not button.count() or not button.is_visible():
            return click
        try:
            button.click(timeout=3_000)
        except Error:
            logger.info("'Load more' could not be clicked; keeping the results so far")
            return click
        page.wait_for_timeout(1_500)
        _check(page, responses)
    return limit


def _may_have_permalinks(response: Response) -> bool:
    content_type = response.headers.get("content-type", "")
    is_pagination = content_type.startswith("application/octet-stream") and _PAGINATION_PATH in response.url
    return _is_linkedin(response.url) and (content_type.startswith(_READABLE) or is_pagination)


def _permalinks(page: Page, responses: list[Response], ended: set[Request]) -> list[str]:
    """`body()` waits without a limit until the request ends, which a stream may never do. So it is asked only then."""
    sources = [page.content()]
    wanted = [response for response in responses if _may_have_permalinks(response)]
    deadline = time.monotonic() + BODY_WAIT
    while any(response.request not in ended for response in wanted) and time.monotonic() < deadline:
        page.wait_for_timeout(250)
    for response in wanted:
        if response.request not in ended:
            logger.info("Skipping a response that is still open: %s", urlsplit(response.url).path)
            continue
        try:
            sources.append(response.body().decode("utf-8", "replace"))
        except Error:
            logger.debug("A LinkedIn response body was no longer available")
    return list(dict.fromkeys(m["slug"] for source in sources for m in _PERMALINK.finditer(source)))


def _strip_footer(text: str) -> str:
    starts = [match.start() for pattern in _FOOTER if (match := pattern.search(text))]
    return text[: min(starts, default=len(text))].strip()


def sign_in() -> None:
    """Open LinkedIn and wait until the user has signed in themselves."""
    with open_browser(headless=False) as context:
        context.clear_cookies(name="li_at")
        page = context.pages[0] if context.pages else context.new_page()
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60_000)
            deadline = time.monotonic() + LOGIN_TIMEOUT
            # A captcha or identity check may appear here; the user completes it in the window.
            while not is_signed_in(context):
                if time.monotonic() > deadline:
                    raise config.UserError("LinkedIn sign-in timed out. Please try again.", "linkedin_timeout")
                if not context.pages:
                    raise config.UserError("The LinkedIn window was closed before you signed in.", "linkedin_closed")
                context.pages[-1].wait_for_timeout(1_000)
            page = context.pages[-1]
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60_000)
            check_page(page)
        except (SessionExpired, Blocked) as e:
            raise config.UserError(
                f"{e}. Finish it in your normal browser, then try again.", "linkedin_check"
            ) from e
        except Error as e:
            raise config.UserError(
                "The LinkedIn window was closed or did not load. Please try again.", "linkedin_closed"
            ) from e
