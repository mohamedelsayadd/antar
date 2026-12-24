"""Command line entry point."""

import argparse
import logging
import sys
import uuid

from antar import config
from antar.config import UserError

logger = logging.getLogger("antar")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="antar", description="Finds LinkedIn hiring posts and applies by email.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    login = commands.add_parser("login", help="sign in again")
    login.add_argument("service", choices=["chatgpt", "claude", "linkedin"])
    return parser


def login(service: str) -> None:
    from antar import wizard

    cfg = config.load()
    with config.lock():
        if service == "linkedin":
            wizard.login_linkedin()
        else:
            wizard.login_llm(cfg, service, choose_model=True)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config.setup_logging(uuid.uuid4().hex[:8])
    try:
        if args.command == "login":
            login(args.service)
    except UserError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except Exception:
        logger.exception("Unexpected error in 'antar %s'", args.command)
        print(f"Something went wrong. Details are in {config.HOME / 'antar.log'}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
