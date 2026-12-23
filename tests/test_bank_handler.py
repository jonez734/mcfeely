import argparse
import unittest
from unittest.mock import Mock

from postoffice.api.handler import BankServiceHandler, SessionManager


class TestBankServiceHandler(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.args = argparse.Namespace(debug=False)
        self.sessions = SessionManager()
        self.handler = BankServiceHandler(self.args, self.sessions)
        self.handler.bank_service = Mock()
        self.sessions.register_session(1, "alice", is_sysop=False)
        self.sessions.register_session(2, "root", is_sysop=True)

    async def test_balance_defaults_to_authenticated_member(self):
        self.handler.bank_service.get_balance.return_value = 125

        response = await self.handler._handle_balance(1, {})

        self.assertEqual(
            response,
            {"type": "bank_balance", "moniker": "alice", "balance": 125},
        )
        self.handler.bank_service.get_balance.assert_called_once_with("alice")

    async def test_own_account_balance_is_allowed_case_insensitively(self):
        self.handler.bank_service.get_balance.return_value = 20

        response = await self.handler._handle_balance(1, {"moniker": " Alice "})

        self.assertEqual(response["moniker"], "Alice")
        self.handler.bank_service.get_balance.assert_called_once_with("Alice")

    async def test_cross_account_balance_is_denied(self):
        response = await self.handler._handle_balance(1, {"moniker": "bob"})

        self.assertEqual(response["code"], "forbidden")
        self.handler.bank_service.get_balance.assert_not_called()

    async def test_sysop_can_read_another_account(self):
        self.handler.bank_service.get_balance.return_value = 75

        response = await self.handler._handle_balance(2, {"moniker": "alice"})

        self.assertEqual(response["balance"], 75)
        self.handler.bank_service.get_balance.assert_called_once_with("alice")

    async def test_missing_session_is_denied(self):
        response = await self.handler._handle_balance(999, {"moniker": "alice"})

        self.assertEqual(response["code"], "not_authenticated")
        self.handler.bank_service.get_balance.assert_not_called()

    async def test_add_records_authenticated_actor(self):
        self.handler.bank_service.add_funds.return_value = {
            "success": True,
            "new_balance": 150,
        }

        response = await self.handler._handle_add(
            1, {"moniker": "alice", "amount": 25, "description": "deposit"}
        )

        self.assertEqual(response["type"], "bank_added")
        self.handler.bank_service.add_funds.assert_called_once_with(
            "alice",
            25,
            transaction_type="deposit",
            description="deposit",
            member_moniker="alice",
        )

    async def test_cross_account_deposit_is_denied(self):
        response = await self.handler._handle_add(
            1, {"moniker": "bob", "amount": 25}
        )

        self.assertEqual(response["code"], "forbidden")
        self.handler.bank_service.add_funds.assert_not_called()

    async def test_sysop_can_deposit_to_another_account(self):
        self.handler.bank_service.add_funds.return_value = {
            "success": True,
            "new_balance": 25,
        }

        response = await self.handler._handle_add(
            2, {"moniker": "alice", "amount": 25}
        )

        self.assertEqual(response["type"], "bank_added")
        self.handler.bank_service.add_funds.assert_called_once_with(
            "alice",
            25,
            transaction_type="deposit",
            description="deposit",
            member_moniker="root",
        )

    async def test_invalid_add_amounts_are_rejected(self):
        for amount in (0, -1, True, 1.5, "10", None):
            with self.subTest(amount=amount):
                self.handler.bank_service.add_funds.reset_mock()
                response = await self.handler._handle_add(
                    1, {"moniker": "alice", "amount": amount}
                )
                self.assertEqual(response["code"], "invalid_request")
                self.handler.bank_service.add_funds.assert_not_called()

    async def test_overlong_or_non_text_description_is_rejected(self):
        for description in ("x" * 257, None, 123):
            with self.subTest(description=description):
                response = await self.handler._handle_add(
                    1,
                    {"moniker": "alice", "amount": 1, "description": description},
                )
                self.assertEqual(response["code"], "invalid_request")
        self.handler.bank_service.add_funds.assert_not_called()

    async def test_remove_rejects_non_positive_and_boolean_amounts(self):
        for amount in (0, -1, True, 1.5):
            with self.subTest(amount=amount):
                response = await self.handler._handle_remove(
                    1, {"moniker": "alice", "amount": amount}
                )
                self.assertEqual(response["code"], "invalid_request")
        self.handler.bank_service.remove_funds.assert_not_called()

    async def test_history_defaults_to_authenticated_member_and_caps_limit(self):
        self.handler.bank_service.get_history.return_value = []

        response = await self.handler._handle_history(1, {"limit": 1000})

        self.assertEqual(response["type"], "bank_history")
        self.handler.bank_service.get_history.assert_called_once_with("alice", 100)

    async def test_history_rejects_invalid_limits(self):
        for limit in (0, -1, True, 1.5, "10", None):
            with self.subTest(limit=limit):
                response = await self.handler._handle_history(1, {"limit": limit})
                self.assertEqual(response["code"], "invalid_request")
        self.handler.bank_service.get_history.assert_not_called()

    async def test_history_denies_other_member(self):
        response = await self.handler._handle_history(
            1, {"moniker": "bob", "limit": 10}
        )

        self.assertEqual(response["code"], "forbidden")
        self.handler.bank_service.get_history.assert_not_called()

    async def test_service_exception_is_returned_as_generic_failure(self):
        self.handler.bank_service.get_history.side_effect = RuntimeError("db secret")

        response = await self.handler._handle_history(1, {})

        self.assertEqual(response["code"], "history_failed")
        self.assertNotIn("db secret", response["message"])


if __name__ == "__main__":
    unittest.main()
