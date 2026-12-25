"""A new CV for one job, made only from the user's own CV. The LLM words it, code builds the PDF."""

import io
import json
import logging
import re
import sqlite3
import unicodedata
from html import escape
from importlib.resources import files
from pathlib import Path
from string import Template

from patchright.sync_api import Error, sync_playwright
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pypdf import PdfReader

from antar import agent, config, guard, linkedin
from antar.config import Config, UserError
from antar.posts import EMAIL

MAX_PAGES = 2
PRINT_LIMIT = 60  # seconds
TOP_LINES = 10  # where a CV shows its links
SEARCH_PREFERENCES = ("job_titles", "countries", "remote", "excluded_countries")
PRIVATE_LABELS = {  # the only private fields that a CV may show, and only if the post asks
    "address": ("Address", "العنوان"),
    "nationality": ("Nationality", "الجنسية"),
    "date_of_birth": ("Date of birth", "تاريخ الميلاد"),
}

_ARABIC_LETTER = re.compile(r"[\u0600-\u06ff]")
_LINKEDIN = re.compile(r"linkedin\.com/in/[^/?#\s]+", re.I)
_GITHUB = re.compile(r"github\.com/[\w-]+/?$", re.I)

logger = logging.getLogger(__name__)


class TailorError(UserError):
    """No usable CV was made. The message never contains CV text, because it is logged."""

    code = "tailor_failed"


class _Answer(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class SkillGroup(_Answer):
    name: str = ""
    skills: list[str]


class Item(_Answer):
    title: str
    organisation: str = ""
    dates: str = ""
    bullets: list[str] = []


class Section(_Answer):
    heading: str
    items: list[Item]


class TailoredCv(_Answer):
    """What the LLM writes. The contact block is not part of it."""

    headline: str = Field(min_length=1)
    summary_heading: str = ""
    summary: str = ""
    skills_heading: str = ""
    skills: list[SkillGroup] = []
    sections: list[Section] = Field(min_length=1)


class Contact(BaseModel):
    name: str
    email: str
    phone: str
    place: str
    links: list[str]
    private: list[tuple[str, str]]


def path(key: str) -> Path:
    return config.HOME / "cvs" / f"{key}.pdf"


def is_fresh(key: str) -> bool:
    """A CV for this post exists and was made after the user's last CV upload."""
    file = path(key)
    return file.exists() and file.stat().st_mtime >= (config.HOME / "cv.pdf").stat().st_mtime


def create(cfg: Config, key: str, role: str, post: str) -> None:
    """Store the CV for one post, unless it is there already. The caller holds the lock."""
    if is_fresh(key):
        return
    text = (config.HOME / "cv.txt").read_text(encoding="utf-8")
    cv = unicodedata.normalize("NFKC", text)  # PDF text has Arabic letters in their printed forms
    arabic = is_arabic(cv)
    owner = contact(cfg, cv, post, arabic)
    question = _question(cfg, cv, role, post)
    answer = _ask(cfg, question)
    pdf = render(html(answer, owner, arabic))
    if (pages := count_pages(pdf)) > MAX_PAGES:
        logger.info("CV for post %s has %d pages; asking for a shorter one", key, pages)
        answer = _ask(
            cfg,
            f"{question}\n\nYOUR PREVIOUS ANSWER\n{answer.model_dump_json()}\n\nIt filled {pages} pages; the limit is"
            f" {MAX_PAGES}. Shorten the wording of the bullets. Keep every item and every fact.",
        )
        pdf = render(html(answer, owner, arabic))
        if count_pages(pdf) > MAX_PAGES:
            raise TailorError(f"The CV is longer than {MAX_PAGES} pages")
    config.write_private(f"cvs/{key}.pdf", pdf)
    logger.info("CV for post %s tailored", key)


def is_arabic(text: str) -> bool:
    """An Arabic CV still has many Latin names of tools."""
    letters = sum(map(str.isalpha, text))
    return len(_ARABIC_LETTER.findall(text)) >= 0.3 * max(letters, 1)


# Which CV a post gets


def planned(cfg: Config, row: sqlite3.Row) -> str:
    """Which CV is sent if the email leaves now: tailored, original, fallback, or '' if the setting is off."""
    if not cfg.tailor_cv:
        return ""
    if row["cv"] == "tailored" and not is_fresh(row["key"]):
        return "fallback"
    return row["cv"] or "original"


def attachment(cfg: Config, row: sqlite3.Row) -> tuple[bytes, str]:
    """The file to send and which CV it is. The file is kept, so that the user can always see what was sent."""
    kind = planned(cfg, row)
    if kind == "tailored":
        try:
            return path(row["key"]).read_bytes(), kind
        except OSError as e:
            logger.warning("CV for post %s is not readable (%s); the original is sent", row["key"], type(e).__name__)
            kind = "fallback"
    original = (config.HOME / "cv.pdf").read_bytes()
    if kind:
        try:
            config.write_private(f"cvs/{row['key']}.pdf", original)
        except OSError:  # a missing copy must not stop the application
            logger.exception("No copy of the CV for post %s was kept", row["key"])
            kind = ""
    return original, kind


def shown(cfg: Config, row: sqlite3.Row) -> str:
    """Which CV the dashboard offers for a post, or '' if none."""
    match row["status"]:
        case "pending":
            return planned(cfg, row)
        case "link":  # made on demand, so only the file tells
            return "tailored" if cfg.tailor_cv and is_fresh(row["key"]) else ""
        case _:
            return row["cv"]


def file_for(cfg: Config, row: sqlite3.Row) -> Path | None:
    kind = shown(cfg, row)
    if row["status"] == "pending" and kind in ("original", "fallback"):
        return config.HOME / "cv.pdf"
    file = path(row["key"])
    return file if kind and file.exists() else None


# Content


def _question(cfg: Config, cv: str, role: str, post: str) -> str:
    profile = {key: value for key, value in guard.visible_profile(cfg).items() if key not in SEARCH_PREFERENCES}
    return (
        f"PROFILE\n{json.dumps(profile, ensure_ascii=False)}\n\nCV\n{guard.visible_cv(cfg, cv)}\n\n"
        f"JOB TITLE\n{role or '(see the post)'}\n\nJOB POST\n{post}"
    )


def _ask(cfg: Config, question: str) -> TailoredCv:
    answer = agent.ask(cfg, agent.prompt("tailor_cv.md"), question)
    try:
        return TailoredCv.model_validate_json(answer[answer.index("{") : answer.rindex("}") + 1])
    except (ValueError, ValidationError):
        raise TailorError("The answer was not a valid CV") from None  # the cause quotes the CV


def contact(cfg: Config, cv: str, post: str, arabic: bool = False) -> Contact:
    asked = guard.requested(cfg, post)
    return Contact(
        name=cfg.name,
        email=cfg.email,
        phone=cfg.phone,
        place=("، " if arabic else ", ").join(filter(None, [cfg.city, cfg.country])),
        links=_links(cfg, cv),
        private=[(labels[arabic], asked[field]) for field, labels in PRIVATE_LABELS.items() if field in asked],
    )


def _links(cfg: Config, cv: str) -> list[str]:
    """LinkedIn, GitHub and portfolio, as the CV shows or links them."""

    def urls(text: str) -> list[str]:
        return [url.rstrip(".,;:!?)»\"'") for url in guard.URL.findall(EMAIL.sub(" ", text))]

    def is_own(url: str) -> bool:
        """'ASP.NET' and 'Booking.com' look like addresses too."""
        names = [part for part in re.split(r"\W+", cfg.name.lower()) if len(part) > 2]
        return url.lower().startswith(("http", "www.")) or any(name in url.lower() for name in names)

    known = _linked_urls() + urls(cv)
    top = urls("\n".join(cv.splitlines()[:TOP_LINES]))
    others = [url for url in top if is_own(url) and not re.search(r"linkedin\.com|github\.com", url, re.I)]
    found = [
        next((url for url in known if _LINKEDIN.search(url)), ""),
        next((url for url in known if _GITHUB.search(url)), ""),
        *others[:1],
    ]
    return [url for url in found if url]


def _linked_urls() -> list[str]:
    """Addresses behind words such as 'LinkedIn', which the text of a PDF does not show."""
    try:
        annotations = [
            note.get_object() for page in PdfReader(config.HOME / "cv.pdf").pages for note in page.get("/Annots") or []
        ]
        found = [str(note["/A"].get_object().get("/URI", "")) for note in annotations if "/A" in note]
    except Exception as e:  # pypdf raises many types for damaged files
        logger.warning("The links of the CV could not be read (%s)", type(e).__name__)
        return []
    return [url for url in found if url.lower().startswith(("http://", "https://"))]


# PDF


def html(cv: TailoredCv, owner: Contact, arabic: bool) -> str:
    details = [
        f"<bdi>{escape(owner.email)}</bdi>",
        f'<bdi dir="ltr">{escape(owner.phone)}</bdi>',
        f"<bdi>{escape(owner.place)}</bdi>",
    ]
    private = [f"{escape(label)}: <bdi>{escape(value)}</bdi>" for label, value in owner.private]
    lines = [details, [_link(url) for url in owner.links], private]
    body = [f"<h1>{escape(owner.name)}</h1>", f'<p class="headline">{escape(cv.headline)}</p>']
    body += [f'<p class="contact">{" | ".join(line)}</p>' for line in lines if line]
    if cv.summary:
        body += [_heading(cv.summary_heading), f"<p>{escape(cv.summary)}</p>"]
    if cv.skills:
        body += [_heading(cv.skills_heading), *map(_skills, cv.skills)]
    for section in cv.sections:
        body += [_heading(section.heading), *map(_item, section.items)]
    template = Template(files("antar").joinpath("cv.html").read_text(encoding="utf-8"))
    lang, direction = ("ar", "rtl") if arabic else ("en", "ltr")
    return template.substitute(lang=lang, dir=direction, title=escape(owner.name), body="\n".join(body))


def _heading(text: str) -> str:
    return f"<h2>{escape(text)}</h2>" if text else ""


def _link(url: str) -> str:
    target = url if re.match(r"https?://", url, re.I) else f"https://{url}"
    shown = re.sub(r"^https?://(?:www\.)?|^www\.", "", url, flags=re.I).rstrip("/")
    return f'<a href="{escape(target)}"><bdi dir="ltr">{escape(shown)}</bdi></a>'


def _skills(group: SkillGroup) -> str:
    name = f"<b>{escape(group.name)}:</b> " if group.name else ""
    return f"<p>{name}{', '.join(f'<bdi>{escape(skill)}</bdi>' for skill in group.skills)}</p>"


def _item(item: Item) -> str:
    title = " | ".join(f"<bdi>{escape(text)}</bdi>" for text in (item.title, item.organisation) if text)
    dates = f'<p class="dates">{escape(item.dates)}</p>' if item.dates else ""
    bullets = "".join(f"<li>{escape(bullet)}</li>" for bullet in item.bullets)
    return f'<div class="item"><h3>{title}</h3>{dates}{f"<ul>{bullets}</ul>" if bullets else ""}</div>'


def render(page_html: str) -> bytes:
    """Print with a separate, offline browser; the LinkedIn profile is never used."""
    try:
        with sync_playwright() as playwright, linkedin.time_limit(playwright, PRINT_LIMIT, "Printing the CV"):
            browser = playwright.chromium.launch(channel="chromium", headless=True)
            try:
                page = browser.new_context(offline=True, java_script_enabled=False).new_page()
                page.set_content(page_html)
                return page.pdf(prefer_css_page_size=True)
            finally:
                browser.close()
    except Error as e:
        raise TailorError(f"The PDF could not be made ({type(e).__name__})") from e


def count_pages(pdf: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf)).pages)
