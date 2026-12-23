"""Read-only integration checks for an already provisioned Cyrus account.

This module assumes the selected IMAP account and ``shared/trouble`` mailbox
already exist. It never creates or deletes a mailbox, changes an ACL, or writes
a message/flag/claim. By default it uses ``jam``; set
``POSTOFFICE_CYRUS_USERNAME`` to use a dedicated test account. Set its password
with ``POSTOFFICE_CYRUS_PASSWORD`` (or ``JAM_IMAP_PASSWORD`` for compatibility).
"""

import imaplib
import os
import ssl
import unittest
from types import SimpleNamespace

import pytest

from postoffice import imap_lib


pytestmark = pytest.mark.integration

IMAP_HOST = os.environ.get("POSTOFFICE_CYRUS_HOST", "minotaur")
IMAP_PORT = int(os.environ.get("POSTOFFICE_CYRUS_PORT", "993"))
IMAP_CA_FILE = os.environ.get(
    "POSTOFFICE_CYRUS_CA_FILE", "/etc/pki/cyrus-imapd/cyrus-imapd-ca.pem"
)
IMAP_USERNAME = os.environ.get("POSTOFFICE_CYRUS_USERNAME", "jam")
SHARED_MAILBOX = os.environ.get("POSTOFFICE_CYRUS_MAILBOX", "shared/trouble")


def _test_password() -> str:
    password = os.environ.get("POSTOFFICE_CYRUS_PASSWORD")
    if not password and IMAP_USERNAME == "jam":
        password = os.environ.get("JAM_IMAP_PASSWORD")
    if not password:
        variable = (
            "POSTOFFICE_CYRUS_PASSWORD (or JAM_IMAP_PASSWORD)"
            if IMAP_USERNAME == "jam"
            else "POSTOFFICE_CYRUS_PASSWORD"
        )
        raise unittest.SkipTest(
            f"Set {variable} to run read-only Cyrus integration checks"
        )
    return password


def _verified_ssl_context() -> ssl.SSLContext:
    """Trust the configured Cyrus CA while retaining hostname verification."""
    return ssl.create_default_context(cafile=IMAP_CA_FILE)


def _enable_command_trace_after_login(imap: imaplib.IMAP4) -> None:
    """Optionally trace protocol commands, never the authentication exchange."""
    if os.environ.get("POSTOFFICE_CYRUS_IMAP_DEBUG") == "1":
        imap.debug = 4


def _login_as_test_user() -> imaplib.IMAP4_SSL:
    password = _test_password()
    imap = imaplib.IMAP4_SSL(
        IMAP_HOST,
        IMAP_PORT,
        ssl_context=_verified_ssl_context(),
        timeout=10,
    )
    try:
        imap.login(IMAP_USERNAME, password)
    except Exception:
        try:
            imap.shutdown()
        except Exception:
            pass
        raise
    _enable_command_trace_after_login(imap)
    return imap


class TestExistingMailboxReadOnly(unittest.TestCase):
    """Exercise existing personal/shared mailboxes without changing them."""

    def test_user_can_select_personal_inbox_read_only(self):
        imap = _login_as_test_user()
        try:
            self.assertTrue(imap_lib.select_mailbox(imap, "INBOX", readonly=True))
        finally:
            imap.logout()

    def test_user_can_list_and_read_shared_trouble(self):
        imap = _login_as_test_user()
        try:
            # Use imaplib's quoted-empty default reference. Passing an empty
            # Python string explicitly is serialized as a missing IMAP arg.
            status, rows = imap.list()
            self.assertEqual(status, "OK")
            target = SHARED_MAILBOX.encode("utf-8")
            listed = any(
                row.rstrip().endswith(target)
                or row.rstrip().endswith(b'"' + target + b'"')
                for row in rows
                if row
            )
            self.assertTrue(
                listed,
                f"{SHARED_MAILBOX!r} was not listed; visible mailboxes: {rows!r}",
            )

            self.assertTrue(
                imap_lib.select_mailbox(imap, SHARED_MAILBOX, readonly=True)
            )

            status, data = imap.uid("SEARCH", None, "ALL")
            self.assertEqual(status, "OK")
            # The mailbox may legitimately be empty or contain messages.
            self.assertIsInstance(data, list)
        finally:
            imap.logout()

    def test_postoffice_client_connects_and_selects_shared_trouble_read_only(self):
        password = _test_password()
        args = SimpleNamespace(
            imaphost=IMAP_HOST,
            imapport=IMAP_PORT,
            imapuser=IMAP_USERNAME,
            imappassword=password,
            use_ssl=True,
            starttls=False,
            accept_self_signed=False,
            cafile=IMAP_CA_FILE,
            capath=None,
            debug=False,
        )
        imap = imap_lib.connect_cyrus(args)
        self.assertIsNotNone(imap)
        _enable_command_trace_after_login(imap)
        try:
            self.assertTrue(
                imap_lib.select_mailbox(imap, SHARED_MAILBOX, readonly=True)
            )
            self.assertIsInstance(imap_lib.get_all_uids(imap), set)
        finally:
            imap.logout()
