"""Pure, database-free auto paper-trade execution logic."""

import math


def execute_auto_entries(
    results,
    current_prices,
    cash_balance,
    open_positions,
    next_trade_id,
    current_equity,
    daily_pnl,
    daily_loss_limit,
    max_positions=2,
    risk_percent=1.0,
    stop_loss_percent=2.0,
    take_profit_percent=4.0,
    opened_at="",
):
    """Return a new simulated account state without mutating inputs or using a DB."""
    cash = float(cash_balance)
    equity = float(current_equity)
    trade_id = int(next_trade_id)
    positions = [dict(p) for p in open_positions]
    opened = []
    skipped = []

    for item in results:
        if item.get("signal") != "BUY WATCH":
            continue

        symbol = str(item.get("symbol", "")).strip()
        if not symbol:
            skipped.append({"symbol": symbol, "reason": "INVALID_SYMBOL"})
            continue

        if daily_pnl <= -abs(float(daily_loss_limit)):
            skipped.append({"symbol": symbol, "reason": "DAILY_LOSS_LIMIT"})
            break

        if len(positions) >= int(max_positions):
            skipped.append({"symbol": symbol, "reason": "MAX_OPEN_POSITIONS"})
            break

        if any(p.get("symbol") == symbol for p in positions):
            skipped.append({"symbol": symbol, "reason": "DUPLICATE_SYMBOL"})
            continue

        try:
            entry = float(current_prices.get(symbol, 0))
        except (TypeError, ValueError):
            entry = 0.0

        if not math.isfinite(entry) or entry <= 0:
            skipped.append({"symbol": symbol, "reason": "INVALID_PRICE"})
            continue

        stop_price = entry * (1 - float(stop_loss_percent) / 100)
        target_price = entry * (1 + float(take_profit_percent) / 100)
        risk_budget = equity * (float(risk_percent) / 100)
        risk_per_unit = entry - stop_price

        if (
            not math.isfinite(risk_per_unit)
            or risk_per_unit <= 0
            or not math.isfinite(risk_budget)
            or risk_budget <= 0
            or not math.isfinite(cash)
            or cash <= 0
        ):
            skipped.append({"symbol": symbol, "reason": "INVALID_SIZE"})
            continue

        quantity_by_risk = risk_budget / risk_per_unit
        quantity_by_cash = cash / entry
        quantity = min(quantity_by_risk, quantity_by_cash)
        notional = quantity * entry

        if (
            not math.isfinite(quantity)
            or not math.isfinite(notional)
            or quantity <= 0
            or notional < 1
            or notional > cash
        ):
            skipped.append({"symbol": symbol, "reason": "INSUFFICIENT_CASH"})
            continue

        trade = {
            "trade_id": trade_id,
            "symbol": symbol,
            "side": "LONG",
            "entry_price": entry,
            "mark_price": entry,
            "quantity": quantity,
            "notional_usdt": notional,
            "stop_loss": stop_price,
            "take_profit": target_price,
            "risk_budget_usdt": risk_budget,
            "opened_at": opened_at,
        }

        positions.append(trade)
        cash -= notional
        trade_id += 1
        opened.append(symbol)

    return {
        "cash_balance": cash,
        "open_positions": positions,
        "next_trade_id": trade_id,
        "opened": opened,
        "skipped": skipped,
    }
