#!/usr/bin/env python3
"""Append a small, idempotent set of Postoffice fixtures to Jam's INBOX.

No MTA is used. Cyrus receives the messages through IMAP APPEND over verified
TLS. The password is requested interactively and is never accepted on the
command line or written to disk.
"""

from __future__ import annotations

import argparse
import getpass
import imaplib
import os
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime

FIXTURE_PREFIX = "postoffice-jam-fixture"


def build_fixtures() -> list[tuple[str, bytes]]:
    """Return three clearly marked messages with stable fixture IDs."""
    now = format_datetime(datetime.now(timezone.utc))
    fixtures: list[tuple[str, EmailMessage]] = []

    plain = EmailMessage(policy=SMTP)
    plain["Subject"] = "Postoffice fixture 001: plain text"
    plain.set_content(
        "Synthetic Postoffice IMAP fixture 001.\n"
        "This message was added for local UI/read/claim testing.\n"
    )
    fixtures.append(("001", plain))

    multiline = EmailMessage(policy=SMTP)
    multiline["Subject"] = "Postoffice fixture 002: multiline body"
    multiline.set_content(
        "Synthetic fixture 002.\n\n"
        "Line one.\n"
        "Line two.\n"
        "Line three.\n"
    )
    fixtures.append(("002", multiline))

    alternative = EmailMessage(policy=SMTP)
    alternative["Subject"] = "Postoffice fixture 003: text and HTML"
    alternative.set_content("Synthetic fixture 003 plain-text body.\n")
    alternative.add_alternative(
        "<html><body><p>Synthetic fixture 003 HTML body.</p></body></html>",
        subtype="html",
    )
    fixtures.append(("003", alternative))

    result: list[tuple[str, bytes]] = []
    for suffix, message in fixtures:
        fixture_id = f"{FIXTURE_PREFIX}-{suffix}"
        message["From"] = "Postoffice Fixtures <postoffice-fixture@example.invalid>"
        message["To"] = "jam@minotaur"
        message["Date"] = now
        message["Message-ID"] = f"<{fixture_id}@postoffice-fixtures.invalid>"
        message["X-Postoffice-Fixture-ID"] = fixture_id
        result.append((fixture_id, message.as_bytes(policy=SMTP)))
    return result


def connect(host: str, port: int, ca_file: str, password: str) -> imaplib.IMAP4_SSL:
    context = ssl.create_default_context(cafile=ca_file)
    client = imaplib.IMAP4_SSL(
        host,
        port,
        ssl_context=context,
        timeout=10,
    )
    try:
        client.login("jam", password)
    except (imaplib.IMAP4.error, OSError):
        try:
            client.shutdown()
        except (imaplib.IMAP4.error, OSError):
            pass
        raise
    return client


def existing_fixture_ids(
    host: str, port: int, ca_file: str, password: str, fixture_ids: list[str]
) -> set[str]:
    client = connect(host, port, ca_file, password)
    try:
        status, _ = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Jam's INBOX could not be opened read-only")
        existing: set[str] = set()
        for fixture_id in fixture_ids:
            status, data = client.search(
                None, "HEADER", "X-Postoffice-Fixture-ID", fixture_id
            )
            if status != "OK":
                raise RuntimeError("Could not search Jam's INBOX for fixture IDs")
            if data and data[0].strip():
                existing.add(fixture_id)
        return existing
    finally:
        client.logout()


def append_fixtures(
    host: str,
    port: int,
    ca_file: str,
    password: str,
    fixtures: list[tuple[str, bytes]],
    existing: set[str],
) -> int:
    missing = [(fixture_id, raw) for fixture_id, raw in fixtures if fixture_id not in existing]
    if not missing:
        print("All Postoffice fixtures are already in Jam's INBOX; nothing appended.")
        return 0

    client = connect(host, port, ca_file, password)
    appended = 0
    try:
        for fixture_id, raw in missing:
            status, _ = client.append("INBOX", None, None, raw)
            if status != "OK":
                raise RuntimeError(f"Cyrus APPEND failed for fixture {fixture_id}")
            appended += 1
            print(f"Appended fixture {fixture_id}")
    finally:
        client.logout()
    return appended


def missing_fixture_ids(
    fixture_ids: list[str], existing: set[str]
) -> list[str]:
    """Return fixture IDs not present in the mailbox, preserving input order."""
    return [fixture_id for fixture_id in fixture_ids if fixture_id not in existing]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="only report fixture IDs already present; never append messages",
    )
    parser.add_argument("--host", default=os.environ.get("POSTOFFICE_CYRUS_HOST", "minotaur"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("POSTOFFICE_CYRUS_PORT", "993")))
    parser.add_argument(
        "--ca-file",
        default=os.environ.get(
            "POSTOFFICE_CYRUS_CA_FILE", "/etc/pki/cyrus-imapd/cyrus-imapd-ca.pem"
        ),
    )
    args = parser.parse_args()
    password = getpass.getpass("Jam IMAP/PAM password: ")
    if not password:
        parser.error("password cannot be empty")

    fixtures = build_fixtures()
    try:
        existing = existing_fixture_ids(
            args.host,
            args.port,
            args.ca_file,
            password,
            [fixture_id for fixture_id, _ in fixtures],
        )
        if args.check_only:
            missing = missing_fixture_ids(
                [fixture_id for fixture_id, _ in fixtures], existing
            )
            for fixture_id in [fixture_id for fixture_id, _ in fixtures]:
                state = "MISSING" if fixture_id in missing else "present"
                print(f"{fixture_id}: {state}")
            if missing:
                return 1
            print("All Postoffice fixtures are present in Jam's INBOX.")
            return 0
        appended = append_fixtures(
            args.host, args.port, args.ca_file, password, fixtures, existing
        )
    except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
        parser.exit(1, f"Fixture append failed: {type(exc).__name__}: {exc}\n")

    print(f"Done: {appended} fixture message(s) added to Jam's INBOX.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
