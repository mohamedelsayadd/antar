import pytest

from antar import config, posts

TEXT = """Search results
Feed post
Mona Adel
Talent Partner at Nile Labs
3h •
Follow
We are hiring an AI Engineer in Cairo.
Send your CV to jobs@nilelabs.com
… more
Like
12
Feed post
Omar Said
Hiring "AI Engineer" remote
Load more"""


def test_parse():
    first, second = posts.parse_posts(TEXT)
    assert (first["author"], first["age"], first["headline"]) == ("Mona Adel", "3h", "Talent Partner at Nile Labs")
    assert first["body"] == "We are hiring an AI Engineer in Cairo.\nSend your CV to jobs@nilelabs.com"
    assert second["body"] == 'Hiring "AI Engineer" remote' and second["age"] == ""
    assert posts.parse_posts("another layout") == []


def test_key_ignores_spacing_and_age():
    assert posts.post_key("Mona", "We are  hiring!\nNow") == posts.post_key("mona", "we are hiring now")
    assert posts.post_key("Mona", "a") != posts.post_key("Omar", "a")


def test_link_needs_two_common_words():
    post = {"author": "Mona Adel", "body": "We are hiring an engineer in Cairo"}
    good = "mona-adel_hiring-engineer-cairo-activity-73-AbC"
    assert posts.match_link(post, ["someone_else-share-1-x", good]) == f"https://www.linkedin.com/posts/{good}"
    assert posts.match_link(post, ["mona-other-share-1-x"]) == ""
    assert posts.match_link(post, []) == ""


@pytest.mark.parametrize(
    "body,reason",
    [
        ("AI Engineer in Bengaluru", "excluded country: India"),
        ("AI Engineer, W2 only", "US only"),
        ("US citizens only", "US only"),
        ("Contact us only by email", ""),
        ("AI Engineer in Cairo", ""),
        ("Indiana Jones fan wanted", ""),
    ],
)
def test_prefilter(body, reason):
    cfg = config.Config(countries=["Egypt"], excluded_countries=["India"])
    assert posts.reject_reason({"headline": "", "body": body}, cfg) == reason


def test_us_filter_is_off_when_the_user_targets_the_us():
    cfg = config.Config(countries=["United States"])
    assert posts.reject_reason({"headline": "", "body": "W2 only"}, cfg) == ""


def test_default_queries():
    assert posts.default_queries(["AI Engineer"], ["Egypt"], True) == [
        'hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "AI Engineer" remote',
    ]  # fmt: skip
    assert posts.default_queries(["A", "B"], ["Egypt", "Saudi Arabia"], False) == [
        'hiring "A"', 'hiring "A" (Egypt OR "Saudi Arabia")', 'hiring "B"',
    ]  # fmt: skip
