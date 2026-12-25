import time
from urllib.parse import parse_qs, urlsplit

import pytest

from antar import config, db, linkedin, posts, wizard

POSTS = "".join(f"<div>Feed post<br>Author {n}<br>1h •<br>We are hiring AI Engineer {n}</div>" for n in range(4))
MORE = """<button onclick="fetch('/flagship-web/rsc-action/actions/pagination?n=1').then(r => r.text())
.then(() => { const d = document.createElement('div'); d.innerText = 'Feed post\\nMore\\n1h •\\nLoaded later';
this.before(d); })">Load more</button>"""
FOOTER = "<p>About</p><p>Accessibility</p><p>Talent Solutions</p>"
SLUG = "author_hiring-ai-engineer-activity-7300000000000000001-AbCd"


def html(body, title="Search | LinkedIn"):
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


@pytest.fixture(scope="module")
def context(tmp_path_factory):
    """One real browser for the whole file; it can reach nothing outside the fake site."""
    patch = pytest.MonkeyPatch()
    patch.setattr(config, "HOME", tmp_path_factory.mktemp("browser-home"))
    with linkedin.open_browser() as context:
        yield context
    patch.undo()


@pytest.fixture
def site(context, monkeypatch):
    """Serve `pages` by path; every other request is blocked."""
    pages, requests = {}, []

    def handle(route):
        path = urlsplit(route.request.url).path
        requests.append(route.request.url)
        if path in pages:
            route.fulfill(**{"status": 200, "content_type": "text/html", **pages[path]})
        else:
            route.abort()

    context.route("**/*", handle)
    original = linkedin.Page.wait_for_timeout
    monkeypatch.setattr(linkedin.Page, "wait_for_timeout", lambda self, ms: original(self, min(ms, 100)))
    page = context.new_page()
    yield page, pages, requests
    page.close()
    context.unroute("**/*")


SEARCH = "/search/results/content/"


def test_search_reads_posts_and_links_within_the_click_budget(site):
    page, pages, requests = site
    pages[SEARCH] = {"body": html(f"<main>{POSTS}{MORE}{FOOTER}</main>")}
    pages["/flagship-web/rsc-action/actions/pagination"] = {
        "content_type": "application/octet-stream",
        "body": f'"https:\\u002F\\u002Fwww.linkedin.com\\u002Fposts\\u002F{SLUG}"',
    }
    text, _, slugs = linkedin.search_posts(page, 'hiring "AI Engineer"', max_pages=1)
    assert text.count("Feed post") == 4 + 5 and "Loaded later" in text and "Talent Solutions" not in text
    assert slugs == [SLUG]
    assert sum("pagination" in url for url in requests) == 5
    query = parse_qs(urlsplit(requests[0]).query)
    assert query["keywords"] == ['hiring "AI Engineer"']
    assert query["datePosted"] == ['["past-24h"]'] and query["sortBy"] == ['["date_posted"]']


@pytest.mark.parametrize("path", ["/checkpoint/challenge/x", "/checkpoint", "/uas/login/login-restriction"])
def test_security_pages_are_blocked(site, path):
    page, pages, _ = site
    pages[path] = {"body": html("<main>Let us check</main>")}
    page.goto(f"https://www.linkedin.com{path}")
    with pytest.raises(linkedin.Blocked):
        linkedin.check_page(page)


@pytest.mark.parametrize("path", ["/login", "/authwall", "/uas/login"])
def test_sign_in_pages_are_expired(site, path):
    page, pages, _ = site
    pages[path] = {"body": html("Welcome")}
    page.goto(f"https://www.linkedin.com{path}")
    with pytest.raises(linkedin.SessionExpired):
        linkedin.check_page(page)


@pytest.mark.parametrize(
    "answer,error",
    [
        ({"body": html("<main>x</main>", "LinkedIn Login, Sign in")}, linkedin.SessionExpired),
        ({"body": html("<div id='rememberme-div'>Welcome back</div>")}, linkedin.SessionExpired),
        ({"body": html("<main>We noticed unusual search traffic</main>")}, linkedin.Blocked),
        ({"body": html("<main>Search activity on your account has been paused</main>")}, linkedin.Blocked),
        ({"body": html("Too many requests")}, linkedin.Blocked),
        ({"status": 429, "body": ""}, linkedin.Blocked),
        ({"status": 999, "body": html("<main>no</main>")}, linkedin.Blocked),
    ],
)
def test_search_stops_on_bad_pages(site, answer, error):
    page, pages, requests = site
    pages[SEARCH] = answer
    with pytest.raises(error):
        linkedin.search_posts(page, "q", max_pages=1)
    assert sum(SEARCH in url for url in requests) == 1


def test_throttled_load_more_stops_at_once(site):
    page, pages, requests = site
    pages[SEARCH] = {"body": html(f"<main>{POSTS}{MORE}</main>")}
    pages["/flagship-web/rsc-action/actions/pagination"] = {"status": 429, "body": "x"}
    with pytest.raises(linkedin.Blocked, match="429"):
        linkedin.search_posts(page, "q", max_pages=2)
    assert sum("pagination" in url for url in requests) == 1


def test_a_post_quoting_the_warning_is_not_a_block(site):
    page, pages, _ = site
    quote = "<div>Feed post<br>Sam<br>My search activity on your account has been paused story</div>"
    pages[SEARCH] = {"body": html(f"<main>{POSTS}{quote}</main>")}
    text, _, _ = linkedin.search_posts(page, "q", max_pages=1)
    assert text.count("Feed post") == 5


def test_posts_are_paired_with_their_own_urn(site):
    page, pages, _ = site
    urn = "urn:li:activity:730000000000000000"

    def result(n, inner="", attributes=""):
        return f"<div {attributes}>Feed post<br>Author {n}<br>1h •<br><p>Hiring AI Engineer {n}</p>{inner}</div>"

    pages[SEARCH] = {"body": html(
        "<main><p>Results</p><section>"
        + result(1, attributes=f'data-urn="{urn}1"')
        + result(2, inner=f'<i data-id="{urn}2"></i><i data-urn="urn:li:fsd_profile:x"></i>')
        + result(3)
        + result(4, inner=f'<div data-urn="{urn}8">quoted</div>', attributes=f'data-urn="{urn}4"')
        + "</section></main>"
    )}  # fmt: skip
    text, urns, _ = linkedin.search_posts(page, "q", max_pages=1)
    links = posts.links_by_key(urns)
    assert [links.get(post["key"], "")[-1:] for post in posts.parse_posts(text)] == ["1", "2", "", ""]


def test_only_linkedin_hosts():
    assert linkedin._is_linkedin("https://www.linkedin.com/x")
    for url in ("http://www.linkedin.com", "https://linkedin.com.evil.io", "https://u@linkedin.com", "https://evil.io"):
        assert not linkedin._is_linkedin(url)


def test_signed_in_means_a_live_cookie(context):
    cookie = {"name": "li_at", "value": "x", "domain": ".www.linkedin.com", "path": "/"}
    context.clear_cookies()
    assert not linkedin.is_signed_in(context)
    context.add_cookies([{**cookie, "expires": time.time() + 60}])
    assert linkedin.is_signed_in(context)
    context.clear_cookies(name="li_at")
    assert not linkedin.is_signed_in(context)


def test_login_clears_expired_but_not_a_cooldown(home, monkeypatch):
    monkeypatch.setattr(linkedin, "install_browser", lambda: None)
    monkeypatch.setattr(linkedin, "sign_in", lambda: None)
    with db.connect() as conn:
        db.set_state(conn, "linkedin", "expired")
        db.set_state(conn, "cooldown_until", "2999-01-01T00:00:00+00:00")
        wizard.login_linkedin()
        assert db.get_state(conn, "linkedin") == "ok"
        assert db.get_state(conn, "cooldown_until").startswith("2999")


def test_sign_in_waits_while_the_user_passes_a_check(monkeypatch):
    """A captcha or login-restriction page during sign-in is the user's to finish, not a failure."""
    from contextlib import contextmanager

    class FakePage:
        url = "https://www.linkedin.com/checkpoint/lg/login-restriction"
        visited = []

        def goto(self, url, **_):
            self.visited.append(url)
            if url == linkedin.HOME_URL:  # the login page redirects to the check until the user passes it
                self.url = url

        def wait_for_timeout(self, _ms):
            pass

    class FakeContext:
        pages = [FakePage()]

        def clear_cookies(self, **_):
            pass

    @contextmanager
    def fake_browser(**_):
        yield FakeContext()

    checks = iter([False, False, True])
    monkeypatch.setattr(linkedin, "open_browser", fake_browser)
    monkeypatch.setattr(linkedin, "is_signed_in", lambda _context: next(checks))
    monkeypatch.setattr(linkedin, "check_page", lambda _page: None)
    linkedin.sign_in()
    assert FakePage.visited[-1] == linkedin.HOME_URL
