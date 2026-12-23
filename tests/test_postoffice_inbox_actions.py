"""Safe unit coverage for Postoffice delete and reply operations."""

from contextlib import nullcontext
from email.message import EmailMessage
from email.policy import SMTP
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from postoffice import imap_lib
from postoffice.domain import PostofficeDomain
from postoffice.requests import DeleteMessageRequest, ReplyMessageRequest
from postoffice.smtp_client import (
    SMTPConfigurationError,
    build_reply_message,
    send_reply,
)


def _domain(conn=None, db=None):
    args = SimpleNamespace()
    connection = conn or MagicMock()
    database_connection = db or MagicMock()
    domain = PostofficeDomain(
        args,
        connect_member=lambda _args, _moniker: connection,
        db_connect=lambda _args: nullcontext(database_connection),
    )
    return domain, connection, database_connection


def _reply_headers():
    return {
        "from_addr": "Original Sender <sender@example.test>",
        "reply_to": "Replies <reply@example.test>",
        "to": "jam@example.test",
        "subject": "Fixture subject",
        "message_id": "<fixture-001@example.test>",
        "references": "<older@example.test>",
        "date": "Wed, 23 Dec 2026 12:00:00 +0000",
    }


def test_delete_message_uses_uid_store_and_uid_expunge_only():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4rev1", b"UIDPLUS")
    conn.uid.side_effect = [
        ("OK", [b"17 (UID 17 FLAGS (\\Seen))"]),
        ("OK", [b"STORE completed"]),
        ("OK", [b"EXPUNGE completed"]),
    ]

    marked, expunged = imap_lib.delete_message_by_uid(conn, 17)

    assert (marked, expunged) == (True, True)
    assert conn.uid.call_args_list[1].args == (
        "STORE",
        "17",
        "+FLAGS.SILENT",
        r"(\Deleted)",
    )
    assert conn.uid.call_args_list[2].args == ("EXPUNGE", "17")
    conn.expunge.assert_not_called()


def test_delete_message_without_uidplus_marks_but_does_not_expunge():
    conn = MagicMock()
    conn.capabilities = (b"IMAP4rev1",)
    conn.uid.side_effect = [
        ("OK", [b"17 (UID 17 FLAGS ())"]),
        ("OK", [b"STORE completed"]),
    ]

    marked, expunged = imap_lib.delete_message_by_uid(conn, 17)

    assert (marked, expunged) == (True, False)
    assert conn.uid.call_count == 2
    conn.expunge.assert_not_called()


def test_delete_message_rejects_invalid_uids_without_imap_calls():
    conn = MagicMock()
    for uid in (0, -1, True):
        with pytest.raises(ValueError):
            imap_lib.delete_message_by_uid(conn, uid)
    conn.uid.assert_not_called()


def test_domain_delete_routes_to_writable_uid_scoped_operation():
    domain, conn, _db = _domain()
    with patch("postoffice.domain.imap_lib.select_mailbox", return_value=True) as select, patch(
        "postoffice.domain.imap_lib.delete_message_by_uid", return_value=(True, True)
    ) as delete:
        result = domain.request(
            DeleteMessageRequest(moniker="jam", mailbox_name="INBOX", uid=17)
        )

    assert result.ok
    assert result.data["deleted"] is True
    assert result.data["expunged"] is True
    select.assert_called_once_with(conn, "INBOX", readonly=False)
    delete.assert_called_once_with(conn, 17)


def test_domain_delete_reports_marked_when_server_lacks_uidplus():
    domain, conn, _db = _domain()
    with patch("postoffice.domain.imap_lib.select_mailbox", return_value=True) as select, patch(
        "postoffice.domain.imap_lib.delete_message_by_uid", return_value=(True, False)
    ) as delete:
        result = domain.request(
            DeleteMessageRequest(moniker="jam", mailbox_name="INBOX", uid=18)
        )

    assert result.ok
    assert result.data["deleted"] is True
    assert result.data["expunged"] is False
    assert "marked deleted" in result.message
    select.assert_called_once_with(conn, "INBOX", readonly=False)
    delete.assert_called_once_with(conn, 18)


def test_reply_message_builds_threaded_reply_to_reply_to_header():
    message, recipient = build_reply_message(
        headers=_reply_headers(),
        sender_address="Jam Example <jam@example.test>",
        body="Hello back\nThanks.",
        message_id="<reply-001@postoffice.invalid>",
    )

    assert recipient == "reply@example.test"
    assert message["From"] == "Jam Example <jam@example.test>"
    assert message["To"] == "reply@example.test"
    assert message["Subject"] == "Re: Fixture subject"
    assert message["In-Reply-To"] == "<fixture-001@example.test>"
    assert message["References"] == "<older@example.test> <fixture-001@example.test>"
    assert message.get_content().strip() == "Hello back\nThanks."


def test_reply_uses_from_when_no_reply_to_and_does_not_double_prefix_subject():
    headers = _reply_headers()
    headers["reply_to"] = ""
    headers["subject"] = "Re: already a reply"
    message, recipient = build_reply_message(
        headers=headers, sender_address="jam@example.test", body="Reply"
    )

    assert recipient == "sender@example.test"
    assert message["Subject"] == "Re: already a reply"


def test_reply_builder_rejects_empty_body_or_missing_recipient():
    with pytest.raises(ValueError, match="body"):
        build_reply_message(headers=_reply_headers(), sender_address="jam@example.test", body=" ")
    headers = _reply_headers()
    headers["reply_to"] = ""
    headers["from_addr"] = "undisclosed recipients:;"
    with pytest.raises(ValueError, match="recipient"):
        build_reply_message(headers=headers, sender_address="jam@example.test", body="Reply")


def test_send_reply_uses_verified_starttls_and_no_auth_by_default():
    args = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username=None,
        smtp_use_ssl=False,
        smtp_starttls=True,
        smtp_from_address=None,
        smtp_cafile=None,
        smtp_capath=None,
    )
    server = MagicMock()
    server.__enter__.return_value = server
    server.has_extn.return_value = True
    server.send_message.return_value = {}

    with patch("postoffice.smtp_client.smtplib.SMTP", return_value=server) as smtp:
        receipt = send_reply(
            args,
            moniker="jam",
            sender_address="jam@example.test",
            headers=_reply_headers(),
            body="Hello",
        )

    assert receipt["to"] == "reply@example.test"
    smtp.assert_called_once_with("smtp.example.test", 587, timeout=15)
    server.starttls.assert_called_once()
    server.login.assert_not_called()
    server.send_message.assert_called_once()


def test_send_reply_requires_tls_for_remote_smtp():
    args = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=25,
        smtp_username=None,
        smtp_use_ssl=False,
        smtp_starttls=False,
    )
    with pytest.raises(SMTPConfigurationError, match="non-TLS SMTP"):
        send_reply(
            args,
            moniker="jam",
            sender_address="jam@example.test",
            headers=_reply_headers(),
            body="Hello",
        )


def test_send_reply_uses_outbound_secret_for_configured_smtp_auth():
    args = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username="jam@example.test",
        smtp_use_ssl=False,
        smtp_starttls=True,
    )
    server = MagicMock()
    server.__enter__.return_value = server
    server.has_extn.return_value = True
    server.send_message.return_value = {}
    with patch(
        "postoffice.smtp_client.member_password.get_personal_password",
        return_value="test-outbound-secret",
    ) as password_lookup, patch(
        "postoffice.smtp_client.smtplib.SMTP", return_value=server
    ):
        send_reply(
            args,
            moniker="jam",
            sender_address="jam@example.test",
            headers=_reply_headers(),
            body="Hello",
        )

    password_lookup.assert_called_once_with(
        args, "jam", "outbound", requester_moniker="jam"
    )
    server.login.assert_called_once_with("jam@example.test", "test-outbound-secret")


def test_domain_reply_fetches_headers_and_uses_member_email_and_smtp():
    domain, conn, db = _domain()
    cursor = db.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = ("jam@example.test",)
    with patch("postoffice.domain.imap_lib.select_mailbox", return_value=True), patch(
        "postoffice.domain.imap_lib.get_message_headers", return_value=_reply_headers()
    ), patch(
        "postoffice.domain.smtp_client.send_reply",
        return_value={"to": "reply@example.test", "subject": "Re: Fixture subject"},
    ) as send_reply:
        result = domain.request(
            ReplyMessageRequest(
                moniker="jam", mailbox_name="INBOX", uid=17, body="Hello back"
            )
        )

    assert result.ok
    assert result.data["reply"]["to"] == "reply@example.test"
    send_reply.assert_called_once_with(
        domain.args,
        moniker="jam",
        sender_address="jam@example.test",
        headers=_reply_headers(),
        body="Hello back",
    )
    conn.logout.assert_called_once()
