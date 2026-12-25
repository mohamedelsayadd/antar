"""The local web UI: a small HTTP API over the same functions the CLI uses, and the page itself."""

import json
import logging
import os
import secrets
import socket
import threading
import time
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any, Literal

import uvicorn
from fastapi import APIRouter, Body, Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from antar import approvals, chatgpt, claude, config, db, job, mail, prefill, schedule, steps, tailor, update
from antar.config import UserError

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-cache",
}
CONFLICTS = ("busy", "already_decided")
CODE_SECONDS = 120
CHECK_SECONDS = 30
UNUSED_CHECKS = 20  # 10 minutes

logger = logging.getLogger(__name__)
api = APIRouter(prefix="/api")


# Long steps


@dataclass
class Task:
    """A step that takes minutes; the page polls it."""

    name: str
    state: Literal["running", "done", "failed"] = "running"
    link: str = ""
    result: dict = field(default_factory=dict)
    error: dict | None = None


class Session:
    """What one `antar ui` remembers. The process lock allows only one task at a time, so one place is enough."""

    def __init__(self) -> None:
        self.task: Task | None = None
        self.claude: tuple[str, str] | None = None  # PKCE verifier and state of an open sign-in
        self.stop: Callable[[], None] = lambda: None
        self.was_used = False  # by an open page, since the last check
        self.was_opened = False  # with the icon, since the last look for an update
        self._codes: dict[str, float] = {}
        self._lock = threading.Lock()

    def is_working(self) -> bool:
        return self.task is not None and self.task.state == "running"

    def new_code(self) -> str:
        code = secrets.token_urlsafe(32)
        self._codes[code] = time.monotonic() + CODE_SECONDS
        return code

    def use_code(self, code: str) -> bool:
        """True once for each code. Other users of this computer can see it on the browser's command line."""
        return self._codes.pop(code, 0) > time.monotonic()

    def start(self, name: str, work: Callable[[Task], dict]) -> Task:
        with self._lock:
            if self.is_working():
                if self.task.name == name:
                    return self.task
                raise config.Busy("Another step is still running")
            self.task = Task(name)
            threading.Thread(target=_run, args=(self.task, work), daemon=True).start()
            return self.task


def _run(task: Task, work: Callable[[Task], dict]) -> None:
    try:
        with config.lock():
            task.result = work(task)
        task.state = "done"
    except Exception as e:
        if not isinstance(e, UserError):
            logger.exception("The step '%s' failed", task.name)
        task.error = _error(e)
        task.state = "failed"


def _error(error: Exception) -> dict[str, Any]:
    if not isinstance(error, UserError):
        return {"code": "failed", "value": ""}
    logger.warning("Web UI: %s", error)
    return {"code": error.code, "value": error.value}


@contextmanager
def _llm_errors() -> Iterator[None]:
    try:
        yield
    except UserError:
        raise
    except Exception as e:
        logger.exception("An LLM request failed")
        code, reason = steps.llm_problem(e)
        raise UserError(reason, code) from e


def _session(request: Request) -> Session:
    return request.app.state.session


CurrentSession = Annotated[Session, Depends(_session)]


# State and settings


@api.get("/state")
def state() -> dict[str, Any]:
    cfg = config.load()
    gmail = config.load_secrets()
    with db.connect() as conn:
        health = {key: db.get_state(conn, key) for key in ("llm", "linkedin", "cooldown_until")}
        waiting = db.waiting(conn)
    return {
        **health,
        "version": version("antar-agent"),
        "config": asdict(cfg),
        "missing": list(config.errors(cfg)),
        "gmail": {"address": gmail.get("gmail_address", ""), "saved": bool(gmail.get("gmail_app_password"))},
        "schedule": schedule.is_on(),
        "waiting": waiting,
    }


@api.get("/status")
def status(session: CurrentSession) -> dict[str, Any]:
    """Asked by every open page each minute, which also keeps the background server alive."""
    cfg = config.load()
    with db.connect() as conn:
        last_run, result, cooldown = (
            db.get_state(conn, key) for key in ("last_run", "last_run_result", "cooldown_until")
        )
    is_on = schedule.is_on()
    due = schedule.next_run(cfg, last_run, datetime.now().astimezone()) if is_on and not config.errors(cfg) else None
    return {
        "running": session.is_working() and session.task.name == "run",
        "last_run": last_run,
        "last_result": json.loads(result) if result else None,
        "next_run": db.iso(due) if due else "",
        "schedule": is_on,
        "cooldown_until": cooldown,
    }


@api.post("/run", status_code=202)
def run_now(session: CurrentSession) -> Task:
    """Active hours and the random delay belong to the schedule; every limit is checked by the run itself."""

    def work(task: Task) -> dict:
        job.run(config.load())
        return {}

    return session.start("run", work)


@api.get("/task")
def task(session: CurrentSession) -> Task | None:
    return session.task


@api.patch("/config")
def change_config(changes: dict[str, Any]) -> dict[str, Any]:
    with config.lock():
        steps.update(changes)
    return state()


@api.put("/schedule")
def switch_schedule(on: Annotated[bool, Body(embed=True)]) -> dict[str, bool]:
    schedule.turn_on() if on else schedule.turn_off()
    return {"on": on}


# CV


async def _cv_body(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > steps.MAX_CV_BYTES:
            raise steps.InvalidInput("The file is larger than 10 MB.", "cv_too_large")
    return bytes(data)


@api.put("/cv")
def upload_cv(data: Annotated[bytes, Depends(_cv_body)]) -> dict[str, Any]:
    with config.lock():
        steps.save_cv(data)
    return state()


@api.post("/cv/prefill", status_code=202)
def read_cv(session: CurrentSession) -> Task:
    """The values are only proposed; the user confirms them with a config change."""
    path = config.HOME / "cv.txt"
    if not path.exists():
        raise UserError("The CV is missing.", "cv_missing")

    def work(task: Task) -> dict:
        cfg, cv = config.load(), path.read_text(encoding="utf-8")
        with _llm_errors():
            found = prefill.extract(cfg, cv)
        filled = replace(cfg)
        prefill.fill(filled, found)
        return {
            "fields": {name: getattr(filled, name) for name in prefill.FIELDS},
            "private": steps.private_in_cv(found, cv),
        }

    return session.start("prefill", work)


# LLM


def _use(provider: str, model: str = "") -> dict[str, str]:
    cfg = config.load()
    with _llm_errors():
        model = model or steps.models(cfg, provider)[1]
        steps.use_model(cfg, provider, model)
    return {"model": model}


@api.post("/llm/chatgpt", status_code=202)
def connect_chatgpt(session: CurrentSession) -> Task:
    def work(task: Task) -> dict:
        def open_url(url: str) -> None:
            task.link = url
            webbrowser.open(url)

        with _llm_errors():
            chatgpt.sign_in(show=lambda text: None, open_url=open_url)
        return _use("chatgpt")

    return session.start("chatgpt", work)


@api.post("/llm/claude")
def start_claude(session: CurrentSession, accept_risk: Annotated[bool, Body(embed=True)]) -> dict[str, str]:
    if not accept_risk:
        raise UserError("The risk was not accepted.", "risk_not_accepted")
    url, *session.claude = claude.authorize_url()
    webbrowser.open(url)
    return {"url": url}


@api.post("/llm/claude/code")
def finish_claude(session: CurrentSession, code: Annotated[str, Body(embed=True)]) -> dict[str, str]:
    if not session.claude:
        raise UserError("Start the Claude sign-in first.", "sign_in_not_started")
    with config.lock():
        claude.finish_sign_in(code, *session.claude)
        session.claude = None
        return _use("claude")


@api.post("/llm/claude/key")
def connect_claude_key(key: Annotated[str, Body(embed=True)]) -> dict[str, str]:
    with config.lock():
        with _llm_errors():
            steps.save_claude_key(key.strip())
        return _use("claude")


@api.get("/llm/models")
def list_models() -> dict[str, Any]:
    with config.lock(), _llm_errors():
        cfg = config.load()
        models, model = steps.models(cfg, cfg.llm_provider)
    return {"models": models, "model": model}


@api.put("/llm/model")
def change_model(model: Annotated[str, Body(embed=True)]) -> dict[str, str]:
    with config.lock():
        return _use(config.load().llm_provider, model)


# Gmail and LinkedIn


@api.put("/gmail")
def connect_gmail(address: Annotated[str, Body()], password: Annotated[str, Body()]) -> dict[str, Any]:
    try:
        address = steps.check_email(address.strip())
    except steps.InvalidInput as e:
        raise steps.InvalidFields(["address"]) from e
    if not (password := "".join(password.split())):
        raise steps.InvalidFields(["password"])
    with config.lock():
        steps.save_gmail(address, password)
    return state()


@api.post("/gmail/test")
def test_gmail() -> dict[str, str]:
    if not config.load_secrets().get("gmail_address"):
        raise UserError("Gmail is not connected.", "gmail_missing")
    cfg = config.load()
    steps.send_test_email(cfg)
    return {"to": cfg.email}


@api.post("/linkedin", status_code=202)
def connect_linkedin(session: CurrentSession) -> Task:
    def work(task: Task) -> dict:
        steps.connect_linkedin()
        cfg = config.load()
        if not steps.can_test_search(cfg):
            return {"search": "skipped"}
        return {"search": "warning" if steps.test_search(cfg) else "ok"}

    return session.start("linkedin", work)


# Dashboard


@api.get("/posts")
def posts(
    name: Annotated[Literal["waiting", "applied", "link"], Query(alias="list")],
    page: Annotated[int, Query(ge=1)] = 1,
) -> dict[str, Any]:
    return approvals.page(config.load(), name, page)


@api.get("/stats")
def stats(days: Literal["7", "30"] = "7") -> dict[str, Any]:
    return approvals.stats(int(days))


@api.post("/posts/{key}/approve")
def approve(
    key: str,
    subject: Annotated[str, Body()],
    body: Annotated[str, Body()],
    original_cv: Annotated[bool, Body()] = False,
) -> dict[str, str]:
    with config.lock():
        return approvals.approve(config.load(), key, subject, body, original_cv)


@api.post("/posts/{key}/reject")
def reject(key: str) -> dict[str, str]:
    with config.lock():
        approvals.reject(config.load(), key)
    return {"result": "skipped"}


@api.post("/posts/{key}/cv", status_code=202)
def write_cv(session: CurrentSession, key: str) -> Task:
    """Write the CV for a job that the user applies to themselves."""
    cfg = config.load()
    with db.connect() as conn:
        row = db.get_post(conn, key)
    if not row or row["status"] != "link" or not cfg.tailor_cv:
        raise UserError("There is no CV to write for this post.", "cv_not_found")

    def work(task: Task) -> dict:
        with _llm_errors():
            tailor.create(cfg, key, row["role"], row["body"])
        return {}

    return session.start(f"cv-{key}", work)


@api.get("/posts/{key}/cv")
def get_cv(key: str) -> FileResponse:
    cfg = config.load()
    with db.connect() as conn:
        row = db.get_post(conn, key)
    if not (file := row and tailor.file_for(cfg, row)):
        raise UserError("There is no CV for this post.", "cv_not_found")
    name = mail.cv_filename(cfg)
    return FileResponse(file, media_type="application/pdf", filename=name, content_disposition_type="inline")


# The server


@api.get("/update")
def check_for_update(session: CurrentSession) -> dict[str, Any]:
    hours = update.CHECK_HOURS_ICON if session.was_opened else update.CHECK_HOURS
    session.was_opened = False
    return update.check(hours)


@api.post("/update", status_code=202)
def start_update(session: CurrentSession) -> dict:
    """The helper starts a new server, and the open page signs in to it with its old cookie."""
    if session.is_working():
        raise config.Busy("A step is still running")
    update.start()
    session.stop()
    return {}


@api.post("/link")
def new_link(session: CurrentSession) -> dict[str, str]:
    """For `antar open`, which knows the token but must not put it on a command line."""
    session.was_opened = True
    return {"code": session.new_code()}


@api.post("/stop")
def stop(session: CurrentSession) -> dict:
    if session.is_working():
        raise config.Busy("A step is still running")
    session.stop()
    return {}


# The app


def _user_error(request: Request, error: UserError) -> JSONResponse:
    content = _error(error)
    status = 409 if error.code in CONFLICTS else 400
    if isinstance(error, steps.InvalidFields):
        status, content["fields"] = 422, error.fields
    elif isinstance(error, approvals.GuardRefused):
        status, content["problems"] = 422, [{"code": code, "value": value} for code, value in error.problems]
    return JSONResponse(content, status)


def _invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    names = sorted({str(item["loc"][-1]) for item in error.errors()})
    return JSONResponse({"code": "invalid", "value": "", "fields": names}, 422)


def _unexpected(request: Request, error: Exception) -> JSONResponse:
    logger.error("Unexpected error in %s %s", request.method, request.url.path, exc_info=error)
    return JSONResponse(_error(error), 500)


def create_app(port: int, secret: str, static: Path) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.session = Session()
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    cookie = f"antar_{port}"  # browsers share cookies between ports

    def is_token(value: str | None) -> bool:
        return secrets.compare_digest((value or "").encode(), secret.encode())

    def refusal(request: Request) -> JSONResponse | None:
        """Other websites must not reach Antar, by DNS rebinding or by sending requests to localhost."""
        host = request.headers.get("host")
        if host not in hosts:
            return JSONResponse({"code": "forbidden", "value": ""}, 403)
        # SameSite ignores ports, so a page on another local port needs this check.
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") != f"http://{host}":
            return JSONResponse({"code": "forbidden", "value": ""}, 403)
        if request.url.path.startswith("/api/") and not is_token(request.cookies.get(cookie)):
            return JSONResponse({"code": "no_session", "value": ""}, 401)
        return None

    @app.middleware("http")
    async def protect(request: Request, call_next: Callable) -> Response:
        response = refusal(request)
        if not response:
            if request.url.path.startswith("/api/"):
                app.state.session.was_used = True
            response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    @app.get("/")
    def index(session: CurrentSession, code: str = "", token: str = "") -> Response:
        if not code and not token:
            return FileResponse(static / "index.html")
        if token and not is_token(token):
            return JSONResponse({"code": "forbidden", "value": ""}, 403)
        response = RedirectResponse("/", 303)
        if token or session.use_code(code):  # with an old code, the page explains how to open Antar
            response.set_cookie(cookie, secret, httponly=True, samesite="strict")
        return response

    app.include_router(api)
    app.mount("/", StaticFiles(directory=static))
    app.add_exception_handler(UserError, _user_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(Exception, _unexpected)
    return app


def open_socket(port: int) -> socket.socket:
    """This computer only; another free port if the wanted one is in use."""
    for number in (port, 0):
        server = socket.socket()
        if os.name != "nt":  # on Windows it would share a port that is in use
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(("127.0.0.1", number))
            server.listen()  # the browser may connect before uvicorn is ready
            return server
        except OSError:
            server.close()
    raise UserError("No free port was found for the web page.")


def stop_when_unused(session: Session) -> None:
    """Every open page asks for the status each minute. Counting checks, not time, ignores a sleeping computer."""
    unused = 0
    while unused < UNUSED_CHECKS:
        time.sleep(CHECK_SECONDS)
        unused = 0 if session.was_used or session.is_working() else unused + 1
        session.was_used = False
    logger.info("No page is open; the UI server stops")
    session.stop()


def serve(port: int, background: bool = False, resume: bool = False) -> None:
    """Serve until Ctrl+C or a request to stop. In the background, `antar open` opens the page.

    With `resume`, an open page stays signed in: the port and the token of the last server are used again.
    """
    static = Path(str(files("antar"))) / "ui_static"
    if not (static / "index.html").exists():
        raise UserError(
            "This copy of Antar has no web page. Install it with: uv tool install antar-agent\n"
            "From source, build it with Node 24: npm --prefix web ci && npm --prefix web run build"
        )
    with config.lock("server", wait=0.2):  # a look at the lock can hold it for a moment
        file = config.HOME / "server.json"
        last = json.loads(file.read_text(encoding="utf-8")) if resume and file.exists() else {}
        file.unlink(missing_ok=True)
        connection = open_socket(last.get("port", port))
        port = connection.getsockname()[1]
        token = last.get("token") or secrets.token_urlsafe(32)
        config.write_private(file.name, json.dumps({"port": port, "token": token}))
        app = create_app(port, token, static)
        # The access log would contain the token.
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_config=None))
        app.state.session.stop = lambda: setattr(server, "should_exit", True)
        if background:
            threading.Thread(target=stop_when_unused, args=(app.state.session,), daemon=True).start()
        else:
            url = f"http://127.0.0.1:{port}/?token={token}"
            print(f"Antar is open in your browser. If not, use this link:\n{url}\nPress Ctrl+C to stop.", flush=True)
            webbrowser.open(url)
        server.run(sockets=[connection])
