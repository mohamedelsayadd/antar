"""Replaces or removes Antar after it has ended, because Windows locks the files of a running program.

Runs as a copy outside Antar's environment, with the Python that the environment is based on. Standard library only.
"""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


def main(job: dict) -> int:
    sys.stdin.buffer.read()  # ends when Antar has ended
    home = Path(job["home"])
    log = open(home / "update.log", "wb") if job["log"] else None
    connections = []
    code = 1
    try:
        for name in job["locks"]:
            connections.append(sqlite3.connect(home / f"{name}.db", timeout=60, isolation_level=None))
            connections[-1].execute("BEGIN EXCLUSIVE")
        code = 0
        for command in job["commands"]:
            if code := run(command, log):
                break
    except (OSError, sqlite3.Error) as e:
        if log:
            log.write(f"{e}\n".encode())
        code = 1
    finally:
        for connection in connections:
            connection.close()
        if log:
            log.close()
    if job["restart"]:
        start(job["restart"])
    if job["delete"]:
        shutil.rmtree(home, ignore_errors=True)
    if message := job["messages"][1 if code else 0]:
        print(message, flush=True)
    return code


def run(command: list[str], log, seconds: float = 15) -> int:
    """Try again for a while: Windows needs a moment to let go of the files."""
    deadline = time.monotonic() + seconds
    while True:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        if not result.returncode or time.monotonic() > deadline:
            return result.returncode
        time.sleep(1)


def start(command: list[str]) -> None:
    if sys.platform == "win32":
        options = {"creationflags": subprocess.CREATE_NO_WINDOW}
    else:
        options = {"start_new_session": True}
    streams = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    subprocess.Popen(command, **streams, **options)


if __name__ == "__main__":
    try:
        exit_code = main(json.loads(sys.argv[1]))
    finally:
        shutil.rmtree(Path(__file__).parent, ignore_errors=True)
    sys.exit(exit_code)
