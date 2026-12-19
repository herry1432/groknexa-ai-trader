"""Scheduled public-market scanner for GROKNEXA AI TRADER.

Research-only: reads public Binance market data and writes latest_scan.json.
It does not place exchange orders or modify Streamlit paper-trading balances.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://data-api.binance.vision"
WATCHLIST = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT"]
TIMEOUT = 20


def fetch_klines(symbol: str):
    response = requests.get(
        f"{BASE_URL}/api/v3/klines",
        params={"symbol": symbol, "interval": "15m", "limit": 100},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def calculate_rsi(closes, period=14):
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(delta, 0.0) for delta in deltas]
    losses = [max(-delta, 0.0) for delta in deltas]
    if len(gains) < period:
        return None
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return None
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def ema_series(values, span):
    alpha = 2.0 / (span + 1.0)
    result = values[0]
    series = [result]
    for value in values[1:]:
        result = alpha * value + (1.0 - alpha) * result
        series.append(result)
    return series


def analyse_symbol(symbol):
    rows = fetch_klines(symbol)
    if len(rows) < 30:
        return {
            "symbol": symbol, "price": float(rows[-1][4]) if rows else None,
            "signal": "WAIT", "rsi": None, "trend": "Insufficient data",
            "risk": "CAUTION", "setup_status": "WAIT",
            "reason": "Not enough candles",
        }

    closes = [float(row[4]) for row in rows]
    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    current_rsi = calculate_rsi(closes)
    ema9 = ema_series(closes, 9)
    ema21 = ema_series(closes, 21)
    macd_line = [
        fast - slow
        for fast, slow in zip(ema_series(closes, 12), ema_series(closes, 26))
    ]
    macd_signal = ema_series(macd_line, 9)
    average_volume = sum(volumes[-21:-1]) / len(volumes[-21:-1])
    relative_volume = volumes[-1] / average_volume if average_volume > 0 else 0
    volume_ok = relative_volume >= 1.2
    trend_up = ema9[-1] > ema21[-1]
    momentum_ok = current_rsi is not None and 50 <= current_rsi <= 70
    macd_bullish = macd_line[-1] > macd_signal[-1]
    true_ranges = []
    for index, (high, low) in enumerate(zip(highs, lows)):
        if index == 0:
            true_ranges.append(high - low)
        else:
            previous_close = closes[index - 1]
            true_ranges.append(max(
                high - low,
                abs(high - previous_close),
                abs(low - previous_close),
            ))
    atr = sum(true_ranges[-14:]) / 14
    atr_percent = atr / closes[-1] * 100 if closes[-1] > 0 else None
    atr_ok = atr_percent is not None and 0.2 <= atr_percent <= 5
    one_candle_move = abs(closes[-1] / closes[-2] - 1.0) if closes[-2] else 1.0
    candle_move_ok = one_candle_move < 0.06
    risk_pass = atr_ok and candle_move_ok
    setup_status = (
        "PASS"
        if trend_up and momentum_ok and volume_ok and macd_bullish and risk_pass
        else "WAIT"
    )
    signal = "BUY WATCH" if setup_status == "PASS" else "WAIT"
    reason = "; ".join([
        "EMA trend up" if trend_up else "EMA trend not up",
        f"RSI {current_rsi:.1f} (50-70)" if current_rsi is not None else "RSI unavailable",
        f"relative volume {relative_volume:.2f}x",
        "MACD bullish" if macd_bullish else "MACD not bullish",
        f"ATR {atr_percent:.2f}%" if atr_percent is not None else "ATR unavailable",
        "single-candle move below 6%" if candle_move_ok else "single-candle move at least 6%",
    ])
    return {
        "symbol": symbol,
        "price": closes[-1],
        "signal": signal,
        "rsi": round(current_rsi, 2) if current_rsi is not None else None,
        "trend": "Bullish" if trend_up else "Not bullish",
        "risk": "PASS" if risk_pass else "CAUTION",
        "setup_status": setup_status,
        "reason": reason,
    }


def main():
    results = []
    for symbol in WATCHLIST:
        try:
            results.append(analyse_symbol(symbol))
        except Exception as exc:
            results.append({
                "symbol": symbol, "price": None, "signal": "ERROR", "rsi": None,
                "trend": "Unknown", "risk": "UNKNOWN", "setup_status": "WAIT",
                "reason": str(exc)[:160],
            })

    output = {
        "scanner": "GROKNEXA AI TRADER scheduled research scan",
        "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "interval": "15m",
        "mode": "RESEARCH_ONLY",
        "real_exchange_orders": False,
        "results": results,
    }
    Path("latest_scan.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
