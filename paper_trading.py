"""Database adapter for atomic paper-trade close operations."""

import logging


logger = logging.getLogger(__name__)


def _response_data(response):
    if isinstance(response, dict):
        return response.get("data")
    return getattr(response, "data", None)


class PaperTradingAdapter:
    """Persist account and trade-history changes through the close RPC."""

    def __init__(self, client, user_id):
        self.client = client
        self.user_id = user_id

    def persist_close_transaction(
        self, trade, new_open_positions, new_cash_balance, next_trade_id
    ):
        if self.client is None or not self.user_id:
            return False

        try:
            payload = {
                "symbol": str(trade.get("symbol", "")),
                "side": str(trade.get("side", "LONG")),
                "entry_price": float(trade.get("entry_price", 0)),
                "exit_price": float(trade.get("exit_price", 0)),
                "quantity": float(trade.get("quantity", 0)),
                "pnl": float(trade.get("pnl_usdt", 0)),
                "status": "CLOSED",
                "exit_reason": str(trade.get("exit_reason", "")),
                "opened_at": trade.get("opened_at"),
                "closed_at": trade.get("closed_at"),
            }
            response = self.client.rpc(
                "close_user_paper_trade",
                {
                    "p_user_id": str(self.user_id),
                    "p_app_trade_id": int(trade["trade_id"]),
                    "p_cash_balance": float(new_cash_balance),
                    "p_open_positions": new_open_positions,
                    "p_next_trade_id": int(next_trade_id),
                    "p_trade": payload,
                },
            ).execute()
            result = _response_data(response)
            if isinstance(result, list):
                result = result[0] if result else None
            if result in {"CLOSED", "ALREADY_CLOSED"}:
                return result
            logger.warning("Atomic paper-trade close was rejected by the database.")
            return False
        except Exception:
            logger.exception("Atomic paper-trade close failed.")
            return False
