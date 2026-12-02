"""Local account initialization commands."""

from __future__ import annotations

import argparse
from getpass import getpass

from .db import SessionLocal, init_db
from .services.auth import AccountError, create_initial_admin


def main() -> int:
    parser = argparse.ArgumentParser(prog="mastery-lab")
    commands = parser.add_subparsers(dest="command", required=True)
    create_admin = commands.add_parser("create-admin", help="Create the initial administrator and claim legacy data")
    create_admin.add_argument("--email", required=True)
    args = parser.parse_args()

    password = getpass("管理员密码（至少 12 位）: ")
    confirmation = getpass("再次输入密码: ")
    if password != confirmation:
        parser.error("两次输入的密码不一致")
    init_db()
    try:
        with SessionLocal() as session:
            user = create_initial_admin(session, args.email, password)
    except AccountError as exc:
        parser.error(str(exc))
    print(f"已创建管理员 {user.email}；旧课程和学习数据已归属该账号。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
