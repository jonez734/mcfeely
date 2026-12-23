#!/usr/bin/env python3
# mistermcfeely/tests/test_postoffice_message.py
# Tests for notification content / formatting.
# (Now uses postoffice.services.message from mistermcfeely)

import pytest
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, "/home/opencode/data/work/mistermcfeely/src")


def _envelope(from_, subject, body):
    """Build a real RFC822 envelope for testing."""
    from email.parser import BytesParser
    from email.policy import default
    parser = BytesParser(policy=default)
    raw = (
        f"From: {from_}\r\n"
        f"Subject: {subject}\r\n"
        "\r\n"
        f"{body}"
    ).encode()
    return parser.parsebytes(raw).as_bytes()


@pytest.mark.integration
class TestBuildEmailPayload(unittest.TestCase):
    """Test notification payload formatting (build_email_payload)."""

    def test_notification_includes_sender(self):
        """Notification includes sender address and display name."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("John Doe <john@example.com>", "Hi", "body"))
        self.assertIn("john@example.com", payload)
        self.assertIn("John Doe", payload)

    def test_notification_includes_subject(self):
        """Notification includes subject."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("sender@example.com", "Important Message", "body"))
        self.assertIn("Important Message", payload)

    def test_notification_includes_body_preview(self):
        """Notification includes body preview."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("a@b.c", "Test", "This is the preview text."))
        self.assertIn("This is the preview text.", payload)

    def test_notification_sender_moniker(self):
        """notify_new_messages uses postoffice as sender_moniker."""
        from postoffice.services.message import notify_new_messages
        with patch("postoffice.services.message.message_send", return_value=42) as mock_send:
            notify_new_messages([_envelope("a@b.c", "Test", "Body.")], recipients=["alice"])
        call_kwargs = mock_send.call_args.kwargs
        self.assertEqual(call_kwargs["sender_moniker"], "postoffice")

    def test_notification_requires_explicit_recipients(self):
        """Missing recipients never imply a privileged broadcast."""
        from postoffice.services.message import notify_new_messages
        with patch("postoffice.services.message.message_send") as mock_send:
            sent = notify_new_messages([_envelope("a@b.c", "Test", "Body.")])
        mock_send.assert_not_called()
        self.assertEqual(sent, 0)

    def test_notification_recipient_override(self):
        """notify_new_messages honors caller-supplied recipients list."""
        from postoffice.services.message import notify_new_messages
        with patch("postoffice.services.message.message_send", return_value=42) as mock_send:
            notify_new_messages(
                [_envelope("a@b.c", "Test", "Body.")],
                recipients=["alice", "@support"],
            )
        call_kwargs = mock_send.call_args.kwargs
        self.assertEqual(call_kwargs["recipients"], ["alice", "@support"])

    def test_notification_empty_recipients_sends_nothing(self):
        """An empty recipients list sends no notifications."""
        from postoffice.services.message import notify_new_messages
        with patch("postoffice.services.message.message_send") as mock_send:
            sent = notify_new_messages(
                [_envelope("a@b.c", "Test", "Body.")],
                recipients=[],
            )
        mock_send.assert_not_called()
        self.assertEqual(sent, 0)

    def test_notification_message_type(self):
        """Notification uses postoffice.email message type."""
        from postoffice.services.message import notify_new_messages
        with patch("postoffice.services.message.message_send", return_value=42) as mock_send:
            notify_new_messages([_envelope("a@b.c", "Test", "Body.")], recipients=["alice"])
        call_kwargs = mock_send.call_args.kwargs
        self.assertEqual(call_kwargs["notification_type"], "postoffice.email")

    def test_notification_format(self):
        """Notification format includes From / To / Subject / body lines."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(
            _envelope("test@sender.com", "Newsletter", "This is the email content."),
            to="shared/support@example.com",
        )
        self.assertTrue(payload.startswith("{var:labelcolor}From:"))
        self.assertIn("{var:labelcolor}To: ", payload)
        self.assertIn("{var:labelcolor}Subject: ", payload)
        self.assertIn("test@sender.com", payload)
        self.assertIn("Newsletter", payload)
        self.assertIn("shared/support@example.com", payload)
        self.assertIn("This is the email content.", payload)

    def test_notification_color_tokens_present(self):
        """Color tokens {var:labelcolor}, {var:valuecolor},
        {var:recipientcolor} all appear in the rendered payload so the
        recipient's terminal can resolve them.
        """
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(
            _envelope("a@b.c", "Subj", "Body."),
            to="shared/example",
        )
        self.assertIn("{var:labelcolor}", payload)
        self.assertIn("{var:valuecolor}", payload)
        self.assertIn("{var:recipientcolor}", payload)

    def test_notification_to_label_renders_when_missing(self):
        """An absent ``to`` value still renders the To: label with a
        blank value (not omitted, not crashing).
        """
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("a@b.c", "Subj", "Body."))
        self.assertIn("{var:labelcolor}To: ", payload)
        # The line should be "To: " followed by the valuecolor, with
        # no inserted junk between them.
        self.assertIn("{var:labelcolor}To: {var:valuecolor}", payload)

    def test_email_markup_and_terminal_controls_are_neutralized(self):
        from postoffice.services.message import build_email_payload

        payload = build_email_payload(
            _envelope("sender@example.test", "{red}subject", "{var:secret}\x1b[2Jtext"),
            to="shared/{cls}",
        )
        self.assertNotIn("\x1b", payload)
        self.assertIn("{{red}}subject", payload)
        self.assertIn("{{var:secret}}", payload)
        self.assertIn("shared/{{cls}}", payload)


@pytest.mark.integration
class TestNotificationErrors(unittest.TestCase):
    """Test notification graceful handling of missing headers."""

    def test_handles_missing_from_header(self):
        """Missing From header renders as 'Unknown'."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("", "No From Header", "Body."))
        self.assertIn("Unknown", payload)

    def test_handles_missing_subject(self):
        """Missing Subject header renders as 'No Subject'."""
        from postoffice.services.message import build_email_payload
        payload = build_email_payload(_envelope("sender@example.com", "", "Body."))
        self.assertIn("No Subject", payload)


def run_tests():
    """Run all tests."""
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    suite.addTests(loader.loadTestsFromTestCase(TestBuildEmailPayload))
    suite.addTests(loader.loadTestsFromTestCase(TestNotificationErrors))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(run_tests())
