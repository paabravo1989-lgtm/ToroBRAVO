"""Transparent, deterministic technical indicators for OHLCV candles.

The score is a normalized heuristic from 0 to 100. It is not a probability,
forecast, win rate, or investment recommendation.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def ema_series(values: Sequence[float], period: int) -> list[float]:
    if period <= 0:
        raise ValueError("period must be greater than zero")
    if not values:
        return []
    alpha = 2.0 / (period + 1.0)
    result = [float(values[0])]
    for value in values[1:]:
        result.append((float(value) * alpha) + (result[-1] * (1.0 - alpha)))
    return result


def ema(values: Sequence[float], period: int) -> float:
    series = ema_series(values, period)
    if len(series) < period:
        raise ValueError(f"at least {period} values are required")
    return series[-1]


def rsi(values: Sequence[float], period: int = 14) -> float:
    if period <= 0:
        raise ValueError("period must be greater than zero")
    if len(values) <= period:
        raise ValueError(f"at least {period + 1} values are required")
    changes = [float(values[i]) - float(values[i - 1]) for i in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for index in range(period, len(gains)):
        avg_gain = ((avg_gain * (period - 1)) + gains[index]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[index]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    relative_strength = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))


def macd(values: Sequence[float]) -> dict[str, float]:
    if len(values) < 35:
        raise ValueError("at least 35 values are required for MACD(12, 26, 9)")
    fast = ema_series(values, 12)
    slow = ema_series(values, 26)
    macd_line = [fast[i] - slow[i] for i in range(len(values))]
    signal_line = ema_series(macd_line, 9)
    line = macd_line[-1]
    signal = signal_line[-1]
    return {"line": line, "signal": signal, "histogram": line - signal}


def analyze_ohlcv(candles: Sequence[Sequence[Any]]) -> dict[str, Any]:
    """Calculate indicators and a transparent technical score from OHLCV rows."""
    if len(candles) < 220:
        raise ValueError("at least 220 candles are required for EMA(200) and warm-up")
    closes = [float(row[4]) for row in candles]
    volumes = [float(row[5]) for row in candles]
    if any(value <= 0 for value in closes):
        raise ValueError("close prices must be positive")
    if any(value < 0 for value in volumes):
        raise ValueError("volumes cannot be negative")

    ema9 = ema(closes, 9)
    ema21 = ema(closes, 21)
    ema50 = ema(closes, 50)
    ema200 = ema(closes, 200)
    rsi14 = rsi(closes, 14)
    macd_values = macd(closes)

    previous_volumes = volumes[-21:-1]
    average_volume = sum(previous_volumes) / len(previous_volumes)
    relative_volume = (volumes[-1] / average_volume) if average_volume > 0 else 0.0

    trend_points = (
        (10 if closes[-1] > ema200 else 0)
        + (10 if ema9 > ema21 else 0)
        + (10 if ema21 > ema50 else 0)
        + (10 if ema50 > ema200 else 0)
    )
    rsi_points = (
        15 if 50 <= rsi14 <= 70
        else 10 if 45 <= rsi14 < 50 or 70 < rsi14 <= 75
        else 5 if 40 <= rsi14 < 45 or 75 < rsi14 <= 80
        else 0
    )
    macd_points = 10 if macd_values["histogram"] > 0 else 0
    momentum_points = rsi_points + macd_points
    volume_points = 15 if relative_volume >= 1.5 else 10 if relative_volume >= 1.0 else 5

    # Raw maximum = trend 40 + momentum 25 + volume 15 = 80.
    raw_score = trend_points + momentum_points + volume_points
    raw_maximum = 80
    score = round((raw_score / raw_maximum) * 100)

    return {
        "last_close": closes[-1],
        "indicators": {
            "ema_9": ema9,
            "ema_21": ema21,
            "ema_50": ema50,
            "ema_200": ema200,
            "rsi_14": rsi14,
            "macd": macd_values,
            "relative_volume": relative_volume,
        },
        "score": score,
        "score_type": "heuristic_0_100_not_probability",
        "score_breakdown": {
            "trend": trend_points,
            "momentum": momentum_points,
            "volume": volume_points,
            "raw_score": raw_score,
            "raw_maximum": raw_maximum,
        },
    }
