"""Administration commands.

    uv run python -m backend.app.cli create-user NAME
    uv run python -m backend.app.cli set-password NAME

The password is read from a prompt, or from standard input with --password-stdin.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from backend.app.db import session_scope
from backend.app.models import User
from backend.app.services.accounts import AccountError, create_user, set_password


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
    args = parser.parse_args(argv)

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
