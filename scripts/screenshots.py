"""Take pictures of every screen of the web page, with invented data, for a review by eye.

Build the page first: npm --prefix web run build
Then: uv run python scripts/screenshots.py

Nothing here can act: the data is in a temporary folder, and the browser may only read from the server.
"""

import json
import os
import random
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path

import uvicorn
from patchright.sync_api import Browser, Page, Route, sync_playwright

from antar import config, db, schedule, ui, update

ROOT = Path(__file__).parent.parent
FOLDER = Path(os.environ.get("ANTAR_SHOTS", "screenshots")).resolve()
TOKEN = "screenshots"
TEXTS = {name: json.loads((ROOT / f"web/src/{name}.json").read_text(encoding="utf-8")) for name in ("en", "ar")}
WIDTHS = {"desktop": (1440, 900), "mobile": (390, 844)}
SCREENS = {"home": "", "waiting": "waiting", "applied": "applied", "link": "link", "settings": "settings"}
CV_FIELDS = ("name", "email", "phone", "city", "major", "current_company", "current_title")
SETUP = ["welcome", "llm", "cv", "about", "details", "search", "gmail", "linkedin", "applying", "done"]

EMAIL = """Dear hiring team,

I am an AI Engineer at Nile Labs, where I built retrieval services with FastAPI and PostgreSQL that answer 2,000 questions a day. Your post asks for someone who can take such a system from a prototype to production, which is what I did there.

I would be glad to tell you more. My CV is attached.

Kind regards,"""  # noqa: E501
JOB = """We are hiring! 🚀

{company} is looking for a {role} to join our team in Cairo (hybrid) or remotely.

What you will do:
• Build and run LLM features used by thousands of customers
• Own them from the first idea to production

Send your CV to {address}"""
ARABIC_JOB = """مطلوب مهندس ذكاء اصطناعي للعمل في القاهرة بنظام هجين.

الخبرة المطلوبة: سنتان على الأقل في Python وبناء تطبيقات النماذج اللغوية.

للتقديم أرسل السيرة الذاتية إلى {address}"""
JOBS = [
    ("AI Engineer", "Blue Falcon Software", "Mona Adel"),
    ("Senior Machine Learning Engineer, Natural Language Processing and Search Platform", "Delta Commerce", "Karim N."),
    ("مهندس ذكاء اصطناعي", "شركة أفق للبرمجيات", "ليلى حسن"),
    ("Backend Engineer (Python)", "Palm Health", "Omar S."),
    ("LLM Engineer", "Sandstone Analytics", "Huda Farouk"),
]


# The invented data


def seed_config() -> None:
    config.write_private("cv.pdf", b"%PDF-1.4")
    config.write_private("cv.txt", "Sara Ali, AI Engineer at Nile Labs")
    config.save_secrets(gmail_address="sara.ali@example.com", gmail_app_password="not-a-password")
    config.save(config.Config(
        name="Sara Ali", email="sara.ali@example.com", phone="+20 100 000 0000", city="Cairo", country="Egypt",
        institute="Cairo University", major="Computer Science", graduation_year="2024", current_company="Nile Labs",
        current_title="AI Engineer", years_experience=2, expected_salary="40,000 EGP", active_hours=[0, 23],
        job_titles=["AI Engineer", "ML Engineer"], countries=["Egypt", "United Arab Emirates"], remote=True,
        excluded_countries=["India"], llm_model="gpt-5", accepted_risks=True, ask_before_applying=True, tailor_cv=True,
        queries=['hiring "AI Engineer"', 'hiring "AI Engineer" Egypt', 'hiring "ML Engineer"'],
    ))  # fmt: skip


def seed_posts() -> None:
    now, chance = datetime.now(UTC), random.Random(7)
    counts = {"applied": 1, "pending": 2, "link": 2, "skipped": 9}
    with db.connect() as conn:
        for key, value in {
            "llm": "ok", "linkedin": "ok", "last_run": db.iso(now - timedelta(minutes=24)),
            "last_run_result": json.dumps({"counts": counts, "warnings": 0}),
        }.items():  # fmt: skip
            db.set_state(conn, key, value)

        def add(key: str, status: str, number: int, when: datetime, **values: str) -> None:
            role, company, author = JOBS[number % len(JOBS)]
            address = f"jobs{number}@example.com"
            text = (ARABIC_JOB if number % len(JOBS) == 2 else JOB).format(company=company, role=role, address=address)
            post = {"key": key, "author": author, "headline": "", "age": "1h", "body": text, "query": "q"}
            db.add_post(conn, {**post, "link": "https://www.linkedin.com/posts/example"}, status)
            values = {
                "role": role,
                "company": company,
                "subject": f"Application: {role}",
                "email_body": EMAIL,
                **values,
            }
            db.update_post(conn, key, **values)
            conn.execute(
                "UPDATE posts SET found_at = ?, updated_at = ? WHERE key = ?", (db.iso(when), db.iso(when), key)
            )

        for n in range(4):
            tailored = "tailored" if n != 1 else "fallback"
            if tailored == "tailored":
                config.write_private(f"cvs/w{n}.pdf", b"%PDF-1.4")
            add(f"w{n}", "pending", n, now - timedelta(hours=n), approval="approved" if n == 3 else "waiting",
                to_email=f"jobs{n}@example.com", cv=tailored, reason="daily limit" if n == 3 else
                "The stack and the level match your CV, and the job is in Cairo.")  # fmt: skip
        for ago in range(30):
            busy = 0.4 if (now - timedelta(days=ago)).weekday() in (4, 5) else 1
            for status, most in (("applied", 7), ("link", 5), ("skipped", 14)):
                for n in range(round(chance.randint(most // 3, most) * busy)):
                    when = now - timedelta(days=ago, minutes=n)
                    more = (
                        {"sent_at": db.iso(when), "recipient": f"a{ago}-{n}@example.com"} if status == "applied" else {}
                    )
                    reason = "It asks for an application on the company's own page." if status == "link" else ""
                    url = "https://example.com/careers" if status == "link" else ""
                    add(f"{status}{ago}-{n}", status, ago + n, when, reason=reason, apply_url=url, **more)


def start_server() -> int:
    schedule.is_on = lambda: True
    update.check = lambda hours: {"current": "0.7.2", "latest": "", "available": False, "failed": False}
    connection = ui.open_socket(0)
    port = connection.getsockname()[1]
    app = ui.create_app(port, TOKEN, ROOT / "src/antar/ui_static")
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_config=None))
    threading.Thread(target=server.run, kwargs={"sockets": [connection]}, daemon=True).start()
    return port


# The pictures


class Camera:
    """One page in one theme, language and width."""

    def __init__(self, browser: Browser, port: int, theme: str, language: str, width: str):
        self.name = f"{theme}-{language}-{width}"
        self.texts, self.is_mobile = TEXTS[language], width == "mobile"
        self.problems: list[str] = []
        self.url = f"http://127.0.0.1:{port}"
        self.size = WIDTHS[width]
        size = {"width": self.size[0], "height": self.size[1]}
        context = browser.new_context(
            viewport=size, reduced_motion="reduce", device_scale_factor=2 if self.is_mobile else 1
        )
        choices = {"antar_theme": theme, "antar_lang": language}
        context.add_cookies([{"name": name, "value": value, "url": self.url} for name, value in choices.items()])
        self.page: Page = context.new_page()
        self.page.on("pageerror", lambda error: self.problems.append(f"{self.name}: {error}"))
        self.page.on("response", lambda r: r.ok or r.status == 303 or self.problems.append(f"{r.status} {r.url}"))
        self.page.route(
            "**/api/**", lambda route: route.continue_() if route.request.method == "GET" else route.abort()
        )
        self.page.goto(f"{self.url}/?token={TOKEN}")

    def open(self, path: str) -> None:
        self.page.goto("about:blank")
        self.page.goto(f"{self.url}/#/{path}")
        self.page.locator("h1, h2").first.wait_for()
        self.page.locator(".animate-pulse").first.wait_for(state="hidden")

    def answer(self, path: str, change: Callable[[dict], dict]) -> None:
        """Change what the page reads from the server."""

        def handle(route: Route) -> None:
            route.fulfill(json=change(route.fetch().json()))

        self.page.route(path, handle)

    def take(self, screen: str, full_page: bool = True) -> None:
        self.page.wait_for_timeout(100)
        if self.page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"):
            self.problems.append(f"{screen}-{self.name} is wider than the screen")
        width, height = self.size
        if full_page:  # a taller window, so that the fixed sidebar reaches the end of the page
            height = max(height, self.page.evaluate("document.documentElement.scrollHeight"))
            self.page.set_viewport_size({"width": width, "height": height})
        self.page.screenshot(path=FOLDER / f"{screen}-{self.name}.png")
        self.page.set_viewport_size({"width": width, "height": self.size[1]})

    def button(self, text: str):
        return self.page.get_by_role("button", name=self.texts[text], exact=True)


def take_pages(camera: Camera) -> float:
    started = time.monotonic()
    camera.open("")
    seconds = time.monotonic() - started
    camera.take("home")
    camera.page.get_by_role("group").first.focus()
    camera.page.keyboard.press("ArrowLeft")
    camera.take("home-tooltip")
    camera.button("chart.30").click()
    camera.page.locator("[data-day]").nth(29).wait_for()
    camera.page.mouse.move(0, 0)
    camera.take("home-30-days")
    for name, path in list(SCREENS.items())[1:]:
        camera.open(path)
        camera.take(name)
    if camera.is_mobile:
        camera.button("nav.open").click()
        camera.take("menu", full_page=False)
    camera.answer("**/api/stats*", lambda stats: {
        "days": [{**day, "applied": 0, "link": 0, "skipped": 0} for day in stats["days"]],
        "applied_week": 0, "waiting": 0, "link": 0,
    })  # fmt: skip
    camera.answer("**/api/posts*", lambda posts: {"items": [], "total": 0})
    camera.answer("**/api/state", lambda state: {**state, "waiting": 0, "linkedin": "expired"})
    camera.open("")
    camera.take("home-empty")
    camera.open("waiting")
    camera.take("waiting-empty")
    return seconds


def take_setup(camera: Camera) -> None:
    """Only the first step is open, so that Continue leads through all of them. Some fields come from the CV."""
    ready: dict = {}
    task: dict = {"name": "prefill", "state": "running", "link": "", "result": {}, "error": None}

    def first_step(state: dict) -> dict:
        ready.update(state, config={**state["config"], **dict.fromkeys(CV_FIELDS, "")})
        task["result"] = {"fields": {name: state["config"][name] for name in CV_FIELDS}, "private": ["nationality"]}
        return {**state, "missing": ["accepted_risks"], "config": {**state["config"], "accepted_risks": False}}

    camera.answer("**/api/state", first_step)
    camera.page.route("**/api/config", lambda route: route.fulfill(json=ready))
    camera.page.route("**/api/task", lambda route: route.fulfill(json=task))
    camera.open("")
    for number, name in enumerate(SETUP, 1):
        camera.page.get_by_text(camera.texts["setup.step"].format(number=number, count=len(SETUP))).wait_for()
        if name == "welcome":
            camera.page.get_by_role("checkbox").check()
        if name == "cv":
            camera.page.get_by_text(camera.texts["cv.reading"]).wait_for()
        camera.take(f"setup-{number:02}-{name}")
        if name == "cv":
            task["state"] = "done"  # and the page goes on by itself
        elif name != "done":
            camera.button("action.continue").click()


def visit(port: int, combination: tuple[str, str, str]) -> tuple[list[str], float]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chromium")
        pages, setup = (Camera(browser, port, *combination) for _ in range(2))
        seconds = take_pages(pages)
        take_setup(setup)
        browser.close()
    return pages.problems + setup.problems, seconds


def write_index() -> None:
    names = sorted(file.name for file in FOLDER.glob("*.png"))
    pictures = "".join(f'<a href="{name}"><img loading="lazy" src="{name}"><br>{name[:-4]}</a>' for name in names)
    style = "body{font:12px system-ui;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px}img{width:100%;border:1px solid #ccc}"  # noqa: E501
    (FOLDER / "index.html").write_text(f"<!doctype html><title>Antar</title><style>{style}</style>{pictures}")


def main() -> int:
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.glob("*.png"):
        old.unlink()
    with tempfile.TemporaryDirectory() as home:
        config.HOME = Path(home)
        seed_config()
        seed_posts()
        port = start_server()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda one: visit(port, one), product(("light", "dark"), TEXTS, WIDTHS)))
    write_index()
    problems = [problem for found, _ in results for problem in found]
    print(f"{len(list(FOLDER.glob('*.png')))} pictures in {FOLDER}")
    print(f"Slowest first view of Home: {max(seconds for _, seconds in results):.2f} s")
    print("\n".join(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
