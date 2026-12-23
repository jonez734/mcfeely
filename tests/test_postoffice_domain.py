"""Postoffice's bbsengine6.seam domain contract."""

from contextlib import nullcontext
import unittest
from email.message import EmailMessage
from email.policy import default
from email.generator import BytesGenerator
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from bbsengine6.seam.codes import ErrorCode
from bbsengine6.seam.results import ActionResult, refusal, success

from postoffice.domain import PostofficeDomain
from postoffice.requests import (
    ClaimMessageRequest,
    DeleteMessageRequest,
    ListMailboxesRequest,
    ListMessagesRequest,
    ReplyMessageRequest,
    ReadMessageRequest,
    UnclaimMessageRequest,
)


def _raw_message() -> bytes:
    message = EmailMessage(policy=default)
    message["From"] = "alice@example.test"
    message["Subject"] = "A safe subject"
    message["Date"] = "Mon, 22 Dec 2025 11:30:00 +0000"
    message.set_content("Hello from Cyrus")
    output = BytesIO()
    BytesGenerator(output, policy=default).flatten(message)
    return output.getvalue()


def _domain(conn=None, db=None):
    args = SimpleNamespace(imaphost="imap.example.test")
    connection = conn or MagicMock()
    database_connection = db or MagicMock()
    domain = PostofficeDomain(
        args,
        connect_member=lambda _args, moniker: connection,
        db_connect=lambda _args: nullcontext(database_connection),
    )
    return domain, connection, database_connection


def test_list_mailboxes_returns_action_result_and_events():
    domain, conn, _db = _domain()
    subscription = domain.subscribe()
    with patch(
        "postoffice.domain.imap_lib.list_mailboxes",
        return_value=[{"name": "INBOX", "flags": (), "delimiter": "/"}],
    ):
        result = domain.request(ListMailboxesRequest(moniker="alice"))

    assert isinstance(result, ActionResult)
    assert result.ok
    assert result.data["mailboxes"][0]["name"] == "INBOX"
    assert conn.logout.called
    events = domain.read(subscription)
    assert events[0].kind == "ok"
    assert events[0].payload["code"] == ErrorCode.OK.value


def test_list_messages_uses_readonly_select_and_uid_results():
    domain, conn, _db = _domain()
    conn.select.return_value = ("OK", [b"1"])
    with patch("postoffice.domain.imap_lib.get_uidvalidity", return_value=987), \
         patch("postoffice.domain.imap_lib.search_uids", return_value={1}), \
         patch("postoffice.domain.imap_lib.get_message_headers", return_value={
             "message_id": "<one@example.test>",
             "from_addr": "alice@example.test",
             "subject": "Hello",
             "date": "Mon, 22 Dec 2025 11:30:00 +0000",
         }), \
         patch("postoffice.domain.imap_lib.get_claim_state", return_value=SimpleNamespace(
             is_claimed=False, claimed_by=None, claimed_at=None
         )):
        result = domain.request(
            ListMessagesRequest(
                moniker="alice", mailbox_name="shared/support", limit=10
            )
        )

    assert result.ok
    assert result.data["uidvalidity"] == 987
    assert result.data["messages"][0]["uid"] == 1
    conn.select.assert_called_once_with('"shared/support"', readonly=True)


def test_read_message_returns_bounded_plain_text_data():
    domain, conn, _db = _domain()
    conn.select.return_value = ("OK", [b"1"])
    with patch("postoffice.domain.imap_lib.get_message_headers", return_value={
        "from_addr": "alice@example.test",
        "subject": "A safe subject",
        "date": "Mon, 22 Dec 2025 11:30:00 +0000",
    }), patch(
        "postoffice.domain.imap_lib.get_message_source", return_value=_raw_message()
    ):
        result = domain.request(
            ReadMessageRequest(
                moniker="alice", mailbox_name="shared/support", uid=8
            )
        )

    assert result.ok
    assert result.data["body"].strip() == "Hello from Cyrus"
    assert result.data["from"] == "alice@example.test"
    assert conn.select.call_args.kwargs["readonly"] is True


def test_delete_message_uses_uid_scoped_helper():
    domain, conn, _db = _domain()
    with patch("postoffice.domain.imap_lib.select_mailbox", return_value=True) as select, patch(
        "postoffice.domain.imap_lib.delete_message_by_uid", return_value=(True, True)
    ) as delete:
        result = domain.request(
            DeleteMessageRequest(moniker="alice", mailbox_name="INBOX", uid=23)
        )

    assert result.ok
    assert result.data == {
        "mailbox": "INBOX",
        "uid": 23,
        "deleted": True,
        "expunged": True,
    }
    select.assert_called_once_with(conn, "INBOX", readonly=False)
    delete.assert_called_once_with(conn, 23)


def test_reply_uses_member_email_and_injected_smtp_sender():
    domain, conn, db = _domain()
    db.cursor.return_value.__enter__.return_value.fetchone.return_value = (
        "alice@example.test",
    )
    headers = {
        "from_addr": "sender@example.test",
        "reply_to": "reply@example.test",
        "subject": "Fixture",
        "message_id": "<fixture@example.test>",
        "references": "",
    }
    receipt = {"to": "reply@example.test", "subject": "Re: Fixture"}
    with patch("postoffice.domain.imap_lib.select_mailbox", return_value=True), patch(
        "postoffice.domain.imap_lib.get_message_headers", return_value=headers
    ), patch("postoffice.domain.smtp_client.smtp_settings_from_args") as settings, patch(
        "postoffice.domain.smtp_client.send_reply", return_value=receipt
    ) as send_reply:
        settings.return_value.from_address = None
        result = domain.request(
            ReplyMessageRequest(
                moniker="alice",
                mailbox_name="INBOX",
                uid=23,
                body="A test reply",
            )
        )

    assert result.ok
    assert result.data["reply"] == receipt
    send_reply.assert_called_once_with(
        domain.args,
        moniker="alice",
        sender_address="alice@example.test",
        headers=headers,
        body="A test reply",
    )
    assert conn.logout.called


def test_login_is_a_typed_seam_request():
    from bbsengine6.seam.requests import LoginRequest

    domain, _conn, _db = _domain()
    with patch("bbsengine6.member.lib.checkpassword", return_value=True) as check:
        result = domain.request(LoginRequest(moniker="alice", password="secret"))
    assert result.ok
    assert result.data["moniker"] == "alice"
    check.assert_called_once_with(domain.args, "secret", membermoniker="alice")


def test_claim_routes_through_service_and_emits_claim_event():
    domain, conn, db = _domain()
    subscription = domain.subscribe()
    conn.select.return_value = ("OK", [b"1"])
    claim_state = SimpleNamespace(
        is_claimed=True, claimed_by="alicehash", claimed_at="20261222T123000Z"
    )
    with patch("postoffice.domain.imap_lib.get_uidvalidity", return_value=99), \
         patch("postoffice.domain.imap_lib.get_claim_state", return_value=claim_state), \
         patch("postoffice.domain.postoffice_client.claim_message", return_value=True) as claim:
        result = domain.request(
            ClaimMessageRequest(
                moniker="alice", mailbox_name="shared/support", uid=8
            )
        )

    assert result.ok
    assert result.data["claim"]["claimed"] is True
    claim.assert_called_once_with(
        domain.args,
        "shared/support",
        8,
        "alice",
        imap_conn=conn,
        conn=db,
    )
    events = domain.read(subscription)
    assert [event.kind for event in events] == ["claim_changed", "ok"]


def test_unclaim_request_is_a_distinct_typed_operation():
    domain, conn, db = _domain()
    conn.select.return_value = ("OK", [b"1"])
    state = SimpleNamespace(is_claimed=False, claimed_by=None, claimed_at=None)
    with patch("postoffice.domain.imap_lib.get_uidvalidity", return_value=99), \
         patch("postoffice.domain.imap_lib.get_claim_state", return_value=state), \
         patch("postoffice.domain.postoffice_client.unclaim_message", return_value=True) as unclaim:
        result = domain.request(
            UnclaimMessageRequest(
                moniker="alice", mailbox_name="shared/support", uid=8
            )
        )
    assert result.ok
    unclaim.assert_called_once_with(
        domain.args,
        "shared/support",
        8,
        "alice",
        imap_conn=conn,
        conn=db,
    )


def test_missing_member_refuses_without_connecting():
    domain, conn, _db = _domain()
    result = domain.request(ListMailboxesRequest(moniker=""))
    assert not result.ok
    assert result.code == ErrorCode.NOT_AUTHENTICATED.value
    conn.logout.assert_not_called()


class TestAuthServiceSeam(unittest.IsolatedAsyncioTestCase):
    async def test_websocket_login_delegates_to_typed_seam_request(self):
        from bbsengine6.seam.requests import LoginRequest
        from postoffice.api.handler import AuthService, SessionManager

        args = SimpleNamespace(databasename="zoid6test")
        sessions = SessionManager()
        domain = MagicMock()
        domain.request.return_value = success({"moniker": "alice"}, message="Logged in")
        service = AuthService(args, sessions, domain=domain)
        websocket = MagicMock()

        with patch("builtins.id", return_value=17), \
             patch("postoffice.api.handler.member.issysop", return_value=False), \
             patch("bbsengine6.bank.BankService") as bank_service, \
             patch("postoffice.api.handler.deliver_pending_on_connect", return_value=[]), \
             patch("postoffice.api.handler.get_unread_count", return_value=0):
            bank_service.return_value.get_balance.return_value = 23
            response = await service._handle_auth(
                websocket, {"moniker": "alice", "password": "secret"}
            )

        request = domain.request.call_args.args[0]
        self.assertIsInstance(request, LoginRequest)
        self.assertEqual(request.moniker, "alice")
        self.assertEqual(request.password, "secret")
        self.assertTrue(response["success"])
        self.assertEqual(response["moniker"], "alice")
        self.assertEqual(response["balance"], 23)
        self.assertEqual(sessions.get_moniker(17), "alice")

    async def test_failed_seam_login_is_not_authenticated(self):
        from postoffice.api.handler import AuthService, SessionManager

        args = SimpleNamespace(databasename="zoid6test")
        sessions = SessionManager()
        domain = MagicMock()
        domain.request.return_value = refusal(
            ErrorCode.INVALID_CREDENTIALS.value, "Invalid member name or password"
        )
        service = AuthService(args, sessions, domain=domain)

        response = await service._handle_auth(
            MagicMock(), {"moniker": "alice", "password": "wrong"}
        )

        self.assertFalse(response["success"])
        self.assertEqual(response["code"], ErrorCode.INVALID_CREDENTIALS.value)
        self.assertIsNone(sessions.get_moniker(1))
