"""Turn LinkedIn page text into posts, and reject the obvious ones without an LLM."""

import hashlib
import re
from urllib.parse import quote_plus

from antar.config import Config

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"https?://[^\s<>\"]+", re.I)
_AGE = re.compile(r"^(\d+[smhdw])\s*•")
_NOISE = re.compile(
    r"^(Follow|… more|\u200b|\d+|Are these results helpful\?|Your feedback helps us improve search results|"
    r"Load more|Show more results|Like|Comment|Repost|Send|\+\d+)$"
)
_CITIES = {
    "india": "bangalore|bengaluru|hyderabad|pune|chennai|noida|gurgaon|gurugram|mumbai|delhi|kolkata|ahmedabad|kochi|"
    "trivandrum|coimbatore|indore|jaipur|chandigarh",
    "pakistan": "lahore|karachi|islamabad|rawalpindi",
    "bangladesh": "dhaka",
    "sri lanka": "colombo",
    "nepal": "kathmandu",
}
_US_NAMES = {"us", "usa", "united states", "united states of america", "america"}
_US_ONLY = re.compile(
    r"\b(w2|c2c|corp[- ]to[- ]corp|green card|gc holders?|h-?1b|security clearance|usc only|usa only|"
    r"(?-i:EAD|US [Cc]itizens?|US[ -][Oo]nly|U\.S\. [Oo]nly)|must be (?:located|based) in the us)\b",
    re.I,
)


def post_key(author: str, body: str) -> str:
    text = re.sub(r"\W+", " ", body.lower())[:300]
    return hashlib.sha1(f"{author.lower()}|{text}".encode()).hexdigest()[:16]


def parse_posts(text: str) -> list[dict]:
    posts = []
    for chunk in text.split("Feed post")[1:]:
        lines = [line.strip() for line in chunk.splitlines()]
        lines = [line for line in lines if line and not _NOISE.match(line)]
        if not lines:
            continue
        age, start = "", 1
        for index, line in enumerate(lines[:8]):
            if match := _AGE.match(line):
                age, start = match[1], index + 1
                break
        body = "\n".join(lines[start:])
        if body:
            headline = " ".join(lines[1 : start - 1])[:120]
            post = {"author": lines[0], "headline": headline, "age": age, "body": body}
            posts.append({**post, "key": post_key(lines[0], body)})
    return posts


def links_by_key(urns: list[tuple[str, str]]) -> dict[str, str]:
    """Permalinks of the posts that name their own URN on the page."""
    return {
        post["key"]: f"https://www.linkedin.com/feed/update/{urn}" for text, urn in urns for post in parse_posts(text)
    }


def search_link(author: str, body: str) -> str:
    """A LinkedIn search that finds a post without a permalink."""
    words = body.replace('"', " ").split()[:8]
    return f"https://www.linkedin.com/search/results/content/?keywords={quote_plus(' '.join([author, *words]))}"


def has_url(body: str, url: str) -> bool:
    """True only for a complete address in the post, with or without the punctuation after it."""
    return any(url in (found, found.rstrip(".,;:!?)]}'*،؛؟")) for found in _URL.findall(body))


def match_link(post: dict, slugs: list[str]) -> str:
    """The permalink whose words overlap the author and opening words, if any clearly does."""
    words = set(re.findall(r"[a-z0-9]{4,}", f"{post['author']} {post['body'][:200]}".lower()))

    def score(slug: str) -> int:
        title = re.split(r"-(?:share|activity|ugcPost)-", slug)[0].lower()
        return len(words & set(re.findall(r"[a-z0-9]{4,}", title)))

    best = max(slugs, key=score, default="")
    return f"https://www.linkedin.com/posts/{best}" if best and score(best) >= 2 else ""


def reject_reason(post: dict, cfg: Config) -> str:
    """Why a post can be dropped without an LLM, or an empty string."""
    text = f"{post['headline']}\n{post['body']}"
    for country in cfg.excluded_countries:
        name = country.strip().lower()
        pattern = "|".join(filter(None, [re.escape(name), _CITIES.get(name)]))
        if name and re.search(rf"\b(?:{pattern})\b", text, re.I):
            return f"excluded country: {country}"
    targets_us = any(c.strip().lower() in _US_NAMES for c in cfg.countries)
    if not targets_us and _US_ONLY.search(text):
        return "US only"
    return ""


def default_queries(job_titles: list[str], countries: list[str], remote: bool) -> list[str]:
    """Three queries: the title alone, with the countries, and remote; other titles fill free places."""
    first, *others = job_titles
    queries = [f'hiring "{first}"']
    if countries:
        places = " OR ".join(f'"{c}"' if " " in c else c for c in countries)
        queries.append(f'hiring "{first}" ({places})' if len(countries) > 1 else f'hiring "{first}" {places}')
    if remote:
        queries.append(f'hiring "{first}" remote')
    queries += [f'hiring "{title}"' for title in others]
    return queries[: max(3, len(job_titles))]
