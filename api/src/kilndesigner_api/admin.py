"""Operator CLI helpers for Kilndesigner user account administration (``kilndesigner-admin``)."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence

from sqlalchemy import delete, select

from kilndesigner_api import auth, db
from kilndesigner_api.settings import get_settings


async def reset_user_password(database_url: str, email: str, new_password: str) -> None:
    """Update a user's scrypt password hash and revoke all of their active sessions."""
    normalized = auth.normalize_email(email)
    validated = auth.validate_password(new_password)
    engine = db.make_engine(database_url)
    sessions = db.make_sessions(engine)
    try:
        async with sessions() as s:
            user = await s.scalar(select(db.AppUser).where(db.AppUser.email == normalized))
            if user is None:
                raise LookupError(f"no account found for {normalized}")
            user.password_hash = auth.hash_password(validated)
            await s.execute(delete(db.UserSession).where(db.UserSession.user_id == user.id))
            await s.commit()
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kilndesigner-admin",
        description="Administrative helpers for Kilndesigner user accounts.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser(
        "reset-password",
        help="Reset a user's password and revoke all existing sessions.",
    )
    reset.add_argument("--email", required=True, help="Account email address.")
    reset.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the new password from stdin (avoids shell history).",
    )
    reset.add_argument(
        "--database-url",
        default=None,
        help="Database URL (defaults to KILNDESIGNER_DATABASE_URL).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    database_url = args.database_url or get_settings().database_url
    if args.password_stdin:
        new_password = sys.stdin.readline().rstrip("\r\n")
    else:
        new_password = os.environ.get("KILNDESIGNER_RESET_PASSWORD", "")
    if not new_password:
        print(
            "Provide the new password via --password-stdin or KILNDESIGNER_RESET_PASSWORD.",
            file=sys.stderr,
        )
        return 2
    try:
        asyncio.run(reset_user_password(database_url, args.email, new_password))
    except (ValueError, LookupError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Password reset and sessions revoked for {args.email.strip().lower()}.")
    return 0


def cli() -> None:
    raise SystemExit(main())
