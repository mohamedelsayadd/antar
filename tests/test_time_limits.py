"""A real browser and a local site with a response that never ends."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from antar import linkedin, tailor

SLUG = "author_hiring-activity-7300000000000000001-AbCd"
PAGE = f"""<main>Feed post https://www.linkedin.com/posts/{SLUG} {"text " * 30}</main>
<script>fetch('/stream')</script>""".encode()


@pytest.fixture
def address(monkeypatch):
    """The page asks for a JSON stream that stays open, as a realtime connection does."""
    end = threading.Event()

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            is_stream = self.path == "/stream"
            self.send_response(200)
            self.send_header("content-type", "application/json" if is_stream else "text/html")
            self.end_headers()
            self.wfile.write(b"{}" if is_stream else PAGE)
            self.wfile.flush()
            if is_stream:
                end.wait(60)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"
    monkeypatch.setattr(linkedin, "search_url", lambda query: address)
    monkeypatch.setattr(linkedin, "_is_linkedin", lambda url: True)
    yield address
    end.set()
    server.shutdown()
    server.server_close()


def test_a_response_that_never_ends_does_not_block_the_search(address, monkeypatch, caplog):
    monkeypatch.setattr(linkedin, "BODY_WAIT", 0.5)
    caplog.set_level("INFO", "antar")
    with linkedin.open_browser() as context:
        page = context.new_page()
        with linkedin.time_limit(page, 20, "Query"):
            _, _, slugs = linkedin.search_posts(page, "q", max_pages=1)
    assert slugs == [SLUG]
    assert "still open: /stream" in caplog.text and "Reading the permalinks: done" in caplog.text


def read_the_stream(page, address):
    with page.expect_response("**/stream") as response:
        page.goto(address)
    response.value.body()


@pytest.mark.parametrize(
    "hang", [read_the_stream, lambda page, _: page.evaluate("new Promise(() => {})")], ids=["body", "evaluate"]
)
def test_a_step_that_hangs_is_stopped_and_the_profile_opens_again(address, hang):
    start = time.monotonic()
    with linkedin.open_browser() as context:
        page = context.new_page()
        with pytest.raises(linkedin.TimedOut, match="Query"), linkedin.time_limit(page, 2, "Query"):
            hang(page, address)
    assert 2 <= time.monotonic() - start < 30
    with linkedin.open_browser() as context:
        assert context.new_page().evaluate("1 + 1") == 2


def lost_connection(self):
    raise Exception("BrowserContext.close: Connection closed while reading from the driver")


def test_closing_after_a_stop_may_fail_as_it_does_on_windows(monkeypatch):
    monkeypatch.setattr(linkedin.BrowserContext, "close", lost_connection)
    with linkedin.open_browser() as context:
        page = context.new_page()
        with pytest.raises(linkedin.TimedOut), linkedin.time_limit(page, 0.5, "Query"):
            page.evaluate("new Promise(() => {})")


def test_closing_without_a_stop_does_not_hide_an_unknown_error(monkeypatch):
    monkeypatch.setattr(linkedin.BrowserContext, "close", lost_connection)
    with pytest.raises(Exception, match="Connection closed"), linkedin.open_browser():
        pass


def test_an_error_in_time_is_not_changed_and_the_browser_lives():
    with linkedin.open_browser() as context:
        page = context.new_page()
        with pytest.raises(ValueError), linkedin.time_limit(page, 60, "Query"):
            raise ValueError
        assert page.evaluate("1 + 1") == 2


def test_loading_more_stops_in_time(address, monkeypatch):
    monkeypatch.setattr(linkedin, "LOAD_MORE_LIMIT", -1)
    with linkedin.open_browser() as context:
        assert linkedin._load_more(context.new_page(), [], 5) == 0


def test_a_cv_that_does_not_print_is_an_ordinary_failure(home, monkeypatch):
    monkeypatch.setattr(tailor, "PRINT_LIMIT", 0.01)
    with pytest.raises(tailor.TailorError, match="TimedOut"):
        tailor.render("<p>CV</p>")
