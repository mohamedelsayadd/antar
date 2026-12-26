"""Command line entry point."""

import argparse
import logging
import sys
import uuid
from importlib.metadata import version

from antar import config
from antar.config import UserError

STEPS = ("profile", "cv", "llm", "search", "gmail", "linkedin", "settings", "schedule")

logger = logging.getLogger("antar")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="antar", description="Finds LinkedIn hiring posts and applies by email.")
    parser.add_argument("--version", action="version", version=version("antar-agent"))
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    setup = commands.add_parser("setup", help="set up Antar, or change one step")
    setup.add_argument("step", nargs="?", choices=STEPS)
    page = commands.add_parser("ui", help="set up Antar and approve emails in your browser")
    page.add_argument("--port", type=int, default=8765, help="another free port is used if it is taken")
    page.add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    page.add_argument("--resume", action="store_true", help=argparse.SUPPRESS)
    window = commands.add_parser("open", help="open Antar in its own window, as its icon does")
    window.add_argument("--no-browser", action="store_true", help="only start it and print its address")
    stop = commands.add_parser("stop", help="stop the page that runs in the background")
    stop.add_argument("--for-update", action="store_true", help=argparse.SUPPRESS)  # for the installers
    commands.add_parser("install-browser", help="install the browser that Antar searches with")
    commands.add_parser("shortcut", help="create the Antar icon again")
    commands.add_parser("run", help="search and apply once, now")
    commands.add_parser("status", help="show the last run and the health of each login")
    login = commands.add_parser("login", help="sign in again")
    login.add_argument("service", choices=["chatgpt", "claude", "linkedin"])
    switch = commands.add_parser("schedule", help="turn the hourly search on or off")
    switch.add_argument("state", choices=["on", "off"])
    commands.add_parser("uninstall", help="remove Antar, and your data if you want")
    commands.add_parser("tick", help="do what is due now (started by the schedule)")
    return parser


def setup(step: str | None) -> None:
    from antar import wizard

    with config.lock():
        wizard.setup(config.load(), step)


def run() -> None:
    from antar import job

    with config.lock():
        print(job.run(config.load()))


def login(service: str) -> None:
    from antar import wizard

    with config.lock():
        if service == "linkedin":
            wizard.login_linkedin()
        else:
            wizard.login_llm(config.load(), service, choose_model=True)


def show_ui(port: int, background: bool, resume: bool) -> None:
    from antar import window

    if not background and window.is_running():
        print("Antar is already running. Opening it...")
        window.show()
        return
    if not background:
        print("Starting Antar...", flush=True)  # loading the agent takes a few seconds
    from antar import ui

    ui.serve(port, background, resume)


def uninstall() -> int:
    from antar import update

    answer = input("Also delete your data (CV, sign-ins, history)? [y/N] ")
    return update.uninstall(delete_data=answer.strip().lower() in ("y", "yes"))


def failed(command: str, message: str) -> int:
    print(message, file=sys.stderr)
    if command == "open":
        from antar import window

        window.tell(message)
    return 1


def tick() -> None:
    try:
        with config.lock("tick"):  # before the imports: an update may be replacing them
            from antar import schedule

            schedule.tick(config.load())
    except config.Busy:
        logger.info("Another scheduled job or an update is running")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config.setup_logging(uuid.uuid4().hex[:8])
    try:
        match args.command:
            case "setup":
                setup(args.step)
            case "ui":
                show_ui(args.port, args.background, args.resume)
            case "open":
                from antar import window

                address = window.show(in_browser=not args.no_browser)
                print(f"Antar is running at {address}")
            case "stop" if args.for_update:
                from antar import running

                running.stop_for_update()
            case "stop":
                from antar import window

                window.stop()
                print("Antar's page is closed. The schedule is not changed.")
            case "install-browser":
                from antar import linkedin

                linkedin.set_up_browser()
            case "shortcut":
                from antar import shortcut

                shortcut.create()
                print("The Antar icon is in your menu, and on your desktop if you have one.")
            case "run":
                run()
            case "status":
                from antar import job

                print(job.status(config.load()))
            case "schedule":
                from antar import schedule

                schedule.turn_on() if args.state == "on" else schedule.turn_off()
                print(f"The schedule is {args.state}.")
            case "uninstall":
                return uninstall()
            case "tick":
                tick()
            case "login":
                login(args.service)
    except UserError as e:
        logger.warning("antar %s stopped: %s", args.command, e)
        return failed(args.command, str(e))
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        if getattr(args, "for_update", False):
            print("To retry, run the same install line again; that is safe.", file=sys.stderr)
        return 130
    except Exception:
        logger.exception("Unexpected error in 'antar %s'", args.command)
        return failed(args.command, f"Something went wrong. Details are in {config.HOME / 'antar.log'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
