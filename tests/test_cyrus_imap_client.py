"""Protocol-level tests for Postoffice's Cyrus-compatible IMAP helpers."""

import imaplib
import ssl
from unittest.mock import MagicMock, patch

import pytest

from postoffice import imap_lib
from postoffice.services.postoffice_client import _claim_lock


def test_list_mailboxes_unquotes_names_and_ignores_noselect():
    conn = MagicMock()
    conn.list.return_value = (
        "OK",
        [
            b'(\\HasNoChildren) "/" "INBOX"',
            b'(\\HasNoChildren) "/" "shared/Support Team"',
            b'(\\Noselect \\HasChildren) "/" "shared"',
            b'(\\HasNoChildren) "/" "shared/quote\\"box"',
        ],
    )

    rows = imap_lib.list_mailboxes(conn)

    assert [row["name"] for row in rows] == [
        "INBOX",
        "shared/Support Team",
        'shared/quote"box',
    ]
    assert rows[0]["delimiter"] == "/"


def test_list_mailboxes_surfaces_protocol_errors():
    conn = MagicMock()
    conn.list.return_value = ("NO", [b"permission denied"])
    with pytest.raises(ConnectionError, match="LIST failed"):
        imap_lib.list_mailboxes(conn)


def test_uid_search_returns_uids_and_raises_on_failure():
    conn = MagicMock()
    conn.uid.return_value = ("OK", [b"7 8 11"])
    assert imap_lib.search_uids(conn) == {7, 8, 11}
    conn.uid.assert_called_once_with("SEARCH", "CHARSET", "US-ASCII", "ALL")

    conn.uid.return_value = ("NO", [b"failed"])
    with pytest.raises(ConnectionError, match="UID SEARCH failed"):
        imap_lib.search_uids(conn)


def test_header_fetch_uses_uid_and_body_peek_and_reads_literal():
    conn = MagicMock()
    raw_headers = (
        b"From: sender@example.test\r\n"
        b"Subject: =?utf-8?q?Caf=C3=A9?=\r\n"
        b"Message-ID: <one@example.test>\r\n"
        b"Date: Mon, 22 Dec 2025 11:30:00 +0000\r\n\r\n"
    )
    conn.uid.return_value = (
        "OK",
        [(b"1 (UID 1 BODY[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)] {120}", raw_headers), b")"],
    )

    headers = imap_lib.get_message_headers(conn, 1)

    assert headers["from_addr"] == "sender@example.test"
    assert headers["subject"] == "Café"
    assert headers["message_id"] == "<one@example.test>"
    args = conn.uid.call_args.args
    assert args[:2] == ("FETCH", "1")
    assert "BODY.PEEK[HEADER.FIELDS" in args[2]


def test_bounded_source_fetch_uses_body_peek_and_uid():
    conn = MagicMock()
    payload = b"From: sender@example.test\r\nSubject: hello\r\n\r\nbody"
    conn.uid.return_value = ("OK", [(b"1 (UID 1 BODY[]<0> {49}", payload), b")"])

    assert imap_lib.get_message_source(conn, 1, max_bytes=1024) == payload
    assert conn.uid.call_args.args == (
        "FETCH",
        "1",
        "(UID BODY.PEEK[]<0.1024>)",
    )


def test_verified_tls_is_default_and_custom_ca_is_supported():
    context = imap_lib._build_ssl_context({"host": "imap.example.test"}, False)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname

    with patch("postoffice.imap_lib.ssl.create_default_context") as create_context:
        create_context.return_value = context
        imap_lib._build_ssl_context(
            {"cafile": "/tmp/private-ca.pem", "capath": None}, False
        )
        create_context.assert_called_once_with(cafile="/tmp/private-ca.pem", capath=None)


def test_starttls_is_negotiated_before_login():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4REV1", b"STARTTLS")
    conn.starttls.return_value = ("OK", [b"TLS active"])

    with patch("postoffice.imap_lib.imaplib.IMAP4", return_value=conn) as plain:
        result = imap_lib.connect_cyrus(
            {
                "host": "imap.example.test",
                "port": 143,
                "username": "alice",
                "password": "secret",
                "use_ssl": False,
                "starttls": True,
            }
        )

    assert result is conn
    plain.assert_called_once_with("imap.example.test", 143, timeout=10)
    conn.starttls.assert_called_once()
    conn.login.assert_called_once_with("alice", "secret")
    call_names = [call[0] for call in conn.mock_calls]
    assert call_names.index("starttls") < call_names.index("login")


def test_plaintext_login_without_starttls_is_refused():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4REV1",)
    with patch("postoffice.imap_lib.imaplib.IMAP4", return_value=conn):
        result = imap_lib.connect_cyrus(
            {
                "host": "imap.example.test",
                "port": 143,
                "username": "alice",
                "password": "secret",
                "use_ssl": False,
                "starttls": True,
            }
        )
    assert result is None
    conn.login.assert_not_called()


def test_member_credentials_do_not_reuse_a_shared_login():
    args = MagicMock()
    args.imaphost = "imap.example.test"
    args.imapport = 993
    args.imapuser = "shared-service"
    args.imappassword = "shared-secret"

    with patch("postoffice.imap_lib._get_auth_password", return_value="alice-secret") as auth:
        credentials = imap_lib.get_imap_credentials(args, member_moniker="alice")

    assert credentials["username"] == "alice"
    assert credentials["password"] == "alice-secret"
    auth.assert_called_once_with(
        args,
        mailbox_id=None,
        member_moniker="alice",
        password_type="inbound",
        requester_moniker="alice",
    )


def test_annotate_state_read_uses_shared_values_and_uid():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4REV1", b"ANNOTATE-EXPERIMENT-1")
    conn.uid.return_value = (
        "OK",
        [
            b'1 (UID 1 ANNOTATION (/vendor/mcfeely/claimed-by (value.shared "alicehash") '
            b'/vendor/mcfeely/claimed-at (value.shared "20261222T123000Z")))'
        ],
    )

    state = imap_lib.get_claim_state(conn, 1)

    assert state.backend == "annotate"
    assert state.claimed_by == "alicehash"
    assert state.claimed_at == "20261222T123000Z"
    assert conn.uid.call_args.args[:2] == ("FETCH", "1")


def test_annotate_permission_denial_does_not_fall_back_to_flags():
    conn = MagicMock()
    conn.capabilities = (b"ANNOTATE-EXPERIMENT-1",)
    conn.uid.return_value = ("NO", [b"permission denied"])

    with pytest.raises(imap_lib.IMAPClaimError, match="annotation fetch denied"):
        imap_lib.get_claim_state(conn, 1)
    conn.uid.assert_called_once()


def test_flag_fallback_claim_and_owner_only_unclaim():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4REV1",)
    conn.uid.side_effect = [
        ("OK", [b"1 (UID 1 FLAGS ())"]),
        ("OK", [b""]),
        ("OK", [b"1 (UID 1 FLAGS (ClaimedBy_alicehash ClaimedAt_20261222T123000Z))"]),
        ("OK", [b"1 (UID 1 FLAGS (ClaimedBy_alicehash ClaimedAt_20261222T123000Z))"]),
    ]

    state = imap_lib.set_claim_state(conn, 1, "alicehash", "20261222T123000Z")
    assert state.backend == "flags"
    assert state.claimed_by == "alicehash"
    assert conn.uid.call_args_list[1].args[1:3] == ("1", "+FLAGS.SILENT")

    with pytest.raises(imap_lib.IMAPClaimError, match="another member"):
        imap_lib.clear_claim_state(conn, 1, "bobhash")


def test_existing_annotation_claim_rejects_another_owner():
    conn = MagicMock()
    conn.capabilities = (b"ANNOTATE-EXPERIMENT-1",)
    conn.uid.return_value = (
        "OK",
        [b'1 (UID 1 ANNOTATION (/vendor/mcfeely/claimed-by (value.shared "alice") '
         b'/vendor/mcfeely/claimed-at (value.shared "20261222T123000Z")))'],
    )
    with pytest.raises(imap_lib.IMAPClaimError, match="already claimed"):
        imap_lib.set_claim_state(conn, 1, "bob")
    conn.uid.assert_called_once()


def test_postoffice_claim_lock_is_released_after_success():
    conn = MagicMock()
    cursor = MagicMock()
    cursor.fetchone.side_effect = [(True,), (True,)]
    conn.cursor.return_value = cursor

    with _claim_lock(conn, "shared/support", 17, 91):
        pass

    assert cursor.execute.call_count == 2
    acquire_query, acquire_params = cursor.execute.call_args_list[0].args
    release_query, release_params = cursor.execute.call_args_list[1].args
    assert "pg_try_advisory_lock" in acquire_query
    assert "pg_advisory_unlock" in release_query
    assert acquire_params == release_params == (
        "postoffice-claim:shared/support:91:17",
    )
    cursor.close.assert_called_once()


def test_postoffice_claim_lock_refuses_when_another_claim_holds_it():
    conn = MagicMock()
    cursor = MagicMock()
    cursor.fetchone.return_value = (False,)
    conn.cursor.return_value = cursor

    with pytest.raises(imap_lib.IMAPClaimError, match="Another Postoffice claim"):
        with _claim_lock(conn, "shared/support", 17, 91):
            pytest.fail("lock refusal must not enter the critical section")

    cursor.execute.assert_called_once()
    cursor.close.assert_called_once()
