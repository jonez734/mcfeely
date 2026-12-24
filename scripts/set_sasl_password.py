#!/usr/bin/env python3
"""Set a Postoffice SASL password using OpenSSL SHA-512 crypt.

The password is read through a hidden prompt and sent to OpenSSL on stdin.
Only the resulting $6$ hash is written to postoffice.sasl_password; neither
the plaintext nor hash is printed or placed in process arguments.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import subprocess
import sys

import psycopg

MONIKER_RE = re.compile(r"[A-Za-z0-9_]+(?::[A-Za-z0-9_]+)?\Z")
UPSERT_SQL = """
    INSERT INTO postoffice.sasl_password
        (member_moniker, crypt_hash, enabled, datecreated, dateupdated, updated_by)
    VALUES (%s, %s, TRUE, NOW(), NOW(), %s)
    ON CONFLICT (member_moniker)
    DO UPDATE SET
        crypt_hash = EXCLUDED.crypt_hash,
        enabled = TRUE,
        dateupdated = NOW(),
        updated_by = EXCLUDED.updated_by
"""


def openssl_sha512_crypt(password: str) -> str:
    """Return an OpenSSL-generated SHA-512 crypt hash without argv exposure."""
    try:
        result = subprocess.run(
            ["openssl", "passwd", "-6", "-stdin"],
            input=(password + "\n").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("OpenSSL could not generate the SHA-512 crypt hash") from exc

    crypt_hash = result.stdout.decode("ascii", errors="strict").strip()
    if not crypt_hash.startswith("$6$"):
        raise RuntimeError("OpenSSL returned an unexpected password-hash format")
    return crypt_hash


def store_hash(
    *, database: str, db_user: str, socket_dir: str,
    member_moniker: str, updated_by: str, crypt_hash: str,
) -> None:
    """Require the member's canonical APPROVED flag and store the hash."""
    conninfo = {
        "dbname": database,
        "user": db_user,
        "host": socket_dir,
    }
    with psycopg.connect(**conninfo) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT engine.member_is_approved(%s) IS TRUE",
                (member_moniker,),
            )
            row = cur.fetchone()
            if row is None or row[0] is not True:
                raise RuntimeError(
                    f"member {member_moniker!r} is not approved; no password was changed"
                )
            cur.execute(UPSERT_SQL, (member_moniker, crypt_hash, updated_by))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("member_moniker", help="member whose SASL password to set")
    parser.add_argument(
        "--databasename",
        "--database",
        dest="database",
        default=os.environ.get("POSTOFFICE_DATABASE", "zoid6"),
        help="PostgreSQL database (default: POSTOFFICE_DATABASE or zoid6)",
    )
    parser.add_argument(
        "--db-user",
        default=os.environ.get("PGUSER", "jam"),
        help="PostgreSQL role using local peer auth (default: PGUSER or jam)",
    )
    parser.add_argument(
        "--socket-dir",
        default=os.environ.get("PGHOST", "/run/postgresql"),
        help="PostgreSQL Unix-socket directory (default: PGHOST or /run/postgresql)",
    )
    parser.add_argument(
        "--updated-by",
        help="audit moniker (default: the target member moniker)",
    )
    args = parser.parse_args(argv)

    if not MONIKER_RE.fullmatch(args.member_moniker):
        parser.error("member_moniker has an invalid format")
    if not sys.stdin.isatty():
        parser.error("run interactively so the password is not read from a pipe")

    password = getpass.getpass("New Cyrus SASL password: ")
    confirmation = getpass.getpass("Repeat Cyrus SASL password: ")
    if not password:
        parser.error("password cannot be empty")
    if password != confirmation:
        parser.error("passwords do not match")

    try:
        crypt_hash = openssl_sha512_crypt(password)
        store_hash(
            database=args.database,
            db_user=args.db_user,
            socket_dir=args.socket_dir,
            member_moniker=args.member_moniker,
            updated_by=args.updated_by or args.member_moniker,
            crypt_hash=crypt_hash,
        )
    except (RuntimeError, psycopg.Error) as exc:
        parser.exit(1, f"SASL password update failed: {exc}\n")

    print(f"Updated enabled SHA-512 SASL password for {args.member_moniker}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
