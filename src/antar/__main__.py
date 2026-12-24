"""Command line entry point."""

import argparse
import logging
import sys
import uuid

from antar import config

logger = logging.getLogger("antar")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="antar", description="Finds LinkedIn hiring posts and applies by email.")
    parser.add_subparsers(dest="command", required=True, metavar="command")
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)
    config.setup_logging(uuid.uuid4().hex[:8])
    return 0


if __name__ == "__main__":
    sys.exit(main())
