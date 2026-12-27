import unittest

from paper_execution import execute_auto_entries


class AutoExecutionTests(unittest.TestCase):
    def setUp(self):
        self.results = [
            {"symbol": "BTCUSDT", "signal": "BUY WATCH"},
        ]
        self.prices = {"BTCUSDT": 100.0}
        self.kwargs = {
            "results": self.results,
            "current_prices": self.prices,
            "cash_balance": 1000.0,
            "open_positions": [],
            "next_trade_id": 1,
            "current_equity": 1000.0,
            "daily_pnl": 0.0,
            "daily_loss_limit": 30.0,
            "opened_at": "2026-12-28 00:00:00 UTC",
        }

    def test_buy_watch_opens_virtual_long(self):
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], ["BTCUSDT"])
        self.assertEqual(len(result["open_positions"]), 1)
        trade = result["open_positions"][0]
        self.assertEqual(trade["side"], "LONG")
        self.assertEqual(trade["trade_id"], 1)
        self.assertAlmostEqual(trade["stop_loss"], 98.0)
        self.assertAlmostEqual(trade["take_profit"], 104.0)
        self.assertAlmostEqual(result["cash_balance"], 990.0)
        self.assertEqual(result["next_trade_id"], 2)

    def test_wait_does_not_open(self):
        self.kwargs["results"] = [
            {"symbol": "BTCUSDT", "signal": "WAIT"}
        ]
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["cash_balance"], 1000.0)

    def test_daily_loss_limit_blocks_entry(self):
        self.kwargs["daily_pnl"] = -30.0
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["skipped"][0]["reason"], "DAILY_LOSS_LIMIT")

    def test_max_positions_blocks_entry(self):
        self.kwargs["open_positions"] = [
            {"symbol": "ETHUSDT", "trade_id": 1},
            {"symbol": "SOLUSDT", "trade_id": 2},
        ]
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["skipped"][0]["reason"], "MAX_OPEN_POSITIONS")

    def test_duplicate_symbol_is_blocked(self):
        self.kwargs["open_positions"] = [
            {"symbol": "BTCUSDT", "trade_id": 1}
        ]
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["skipped"][0]["reason"], "DUPLICATE_SYMBOL")

    def test_invalid_price_is_blocked(self):
        self.kwargs["current_prices"] = {"BTCUSDT": 0}
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["skipped"][0]["reason"], "INVALID_PRICE")

    def test_small_cash_is_blocked(self):
        self.kwargs["cash_balance"] = 0.5
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["opened"], [])
        self.assertEqual(result["skipped"][0]["reason"], "INSUFFICIENT_CASH")

    def test_input_state_is_not_mutated(self):
        original_positions = []
        self.kwargs["open_positions"] = original_positions
        execute_auto_entries(**self.kwargs)
        self.assertEqual(original_positions, [])
        self.assertEqual(self.kwargs["cash_balance"], 1000.0)
        self.assertEqual(self.kwargs["next_trade_id"], 1)


if __name__ == "__main__":
    unittest.main()
