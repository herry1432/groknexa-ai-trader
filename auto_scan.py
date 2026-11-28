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
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def ema(values, span):
    alpha = 2.0 / (span + 1.0)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def analyse_symbol(symbol):
    rows = fetch_klines(symbol)
    if len(rows) < 30:
        return {
            "symbol": symbol, "price": float(rows[-1][4]) if rows else None,
            "signal": "WAIT", "rsi": None, "trend": "Insufficient data",
            "risk": "CAUTION", "reason": "Not enough candles",
        }

    closes = [float(row[4]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    current_rsi = calculate_rsi(closes)
    ema9 = ema(closes, 9)
    ema21 = ema(closes, 21)
    average_volume = sum(volumes[-21:-1]) / len(volumes[-21:-1])
    volume_ok = volumes[-1] >= average_volume if average_volume else False
    trend_up = ema9 > ema21
    momentum_ok = current_rsi is not None and 45 <= current_rsi <= 70
    one_candle_move = abs(closes[-1] / closes[-2] - 1.0) if closes[-2] else 1.0
    risk_pass = volume_ok and one_candle_move < 0.06
    signal = "BUY WATCH" if trend_up and momentum_ok and volume_ok and risk_pass else "WAIT"
    reason = "; ".join([
        "EMA trend up" if trend_up else "EMA trend not up",
        f"RSI {current_rsi:.1f}" if current_rsi is not None else "RSI unavailable",
        "volume above average" if volume_ok else "volume below average",
    ])
    return {
        "symbol": symbol,
        "price": closes[-1],
        "signal": signal,
        "rsi": round(current_rsi, 2) if current_rsi is not None else None,
        "trend": "Bullish" if trend_up else "Not bullish",
        "risk": "PASS" if risk_pass else "CAUTION",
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
                "trend": "Unknown", "risk": "UNKNOWN", "reason": str(exc)[:160],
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
