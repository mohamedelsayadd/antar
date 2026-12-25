import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from antar import db, linkedin, tools

Q = ['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote']


@pytest.fixture
def box(cfg, site):
    box = tools.Toolbox(cfg)
    box.searching = True
    return box


def search(box, *queries):
    tool = next(t for t in box.tools() if t.name == "search_linkedin")
    return tool.invoke({"queries": list(queries)})


def posts_in(result):
    return json.JSONDecoder().raw_decode(result)[0]["posts"]


@pytest.mark.parametrize("queries", [[3], [-1], [0, 99]])
def test_unknown_query_opens_no_page(box, site, queries):
    assert search(box, *queries).startswith("Refused")
    assert site.opened == 0


@pytest.mark.parametrize("queries", [["hiring CEO"], "hiring CEO", None])
def test_free_text_is_not_accepted(box, site, queries):
    with pytest.raises(ValidationError):
        box.tools()[0].invoke({"queries": queries})
    assert site.opened == 0


def test_every_query_runs_once_in_random_order_with_pauses(box, site, cfg, monkeypatch):
    pauses = []
    cfg.query_sleep_seconds = [3, 8]
    monkeypatch.setattr(tools.time, "sleep", pauses.append)
    monkeypatch.setattr(tools.random, "shuffle", lambda items: items.reverse())
    assert search(box, 0, 1) == "No new posts. Queries not searched yet: [2]."
    assert search(box, 0, 2) == "No new posts."
    assert search(box, 0, 1, 2).startswith("Refused")
    assert site.searched == [(Q[1], 2), (Q[0], 2), (Q[2], 2)]
    assert sum(1 for pause in pauses if 3 <= pause <= 8) == 2


def test_only_new_unfiltered_posts_reach_the_model(box, site):
    site.results[Q[0]] = [("Mona", "AI Engineer in Cairo, hr@nile.com"), ("Raj", "AI Engineer in India, hr@x.in")]
    site.results[Q[1]] = [("Mona", "AI Engineer in Cairo, hr@nile.com"), ("Omar", "AI Engineer remote")]
    result = search(box, 0, 1, 2)
    assert {p["author"] for p in posts_in(result)} == {"Mona", "Omar"} and "India" not in json.dumps(posts_in(result))
    with db.connect() as conn:
        (skipped,) = db.with_status(conn, "skipped")
        assert skipped["author"] == "Raj" and skipped["reason"] == "excluded country: India"
    again = tools.Toolbox(box.cfg)
    again.searching = True
    box.close_batch()
    assert search(again, 0, 1, 2) == "No new posts."


def test_post_view(box, site, cfg):
    body = f"AI Engineer. Send your nationality to HR@nile.com or sara@example.com. {'x' * 2000} late@nile.com"
    site.results[Q[0]] = [("Mona", body)]
    (view,) = posts_in(search(box, 0))
    assert len(view["text"]) == cfg.post_max_chars
    assert view["emails"] == ["hr@nile.com", "late@nile.com"] and view["requested"] == {"nationality": "Egyptian"}


def test_one_failed_query_does_not_end_the_search(box, site):
    site.results[Q[0]] = TimeoutError("slow")
    site.results[Q[1]] = [("Mona", "AI Engineer in Cairo")]
    assert len(posts_in(search(box, 0, 1, 2))) == 1
    assert len(site.searched) == 3 and any("Query failed (TimeoutError)" in w for w in box.warnings)


def test_a_closed_browser_is_opened_again_for_the_next_queries(box, site, monkeypatch):
    site.closes = {Q[0]}
    monkeypatch.setattr(tools.random, "shuffle", lambda items: None)
    site.results[Q[1]] = [("Mona", "AI Engineer in Cairo")]
    assert len(posts_in(search(box, 0, 1, 2))) == 1
    assert site.opened == 2 and [query for query, _ in site.searched] == Q and not box.search_stopped


def test_a_browser_that_closes_twice_stops_the_search(box, site):
    site.closes = set(Q)
    assert "Do not search again" in search(box, 0, 1, 2)
    assert site.opened == len(site.searched) == 2 and box.is_done()
    assert "The browser closed twice" in box.warnings[-1]


def test_a_query_that_hangs_costs_only_itself(box, site, monkeypatch):
    monkeypatch.setattr(tools.random, "shuffle", lambda items: None)
    site.results[Q[0]] = linkedin.TimedOut("Query 0 took longer than 180 s")
    site.results[Q[1]] = [("Mona", "AI Engineer in Cairo")]
    assert len(posts_in(search(box, 0, 1, 2))) == 1
    assert site.opened == 2 and [query for query, _ in site.searched] == Q and "TimedOut" in box.warnings[0]


def test_two_queries_that_hang_stop_the_search(box, site):
    site.results = dict.fromkeys(Q, linkedin.TimedOut("slow"))
    assert "Do not search again" in search(box, 0, 1, 2)
    assert len(site.searched) == 2


def test_no_query_starts_that_could_pass_the_end_of_the_run(box, site):
    box._deadline = time.monotonic() + linkedin.QUERY_LIMIT - 1
    assert "Do not search again" in search(box, 0, 1, 2)
    assert site.searched == [] and "no time left" in box.warnings[0]


def test_a_post_gets_its_own_permalink(box, site):
    site.results[Q[0]] = [("Mona", "AI Engineer in Cairo"), ("Omar", "AI Engineer remote")]
    site.urns = [("Feed post\nOmar\n1h •\nAI Engineer remote", "urn:li:activity:73")]
    search(box, 0)
    with db.connect() as conn:
        links = {row["author"]: row["link"] for row in db.with_status(conn, "new")}
    assert links == {"Mona": "", "Omar": "https://www.linkedin.com/feed/update/urn:li:activity:73"}


def test_unknown_layout_is_reported(box, site):
    site.results[Q[0]] = "Publication du fil d'actualité ..."
    search(box, 0)
    assert "language must be English" in box.warnings[0]


@pytest.mark.parametrize("error,state", [(linkedin.Blocked("check"), "cooldown_until"),
                                         (linkedin.SessionExpired("login"), "linkedin")])  # fmt: skip
def test_bad_session_stops_at_once_and_stays_stopped(box, site, error, state):
    site.results = dict.fromkeys(Q, error)
    assert "Do not search again" in search(box, 0, 1, 2)
    assert "Refused" in search(box, 0, 1, 2)
    assert len(site.searched) == 1
    with db.connect() as conn:
        assert db.get_state(conn, state) and db.get_state(conn, "alert")
        assert not tools.can_search(conn)
    other = tools.Toolbox(box.cfg)
    other.searching = True
    assert "Refused" in search(other, 0) and site.opened == 1


def test_missing_cookie_loads_no_page(box, site):
    site.signed_in = False
    search(box, 0, 1, 2)
    assert site.searched == []
    with db.connect() as conn:
        assert db.get_state(conn, "linkedin") == "expired"


def test_searching_is_possible_after_the_cooldown(home):
    with db.connect() as conn:
        db.set_state(conn, "cooldown_until", db.iso(datetime.now(UTC) + timedelta(minutes=1)))
        assert not tools.can_search(conn)
        db.set_state(conn, "cooldown_until", db.iso(datetime.now(UTC) - timedelta(minutes=1)))
        assert tools.can_search(conn)


def test_parallel_calls_run_one_at_a_time(box, site):
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda number: search(box, number), range(3)))
    assert len(site.searched) == 3
