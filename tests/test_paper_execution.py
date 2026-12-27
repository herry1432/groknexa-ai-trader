import unittest

from paper_execution import execute_auto_entries


class AutoExecutionTests(unittest.TestCase):
    def setUp(self):
        self.kwargs = {
            "results": [{"symbol": "BTCUSDT", "signal": "BUY WATCH"}],
            "current_prices": {"BTCUSDT": 100.0},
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
        self.assertEqual(result["open_positions"][0]["side"], "LONG")
        self.assertAlmostEqual(result["cash_balance"], 990.0)

    def test_wait_does_not_open(self):
        self.kwargs["results"] = [{"symbol": "BTCUSDT", "signal": "WAIT"}]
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
            {"symbol": "ETHUSDT"}, {"symbol": "SOLUSDT"}
        ]
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["skipped"][0]["reason"], "MAX_OPEN_POSITIONS")

    def test_duplicate_symbol_is_blocked(self):
        self.kwargs["open_positions"] = [{"symbol": "BTCUSDT"}]
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["skipped"][0]["reason"], "DUPLICATE_SYMBOL")

    def test_invalid_price_is_blocked(self):
        self.kwargs["current_prices"] = {"BTCUSDT": 0}
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["skipped"][0]["reason"], "INVALID_PRICE")

    def test_small_cash_is_blocked(self):
        self.kwargs["cash_balance"] = 0.5
        result = execute_auto_entries(**self.kwargs)
        self.assertEqual(result["skipped"][0]["reason"], "INSUFFICIENT_CASH")


if __name__ == "__main__":
    unittest.main()
