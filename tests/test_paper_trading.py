import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from paper_trading import PaperTradingAdapter


class PaperTradingAdapterTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.rpc.return_value.execute.return_value = SimpleNamespace(
            data="CLOSED"
        )
        self.adapter = PaperTradingAdapter(self.client, "user-123")
        self.trade = {
            "trade_id": 7,
            "symbol": "BTCUSDT",
            "side": "LONG",
            "entry_price": 100.0,
            "exit_price": 110.0,
            "quantity": 2.0,
            "pnl_usdt": 20.0,
            "exit_reason": "MANUAL CLOSE",
            "opened_at": "2026-12-22 10:00:00 UTC",
            "closed_at": "2026-12-22 11:00:00 UTC",
        }

    def close_trade(self):
        return self.adapter.persist_close_transaction(
            self.trade, [{"trade_id": 8}], 1020.0, 9
        )

    def test_sends_complete_atomic_close_payload(self):
        self.assertEqual(self.close_trade(), "CLOSED")
        self.client.rpc.assert_called_once_with(
            "close_user_paper_trade",
            {
                "p_user_id": "user-123",
                "p_app_trade_id": 7,
                "p_cash_balance": 1020.0,
                "p_open_positions": [{"trade_id": 8}],
                "p_next_trade_id": 9,
                "p_trade": {
                    "symbol": "BTCUSDT",
                    "side": "LONG",
                    "entry_price": 100.0,
                    "exit_price": 110.0,
                    "quantity": 2.0,
                    "pnl": 20.0,
                    "status": "CLOSED",
                    "exit_reason": "MANUAL CLOSE",
                    "opened_at": "2026-12-22 10:00:00 UTC",
                    "closed_at": "2026-12-22 11:00:00 UTC",
                },
            },
        )

    def test_unwraps_list_response(self):
        self.client.rpc.return_value.execute.return_value.data = ["CLOSED"]
        self.assertEqual(self.close_trade(), "CLOSED")

    def test_preserves_already_closed_result_for_idempotent_retry(self):
        self.client.rpc.return_value.execute.return_value.data = "ALREADY_CLOSED"
        self.assertEqual(self.close_trade(), "ALREADY_CLOSED")

    def test_rejects_unexpected_database_result(self):
        self.client.rpc.return_value.execute.return_value.data = "STATE_MISMATCH"
        with self.assertLogs("paper_trading", level="WARNING"):
            self.assertFalse(self.close_trade())

    def test_does_not_call_database_without_client_or_user(self):
        no_client = PaperTradingAdapter(None, "user-123")
        no_user = PaperTradingAdapter(self.client, None)

        self.assertFalse(
            no_client.persist_close_transaction(self.trade, [], 0.0, 1)
        )
        self.assertFalse(no_user.persist_close_transaction(self.trade, [], 0.0, 1))
        self.client.rpc.assert_not_called()

    def test_database_exception_fails_closed(self):
        self.client.rpc.return_value.execute.side_effect = RuntimeError("offline")
        with self.assertLogs("paper_trading", level="ERROR"):
            self.assertFalse(self.close_trade())


if __name__ == "__main__":
    unittest.main()
