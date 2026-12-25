# test_message_interface.py
# Tests for MessageInterface (non-admin user TUI flow)

import unittest
from unittest.mock import MagicMock, patch
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from postoffice.tui.message_interface import MessageInterface
from bbsengine6.menu_next import Choice


class TestMessageInterfaceNonAdmin(unittest.TestCase):
    """Tests ensuring non-admin users can use postoffice TUI."""

    def setUp(self):
        self.mock_args = MagicMock()
        self.mock_args.loginid = "testuser"
        self.mock_args.issuperuser = False
        self.mock_args.imaphost = "mail.example.com"
        self.mock_args.imapport = 993
        self.mock_args.imapuser = "testuser"
        self.mock_args.imappassword = None
        self.mock_args.debug = False

    def test_current_user_extracted_from_args(self):
        """Test current_user is set from args.loginid."""
        iface = MessageInterface(self.mock_args)

        self.assertEqual(iface.current_user, "testuser")

    def test_non_admin_flag_from_args(self):
        """Test is_sysop is False for non-admin user."""
        iface = MessageInterface(self.mock_args)

        self.assertFalse(iface.is_sysop)

    def test_sysop_flag_true_when_issuperuser(self):
        """Test is_sysop is True when args.issuperuser is True."""
        self.mock_args.issuperuser = True
        iface = MessageInterface(self.mock_args)

        self.assertTrue(iface.is_sysop)

    def test_list_flow_uses_typed_seam_requests(self):
        from bbsengine6.seam.results import success
        from postoffice.requests import ListMailboxesRequest, ListMessagesRequest

        domain = MagicMock()
        domain.subscribe.return_value = 5
        domain.read.return_value = []
        domain.request.side_effect = [
            success({"mailboxes": [{"name": "INBOX"}]}),
            success({"mailbox": "INBOX", "uidvalidity": 7, "messages": []}),
        ]
        iface = MessageInterface(self.mock_args, domain=domain)
        with patch.object(iface, "_show_message_list"):
            iface._list_messages()
        requests = [call.args[0] for call in domain.request.call_args_list]
        self.assertIsInstance(requests[0], ListMailboxesRequest)
        self.assertEqual(requests[0].moniker, "testuser")
        self.assertIsInstance(requests[1], ListMessagesRequest)
        self.assertEqual(requests[1].mailbox_name, "INBOX")
        self.assertEqual(iface.uidvalidity, 7)

    def test_claim_action_uses_typed_seam_request(self):
        from bbsengine6.seam.results import success
        from postoffice.requests import ClaimMessageRequest

        domain = MagicMock()
        domain.subscribe.return_value = 5
        domain.read.return_value = []
        domain.request.return_value = success(
            {"claim": {"claimed": True, "claimed_by": "hash", "claimed_at": "20261222T123000Z"}},
            message="Message claimed",
        )
        iface = MessageInterface(self.mock_args, domain=domain)
        iface.current_mailbox = "shared/support"
        iface._claim_message({"uid": 17, "claimed": False})
        request = domain.request.call_args.args[0]
        self.assertIsInstance(request, ClaimMessageRequest)
        self.assertEqual(request.mailbox_name, "shared/support")
        self.assertEqual(request.uid, 17)

    def test_command_menu_uses_key_mode(self):
        iface = MessageInterface(self.mock_args)
        with patch("postoffice.tui.message_interface.read_key_menu", return_value=Choice("x")) as read_menu, \
             patch("postoffice.tui.message_interface.echo"):
            self.assertEqual(iface.run(), 0)
        options = read_menu.call_args.args[2]
        self.assertEqual([option.letter for option in options], ["l", "x"])
        self.assertEqual(options[-1].aliases, ("q",))

    def test_email_selection_uses_menu_next_listbox_mode(self):
        iface = MessageInterface(self.mock_args)
        with patch(
            "postoffice.tui.menu.read_menu",
            return_value=Choice("a", result=("item", 123)),
        ) as read_menu:
            selected = iface._read_listbox_page(
                "Messages", "Message: ", [("123 sender subject", 123)]
            )
        self.assertEqual(selected, 123)
        self.assertEqual(read_menu.call_args.kwargs["mode"], "listbox")

    def test_message_actions_use_key_menu_with_explicit_back(self):
        iface = MessageInterface(self.mock_args)
        with patch(
            "postoffice.tui.message_interface.read_key_menu", return_value=Choice("b")
        ) as read_menu, patch("postoffice.tui.message_interface.echo"):
            iface._message_actions({"uid": 1, "claimed": False})

        option_keys = [option.letter for option in read_menu.call_args.args[2]]
        self.assertEqual(option_keys, ["r", "d", "c", "b"])

    def test_reply_action_uses_typed_reply_request(self):
        from bbsengine6.seam.results import success
        from postoffice.requests import ReplyMessageRequest

        domain = MagicMock()
        domain.subscribe.return_value = 5
        domain.read.return_value = []
        domain.request.return_value = success(
            {"reply": {"to": "sender@example.test"}}, message="Reply sent"
        )
        iface = MessageInterface(self.mock_args, domain=domain)
        iface.current_mailbox = "INBOX"
        with patch.object(iface, "_compose_reply", return_value="Hello back"):
            iface._reply_message({"uid": 27})

        request = domain.request.call_args.args[0]
        self.assertIsInstance(request, ReplyMessageRequest)
        self.assertEqual(request.mailbox_name, "INBOX")
        self.assertEqual(request.uid, 27)
        self.assertEqual(request.body, "Hello back")

    def test_delete_action_confirms_and_removes_uid_from_current_list(self):
        from bbsengine6.seam.results import success
        from postoffice.requests import DeleteMessageRequest

        domain = MagicMock()
        domain.subscribe.return_value = 5
        domain.read.return_value = []
        domain.request.return_value = success(
            {"deleted": True, "expunged": True}, message="Message deleted"
        )
        iface = MessageInterface(self.mock_args, domain=domain)
        iface.current_mailbox = "INBOX"
        iface.messages = [{"uid": 27}, {"uid": 28}]
        with patch("postoffice.tui.message_interface.inputboolean", return_value=True):
            iface._delete_message({"uid": 27})

        request = domain.request.call_args.args[0]
        self.assertIsInstance(request, DeleteMessageRequest)
        self.assertEqual(request.mailbox_name, "INBOX")
        self.assertEqual(request.uid, 27)
        self.assertEqual([message["uid"] for message in iface.messages], [28])

    def test_no_current_user_returns_error(self):
        """Test run() returns 1 when current_user cannot be determined."""
        mock_args = MagicMock(spec=[])
        mock_args.loginid = None

        iface = MessageInterface(mock_args)

        with patch("postoffice.tui.message_interface.echo"):
            result = iface.run()

            self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
