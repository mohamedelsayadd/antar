"""Command line entry point."""

import argparse
import logging
import sys
import uuid

from antar import config
from antar.config import UserError

STEPS = ("profile", "cv", "llm", "search", "gmail", "linkedin", "settings", "schedule")

logger = logging.getLogger("antar")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="antar", description="Finds LinkedIn hiring posts and applies by email.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    setup = commands.add_parser("setup", help="set up Antar, or change one step")
    setup.add_argument("step", nargs="?", choices=STEPS)
    page = commands.add_parser("ui", help="set up Antar and approve emails in your browser")
    page.add_argument("--port", type=int, default=8765, help="another free port is used if it is taken")
    commands.add_parser("run", help="search and apply once, now")
    commands.add_parser("status", help="show the last run and the health of each login")
    login = commands.add_parser("login", help="sign in again")
    login.add_argument("service", choices=["chatgpt", "claude", "linkedin"])
    switch = commands.add_parser("schedule", help="turn the hourly search on or off")
    switch.add_argument("state", choices=["on", "off"])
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
                print("Starting Antar...", flush=True)  # loading the agent takes a few seconds
                from antar import ui

                ui.serve(args.port)
            case "run":
                run()
            case "status":
                from antar import job

                print(job.status(config.load()))
            case "schedule":
                from antar import schedule

                schedule.turn_on() if args.state == "on" else schedule.turn_off()
                print(f"The schedule is {args.state}.")
            case "tick":
                tick()
            case "login":
                login(args.service)
    except UserError as e:
        logger.warning("antar %s stopped: %s", args.command, e)
        print(e, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.", file=sys.stderr)
        return 130
    except Exception:
        logger.exception("Unexpected error in 'antar %s'", args.command)
        print(f"Something went wrong. Details are in {config.HOME / 'antar.log'}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
