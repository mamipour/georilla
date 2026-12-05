"""Administration commands.

    uv run python -m backend.app.cli create-user NAME
    uv run python -m backend.app.cli set-password NAME
    uv run python -m backend.app.cli same-world-check EXPERIMENT_ID

The password is read from a prompt, or from standard input with --password-stdin.
same-world-check tests the interval method on a finished Experiment whose two
worlds are the same (see services/calibration.py).
"""
from __future__ import annotations

import argparse
import getpass
import sys
import uuid

from sqlalchemy import select

from backend.app.db import session_scope
from backend.app.models import User
from backend.app.services.accounts import AccountError, create_user, set_password
from backend.app.services.calibration import CalibrationError, same_world_check


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        raise AccountError("the two passwords differ")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("create-user", "Create a user who can sign in"), ("set-password", "Reset a user's password")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("username")
        sub.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    check = commands.add_parser("same-world-check", help="Test the interval method on a same-world experiment")
    check.add_argument("experiment_id", type=uuid.UUID)
    stats = commands.add_parser("run-stats", help="count recent runs by status and failed runs by cause")
    stats.add_argument("--hours", type=int, default=24)
    args = parser.parse_args(argv)

    if args.command == "run-stats":
        from backend.app.services.overview import run_counts

        with session_scope() as db:
            counts = run_counts(db, hours=args.hours)
        print(f"{counts['total']} runs in the last {counts['hours']} hours")
        for title, key in (("by status", "by_status"), ("by kind", "by_kind"), ("failed, by cause", "failures")):
            if counts[key]:
                print(f"  {title}: " + ", ".join(f"{name} {count}" for name, count in counts[key].items()))
        return 0

    if args.command == "same-world-check":
        try:
            with session_scope() as db:
                found = same_world_check(db, args.experiment_id)
        except CalibrationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"{found['false_alarms']} of {found['splits']} same-world comparisons returned a verdict "
            f"(allowed: {found['allowed']}); {found['questions']} questions, "
            f"{found['runs_per_question']} runs each."
        )
        print("PASSED" if found["passed"] else "FAILED: the interval method raises too many false alarms")
        return 0 if found["passed"] else 2

    try:
        password = _read_password(args.password_stdin)
        with session_scope() as db:
            if args.command == "create-user":
                create_user(db, args.username, password)
                print(f"created user {args.username}")
            else:
                user = db.scalar(select(User).where(User.username == args.username))
                if user is None:
                    raise AccountError(f"no user named {args.username!r}")
                set_password(db, user, password)
                print(f"password changed for {args.username}; all sessions signed out")
    except AccountError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
