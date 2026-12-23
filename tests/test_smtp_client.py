"""SMTP reply formatting and transport tests; these never contact a server."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from postoffice.smtp_client import (
    SMTPConfigurationError,
    build_reply_message,
    send_reply,
)


def _headers():
    return {
        "from_addr": "Original Sender <sender@example.test>",
        "reply_to": "Replies <reply@example.test>",
        "subject": "Fixture subject",
        "message_id": "<fixture-001@example.test>",
        "references": "<older@example.test>",
    }


def test_build_reply_uses_reply_to_and_threading_headers():
    message, recipient = build_reply_message(
        headers=_headers(),
        sender_address="Alice <alice@example.test>",
        body="Hello back\nThanks.",
        message_id="<reply-001@postoffice.invalid>",
    )

    assert recipient == "reply@example.test"
    assert message["From"] == "Alice <alice@example.test>"
    assert message["To"] == "reply@example.test"
    assert message["Subject"] == "Re: Fixture subject"
    assert message["In-Reply-To"] == "<fixture-001@example.test>"
    assert message["References"] == "<older@example.test> <fixture-001@example.test>"
    assert message.get_content().strip() == "Hello back\nThanks."


def test_build_reply_falls_back_to_from_and_avoids_duplicate_re_prefix():
    headers = _headers()
    headers["reply_to"] = ""
    headers["subject"] = "Re: Existing subject"

    message, recipient = build_reply_message(
        headers=headers,
        sender_address="alice@example.test",
        body="A reply",
    )

    assert recipient == "sender@example.test"
    assert message["Subject"] == "Re: Existing subject"


@pytest.mark.parametrize("body", ["", "   "])
def test_build_reply_rejects_empty_body(body):
    with pytest.raises(ValueError, match="body"):
        build_reply_message(
            headers=_headers(), sender_address="alice@example.test", body=body
        )


def test_build_reply_rejects_message_without_a_reply_recipient():
    headers = {"from_addr": "undisclosed recipients:;", "reply_to": ""}
    with pytest.raises(ValueError, match="recipient"):
        build_reply_message(
            headers=headers, sender_address="alice@example.test", body="Reply"
        )


def test_send_reply_uses_starttls_and_sends_one_recipient():
    args = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username=None,
        smtp_use_ssl=False,
        smtp_starttls=True,
        smtp_cafile=None,
        smtp_capath=None,
        smtp_from_address=None,
    )
    server = MagicMock()
    server.__enter__.return_value = server
    server.has_extn.return_value = True
    server.send_message.return_value = {}

    with patch("postoffice.smtp_client.smtplib.SMTP", return_value=server) as smtp:
        receipt = send_reply(
            args,
            moniker="alice",
            sender_address="alice@example.test",
            headers=_headers(),
            body="Reply text",
        )

    smtp.assert_called_once_with("smtp.example.test", 587, timeout=15)
    server.starttls.assert_called_once()
    server.send_message.assert_called_once()
    assert server.send_message.call_args.kwargs["to_addrs"] == ["reply@example.test"]
    assert receipt["to"] == "reply@example.test"


def test_send_reply_loads_member_outbound_secret_for_smtp_auth():
    args = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username="alice@example.test",
        smtp_use_ssl=False,
        smtp_starttls=True,
    )
    server = MagicMock()
    server.__enter__.return_value = server
    server.has_extn.return_value = True
    server.send_message.return_value = {}
    with patch(
        "postoffice.smtp_client.member_password.get_personal_password",
        return_value="test-only-outbound-secret",
    ) as password_lookup, patch(
        "postoffice.smtp_client.smtplib.SMTP", return_value=server
    ):
        send_reply(
            args,
            moniker="alice",
            sender_address="alice@example.test",
            headers=_headers(),
            body="Reply text",
        )

    password_lookup.assert_called_once_with(
        args, "alice", "outbound", requester_moniker="alice"
    )
    server.login.assert_called_once_with(
        "alice@example.test", "test-only-outbound-secret"
    )


def test_send_reply_refuses_remote_plaintext_and_missing_host():
    remote = SimpleNamespace(
        smtp_host="smtp.example.test",
        smtp_port=25,
        smtp_username=None,
        smtp_use_ssl=False,
        smtp_starttls=False,
    )
    with pytest.raises(SMTPConfigurationError, match="non-TLS"):
        send_reply(
            remote,
            moniker="alice",
            sender_address="alice@example.test",
            headers=_headers(),
            body="Reply text",
        )

    missing = SimpleNamespace()
    with pytest.raises(SMTPConfigurationError, match="SMTP is not configured"):
        send_reply(
            missing,
            moniker="alice",
            sender_address="alice@example.test",
            headers=_headers(),
            body="Reply text",
        )
