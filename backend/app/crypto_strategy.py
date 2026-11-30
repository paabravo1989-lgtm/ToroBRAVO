"""Rule-based multi-timeframe crypto signal engine.

Signal labels are LONG, SHORT and WAIT. The confluence score is a rule score,
not a probability or a promise of profitability.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class FrameMetrics:
    close: float
    ema20: float | None
    ema50: float
    ema200: float
    ema50_slope_up: bool
    ema50_slope_down: bool
    ema20_slope_up: bool
    ema20_slope_down: bool
    rsi14: float
    macd_hist: float
    macd_hist_previous: float
    atr14: float
    relative_volume: float
    pullback_reclaimed: bool
    pullback_rejected: bool
    swing_low: float
    swing_high: float
    candle_timestamp: int


def _validate_candles(candles: list[list[Any]], minimum: int, label: str) -> pd.DataFrame:
    if len(candles) < minimum:
        raise ValueError(f"{label}: se requieren al menos {minimum} velas cerradas")
    frame = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
    for column in ("timestamp", "open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
    if len(frame) < minimum:
        raise ValueError(f"{label}: datos OHLCV insuficientes después de validación")
    if (frame["close"] <= 0).any() or (frame["low"] <= 0).any():
        raise ValueError(f"{label}: precios no positivos")
    if (frame["high"] < frame["low"]).any() or (frame["volume"] < 0).any():
        raise ValueError(f"{label}: velas OHLCV inválidas")
    if not frame["timestamp"].is_monotonic_increasing:
        frame = frame.sort_values("timestamp")
    return frame.reset_index(drop=True)


def _indicators(candles: list[list[Any]], label: str, needs_trigger: bool) -> FrameMetrics:
    frame = _validate_candles(candles, 220 if not needs_trigger else 80, label)
    close, high, low, volume = frame["close"], frame["high"], frame["low"], frame["volume"]
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.where(loss.ne(0), 100.0)
    rsi = rsi.where(gain.ne(0), 0.0)
    rsi = rsi.where(~(gain.eq(0) & loss.eq(0)), 50.0)

    macd_line = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_hist = macd_line - macd_line.ewm(span=9, adjust=False).mean()
    previous_close = close.shift(1)
    true_range = pd.concat([
        high - low, (high - previous_close).abs(), (low - previous_close).abs()
    ], axis=1).max(axis=1)
    atr = true_range.rolling(14).mean()
    average_volume = volume.shift(1).rolling(20).mean()
    relative_volume = volume / average_volume.replace(0, np.nan)

    last = len(frame) - 1
    pullback_reclaimed = pullback_rejected = False
    if needs_trigger:
        for index in range(max(0, last - 5), last):
            if low.iloc[index] <= ema20.iloc[index] * 1.003:
                pullback_reclaimed = close.iloc[last] > ema20.iloc[last]
            if high.iloc[index] >= ema20.iloc[index] * 0.997:
                pullback_rejected = close.iloc[last] < ema20.iloc[last]
        swing_low = float(low.iloc[max(0, last - 10): last + 1].min())
        swing_high = float(high.iloc[max(0, last - 10): last + 1].max())
        ema20_value: float | None = float(ema20.iloc[last])
    else:
        swing_low, swing_high, ema20_value = float(low.iloc[last]), float(high.iloc[last]), None

    values = [
        float(close.iloc[last]), float(ema50.iloc[last]), float(ema200.iloc[last]),
        float(rsi.iloc[last]), float(macd_hist.iloc[last]), float(macd_hist.iloc[last - 1]),
        float(atr.iloc[last]),
        float(relative_volume.iloc[last]) if pd.notna(relative_volume.iloc[last]) else 0.0,
    ]
    if any(not np.isfinite(value) for value in values):
        raise ValueError(f"{label}: no fue posible calcular todos los indicadores")

    lookback = max(0, last - 5)
    return FrameMetrics(
        close=values[0], ema20=ema20_value, ema50=values[1], ema200=values[2],
        ema50_slope_up=float(ema50.iloc[last]) > float(ema50.iloc[lookback]),
        ema50_slope_down=float(ema50.iloc[last]) < float(ema50.iloc[lookback]),
        ema20_slope_up=float(ema20.iloc[last]) > float(ema20.iloc[lookback]) if needs_trigger else False,
        ema20_slope_down=float(ema20.iloc[last]) < float(ema20.iloc[lookback]) if needs_trigger else False,
        rsi14=values[3], macd_hist=values[4], macd_hist_previous=values[5],
        atr14=values[6], relative_volume=values[7],
        pullback_reclaimed=pullback_reclaimed, pullback_rejected=pullback_rejected,
        swing_low=swing_low, swing_high=swing_high,
        candle_timestamp=int(frame["timestamp"].iloc[last]),
    )


def _bias(frame: FrameMetrics) -> str:
    if frame.close > frame.ema50 > frame.ema200 and frame.ema50_slope_up:
        return "BULLISH"
    if frame.close < frame.ema50 < frame.ema200 and frame.ema50_slope_down:
        return "BEARISH"
    return "NEUTRAL"


def _levels(side: str, entry: float, atr: float, swing_low: float, swing_high: float,
            capital: float, risk_pct: float, max_position_pct: float = 10.0) -> dict[str, float]:
    if side == "LONG":
        stop = min(entry - 1.5 * atr, swing_low - 0.1 * atr)
        risk_per_unit = entry - stop
        target_1, target_2 = entry + risk_per_unit, entry + 2 * risk_per_unit
    else:
        stop = max(entry + 1.5 * atr, swing_high + 0.1 * atr)
        risk_per_unit = stop - entry
        target_1, target_2 = entry - risk_per_unit, entry - 2 * risk_per_unit
    if risk_per_unit <= 0 or target_2 <= 0:
        raise ValueError("Niveles de riesgo inválidos")

    risk_budget = capital * risk_pct / 100
    max_notional = capital * max_position_pct / 100
    units = min(risk_budget / risk_per_unit, max_notional / entry)
    return {
        "entry_price": round(entry, 8),
        "stop_loss": round(stop, 8),
        "take_profit_1": round(target_1, 8),
        "take_profit_2": round(target_2, 8),
        "risk_per_unit": round(risk_per_unit, 8),
        "risk_budget": round(risk_budget, 4),
        "estimated_risk": round(units * risk_per_unit, 4),
        "position_units": round(units, 8),
        "notional_value": round(units * entry, 4),
        "max_position_pct": max_position_pct,
        "risk_reward_tp1": 1.0,
        "risk_reward_tp2": 2.0,
    }


def evaluate_crypto_signal(symbol: str, frames: dict[str, list[list[Any]]],
                           provider: str, pair: str, capital: float = 10_000.0,
                           risk_pct: float = 1.0) -> dict[str, Any]:
    if capital <= 0:
        raise ValueError("El capital debe ser positivo")
    if not 0.1 <= risk_pct <= 2.0:
        raise ValueError("El riesgo por operación debe estar entre 0.1% y 2.0%")

    daily = _indicators(frames["1d"], "1D", False)
    four_hour = _indicators(frames["4h"], "4H", False)
    hourly = _indicators(frames["1h"], "1H", True)
    daily_bias, four_hour_bias = _bias(daily), _bias(four_hour)

    long_checks = {
        "Régimen diario alcista": daily_bias == "BULLISH",
        "Régimen 4H alcista": four_hour_bias == "BULLISH",
        "Rebote 1H sobre EMA20 después del retroceso": hourly.pullback_reclaimed and hourly.ema20_slope_up,
        "RSI 1H en zona de continuación (45–65)": 45 <= hourly.rsi14 <= 65,
        "MACD 1H positivo y creciendo": hourly.macd_hist > 0 and hourly.macd_hist > hourly.macd_hist_previous,
        "Volumen relativo 1H >= 1.20": hourly.relative_volume >= 1.20,
    }
    short_checks = {
        "Régimen diario bajista": daily_bias == "BEARISH",
        "Régimen 4H bajista": four_hour_bias == "BEARISH",
        "Rechazo 1H bajo EMA20 después del rebote": hourly.pullback_rejected and hourly.ema20_slope_down,
        "RSI 1H en zona de continuación bajista (35–55)": 35 <= hourly.rsi14 <= 55,
        "MACD 1H negativo y cayendo": hourly.macd_hist < 0 and hourly.macd_hist < hourly.macd_hist_previous,
        "Volumen relativo 1H >= 1.20": hourly.relative_volume >= 1.20,
    }

    if all(long_checks.values()):
        side, checks = "LONG", long_checks
    elif all(short_checks.values()):
        side, checks = "SHORT", short_checks
    else:
        side = "WAIT"
        checks = long_checks if sum(long_checks.values()) >= sum(short_checks.values()) else short_checks

    passed = [label for label, ok in checks.items() if ok]
    blockers = [label for label, ok in checks.items() if not ok]
    result: dict[str, Any] = {
        "symbol": symbol.upper(),
        "market_pair": pair,
        "signal": side,
        "signal_quality": round(len(passed) / len(checks) * 100, 1),
        "conditions_passed": len(passed),
        "conditions_total": len(checks),
        "score_explanation": "Confluencia de reglas; no es una probabilidad ni una tasa de acierto.",
        "provider": provider,
        "currency": "USDT",
        "timeframes": {"regime": "1d + 4h", "entry": "1h"},
        "market_price": round(hourly.close, 8),
        "market_timestamp": datetime.fromtimestamp(hourly.candle_timestamp / 1000, timezone.utc).isoformat(),
        "daily_bias": daily_bias,
        "four_hour_bias": four_hour_bias,
        "entry_checks": checks,
        "reasons": passed,
        "blockers": blockers,
        "execution_mode": "ANALYTICAL_ONLY",
        "short_execution_supported": False,
        "exit_plan": [
            "Stop: cerrar el 100% si el precio alcanza el stop-loss.",
            "TP1 (1R): considerar cerrar el 50% y mover el stop restante al precio de entrada.",
            "TP2 (2R): cerrar el resto de la posición simulada.",
            "Invalidación adicional: cerrar si el régimen 4H deja de coincidir con la dirección de la señal.",
        ],
    }
    if side != "WAIT":
        if hourly.atr14 <= 0:
            raise ValueError("ATR inválido; no se pueden calcular niveles de riesgo")
        result.update(_levels(side, hourly.close, hourly.atr14, hourly.swing_low,
                              hourly.swing_high, capital, risk_pct))
        result["risk_pct_requested"] = risk_pct
        result["capital_reference"] = capital
        result["note"] = (
            "SHORT es una señal analítica. Su ejecución requiere derivados/margen; esta API no abre posiciones."
            if side == "SHORT"
            else "LONG es una señal analítica. Esta API no abre posiciones."
        )
    else:
        result["note"] = "Esperar. No se cumplieron todas las condiciones de entrada."
    return result


def analyze_crypto_frames(symbol: str, frames: dict[str, list[list[Any]]], provider: str,
                          pair: str, capital: float = 10_000.0,
                          risk_pct: float = 1.0) -> dict[str, Any]:
    return evaluate_crypto_signal(symbol, frames, provider, pair, capital, risk_pct)
