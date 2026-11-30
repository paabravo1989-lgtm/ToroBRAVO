"""Historical crypto backtester for TORO BRAVO's LONG/SHORT/WAIT rules.

Signals use only completed candles. Orders are simulated at the next bar open.
The engine is research-only, permits one position at a time, and never sends
exchange orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

TIMEFRAME_MS = {"1d": 86_400_000, "4h": 14_400_000, "1h": 3_600_000}


@dataclass(frozen=True)
class BacktestConfig:
    starting_capital: float = 10_000.0
    risk_pct: float = 1.0
    fee_pct: float = 0.10
    slippage_bps: float = 5.0
    max_position_pct: float = 10.0
    max_holding_bars: int = 720

    def validate(self) -> None:
        if not np.isfinite(self.starting_capital) or self.starting_capital <= 0:
            raise ValueError("El capital inicial debe ser positivo.")
        if not 0.1 <= self.risk_pct <= 2.0:
            raise ValueError("El riesgo por operación debe estar entre 0.1% y 2%.")
        if not 0 <= self.fee_pct <= 1:
            raise ValueError("La comisión por lado debe estar entre 0% y 1%.")
        if not 0 <= self.slippage_bps <= 100:
            raise ValueError("El slippage debe estar entre 0 y 100 puntos base.")
        if not 0.1 <= self.max_position_pct <= 100:
            raise ValueError("La exposición máxima debe estar entre 0.1% y 100%.")
        if not 1 <= self.max_holding_bars <= 24 * 90:
            raise ValueError("La duración máxima debe estar entre 1 y 2160 velas.")


def _frame(candles: list[list[Any]], timeframe: str, minimum: int) -> pd.DataFrame:
    if len(candles) < minimum:
        raise ValueError(f"{timeframe}: se requieren al menos {minimum} velas.")
    frame = pd.DataFrame(
        candles,
        columns=["timestamp", "open", "high", "low", "close", "volume"],
    )
    for col in ("timestamp", "open", "high", "low", "close", "volume"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
    if len(frame) < minimum:
        raise ValueError(f"{timeframe}: datos insuficientes después de validación.")
    if (frame["timestamp"] < 0).any():
        raise ValueError(f"{timeframe}: timestamp inválido.")
    if (frame[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError(f"{timeframe}: precio no positivo.")
    if (frame["high"] < frame["low"]).any():
        raise ValueError(f"{timeframe}: high menor que low.")
    if (frame["volume"] < 0).any():
        raise ValueError(f"{timeframe}: volumen negativo.")
    frame = frame.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
    if len(frame) < minimum:
        raise ValueError(f"{timeframe}: no hay suficientes velas únicas.")
    frame = frame.reset_index(drop=True)
    frame["close_time"] = frame["timestamp"] + TIMEFRAME_MS[timeframe]
    return frame


def _with_indicators(frame: pd.DataFrame, trigger: bool) -> pd.DataFrame:
    out = frame.copy()
    close, high, low, volume = out["close"], out["high"], out["low"], out["volume"]
    out["ema20"] = close.ewm(span=20, adjust=False).mean()
    out["ema50"] = close.ewm(span=50, adjust=False).mean()
    out["ema200"] = close.ewm(span=200, adjust=False).mean()
    out["ema50_up"] = out["ema50"] > out["ema50"].shift(5)
    out["ema50_down"] = out["ema50"] < out["ema50"].shift(5)
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.where(loss.ne(0), 100.0)
    rsi = rsi.where(gain.ne(0), 0.0)
    out["rsi14"] = rsi.where(~(gain.eq(0) & loss.eq(0)), 50.0)

    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    out["macd_hist"] = macd - macd.ewm(span=9, adjust=False).mean()
    out["macd_hist_prev"] = out["macd_hist"].shift(1)
    previous_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - previous_close).abs(), (low - previous_close).abs()],
        axis=1,
    ).max(axis=1)
    out["atr14"] = tr.rolling(14).mean()
    out["relative_volume"] = volume / volume.shift(1).rolling(20).mean().replace(0, np.nan)

    if trigger:
        long_touch = low.shift(1) <= out["ema20"].shift(1) * 1.003
        short_touch = high.shift(1) >= out["ema20"].shift(1) * 0.997
        out["pullback_reclaimed"] = (
            long_touch.rolling(5, min_periods=1).max().fillna(0).astype(bool)
            & (close > out["ema20"])
        )
        out["pullback_rejected"] = (
            short_touch.rolling(5, min_periods=1).max().fillna(0).astype(bool)
            & (close < out["ema20"])
        )
        out["ema20_up"] = out["ema20"] > out["ema20"].shift(5)
        out["ema20_down"] = out["ema20"] < out["ema20"].shift(5)
        out["swing_low"] = low.rolling(11, min_periods=1).min()
        out["swing_high"] = high.rolling(11, min_periods=1).max()
    return out


def build_backtest_signal_frame(
    frames: dict[str, list[list[Any]]],
) -> pd.DataFrame:
    """Create time-aligned signal rows using only higher-timeframe bars closed by then."""
    daily = _with_indicators(_frame(frames["1d"], "1d", 220), trigger=False)
    four_hour = _with_indicators(_frame(frames["4h"], "4h", 220), trigger=False)
    hourly = _with_indicators(_frame(frames["1h"], "1h", 80), trigger=True)

    def regime(frame: pd.DataFrame) -> pd.DataFrame:
        bias = np.select(
            [
                (frame["close"] > frame["ema50"])
                & (frame["ema50"] > frame["ema200"])
                & frame["ema50_up"],
                (frame["close"] < frame["ema50"])
                & (frame["ema50"] < frame["ema200"])
                & frame["ema50_down"],
            ],
            ["BULLISH", "BEARISH"],
            default="NEUTRAL",
        )
        return pd.DataFrame({"close_time": frame["close_time"], "bias": bias})

    # merge_asof selects the last higher-timeframe candle whose close timestamp
    # is <= the hourly close timestamp. Future daily/4H candles cannot leak in.
    joined = pd.merge_asof(
        hourly.sort_values("close_time"),
        regime(daily).rename(columns={"bias": "daily_bias"}).sort_values("close_time"),
        on="close_time",
        direction="backward",
    )
    joined = pd.merge_asof(
        joined.sort_values("close_time"),
        regime(four_hour).rename(columns={"bias": "four_hour_bias"}).sort_values("close_time"),
        on="close_time",
        direction="backward",
    )
    joined["daily_bias"] = joined["daily_bias"].fillna("NEUTRAL")
    joined["four_hour_bias"] = joined["four_hour_bias"].fillna("NEUTRAL")

    long_checks = {
        "daily": joined["daily_bias"].eq("BULLISH"),
        "4h": joined["four_hour_bias"].eq("BULLISH"),
        "pullback": joined["pullback_reclaimed"] & joined["ema20_up"],
        "rsi": joined["rsi14"].between(45, 65, inclusive="both"),
        "macd": (joined["macd_hist"] > 0)
        & (joined["macd_hist"] > joined["macd_hist_prev"]),
        "volume": joined["relative_volume"] >= 1.20,
    }
    short_checks = {
        "daily": joined["daily_bias"].eq("BEARISH"),
        "4h": joined["four_hour_bias"].eq("BEARISH"),
        "pullback": joined["pullback_rejected"] & joined["ema20_down"],
        "rsi": joined["rsi14"].between(35, 55, inclusive="both"),
        "macd": (joined["macd_hist"] < 0)
        & (joined["macd_hist"] < joined["macd_hist_prev"]),
        "volume": joined["relative_volume"] >= 1.20,
    }
    long_mask = np.logical_and.reduce([value.fillna(False).to_numpy() for value in long_checks.values()])
    short_mask = np.logical_and.reduce([value.fillna(False).to_numpy() for value in short_checks.values()])
    joined["signal"] = np.select([long_mask, short_mask], ["LONG", "SHORT"], default="WAIT")
    long_count = sum(value.fillna(False).astype(int) for value in long_checks.values())
    short_count = sum(value.fillna(False).astype(int) for value in short_checks.values())
    joined["signal_quality"] = np.where(
        long_count >= short_count, long_count / 6 * 100, short_count / 6 * 100
    ).round(1)
    joined["atr14"] = joined["atr14"].replace([np.inf, -np.inf], np.nan)
    return joined


def _exit_fill(raw_price: float, side: str, slippage: float) -> float:
    return raw_price * (1 - slippage) if side == "LONG" else raw_price * (1 + slippage)


def _simulate_trade(
    signal_row: dict[str, Any],
    hourly_rows: list[dict[str, Any]],
    entry_index: int,
    equity: float,
    config: BacktestConfig,
) -> dict[str, Any] | None:
    """Simulate one trade. Stop wins any same-candle ambiguity over a target."""
    side = signal_row["signal"]
    if side not in {"LONG", "SHORT"} or entry_index >= len(hourly_rows):
        return None

    direction = 1.0 if side == "LONG" else -1.0
    slip = config.slippage_bps / 10_000.0
    fee = config.fee_pct / 100.0
    raw_entry = float(hourly_rows[entry_index]["open"])
    entry = raw_entry * (1 + slip) if side == "LONG" else raw_entry * (1 - slip)
    signal_close = float(signal_row["close"])
    atr = float(signal_row["atr14"])
    swing_low = float(signal_row["swing_low"])
    swing_high = float(signal_row["swing_high"])
    if not all(np.isfinite(x) for x in (entry, signal_close, atr, swing_low, swing_high)):
        return None
    if atr <= 0 or entry <= 0:
        return None

    if side == "LONG":
        signal_stop = min(signal_close - 1.5 * atr, swing_low - 0.1 * atr)
        risk_per_unit = signal_close - signal_stop
    else:
        signal_stop = max(signal_close + 1.5 * atr, swing_high + 0.1 * atr)
        risk_per_unit = signal_stop - signal_close
    if risk_per_unit <= 0:
        return None

    stop = entry - risk_per_unit if side == "LONG" else entry + risk_per_unit
    tp1 = entry + risk_per_unit if side == "LONG" else entry - risk_per_unit
    tp2 = entry + 2 * risk_per_unit if side == "LONG" else entry - 2 * risk_per_unit
    if stop <= 0 or tp2 <= 0:
        return None

    risk_budget = equity * config.risk_pct / 100.0
    notional_cap = equity * config.max_position_pct / 100.0
    estimated_cost_per_unit = entry * (2 * fee + 2 * slip)
    quantity = min(
        risk_budget / (risk_per_unit + estimated_cost_per_unit),
        notional_cap / entry,
    )
    if quantity <= 0 or not np.isfinite(quantity):
        return None

    entry_fee = quantity * entry * fee
    exit_fees = 0.0
    gross_pnl = 0.0
    remaining = quantity
    tp1_done = False
    exit_reason = "END_OF_DATA"
    exit_index = len(hourly_rows) - 1
    final_exit_price = float(hourly_rows[-1]["close"])

    def close_part(qty: float, raw_exit: float) -> float:
        nonlocal exit_fees, gross_pnl, remaining, final_exit_price
        fill = _exit_fill(raw_exit, side, slip)
        gross_pnl += qty * direction * (fill - entry)
        exit_fees += qty * fill * fee
        remaining -= qty
        final_exit_price = fill
        return fill

    last_index = min(len(hourly_rows) - 1, entry_index + config.max_holding_bars - 1)
    for index in range(entry_index, last_index + 1):
        bar = hourly_rows[index]
        open_, high, low, close = (
            float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"])
        )

        # Existing stop or breakeven stop always takes precedence over targets.
        if side == "LONG":
            if open_ <= stop:
                close_part(remaining, open_)
                exit_reason, exit_index = ("BREAKEVEN_GAP" if tp1_done else "STOP_GAP"), index
                break
            if low <= stop:
                close_part(remaining, stop)
                exit_reason, exit_index = ("BREAKEVEN" if tp1_done else "STOP"), index
                break
            if not tp1_done and high >= tp1:
                partial = remaining * 0.5
                close_part(partial, tp1)
                tp1_done = True
                stop = entry
                # If the same candle also crosses the newly moved stop, be conservative.
                if low <= entry:
                    close_part(remaining, entry)
                    exit_reason, exit_index = "BREAKEVEN_AFTER_TP1", index
                    break
                if high >= tp2:
                    close_part(remaining, tp2)
                    exit_reason, exit_index = "TP2", index
                    break
            elif tp1_done:
                if high >= tp2:
                    close_part(remaining, tp2)
                    exit_reason, exit_index = "TP2", index
                    break
        else:
            if open_ >= stop:
                close_part(remaining, open_)
                exit_reason, exit_index = ("BREAKEVEN_GAP" if tp1_done else "STOP_GAP"), index
                break
            if high >= stop:
                close_part(remaining, stop)
                exit_reason, exit_index = ("BREAKEVEN" if tp1_done else "STOP"), index
                break
            if not tp1_done and low <= tp1:
                partial = remaining * 0.5
                close_part(partial, tp1)
                tp1_done = True
                stop = entry
                if high >= entry:
                    close_part(remaining, entry)
                    exit_reason, exit_index = "BREAKEVEN_AFTER_TP1", index
                    break
                if low <= tp2:
                    close_part(remaining, tp2)
                    exit_reason, exit_index = "TP2", index
                    break
            elif tp1_done:
                if low <= tp2:
                    close_part(remaining, tp2)
                    exit_reason, exit_index = "TP2", index
                    break
        if index == last_index:
            close_part(remaining, close)
            exit_reason = "TIME_EXIT" if last_index < len(hourly_rows) - 1 else "END_OF_DATA"
            exit_index = index

    fees = entry_fee + exit_fees
    net_pnl = gross_pnl - fees
    initial_risk_amount = quantity * risk_per_unit
    entry_time = int(hourly_rows[entry_index]["timestamp"])
    exit_time = int(hourly_rows[exit_index]["timestamp"])
    signal_time = int(signal_row["timestamp"])
    return {
        "side": side,
        "signal_time": signal_time,
        "entry_time": entry_time,
        "exit_time": exit_time,
        "entry_price": round(entry, 8),
        "exit_price": round(final_exit_price, 8),
        "stop_loss": round(entry - risk_per_unit if side == "LONG" else entry + risk_per_unit, 8),
        "take_profit_1": round(tp1, 8),
        "take_profit_2": round(tp2, 8),
        "quantity": round(quantity, 10),
        "notional_value": round(quantity * entry, 4),
        "gross_pnl": round(gross_pnl, 4),
        "fees_paid": round(fees, 4),
        "net_pnl": round(net_pnl, 4),
        "risk_budget": round(risk_budget, 4),
        "r_multiple": round(net_pnl / initial_risk_amount, 4) if initial_risk_amount else 0.0,
        "return_on_notional_pct": round(net_pnl / (quantity * entry) * 100, 4),
        "exit_reason": exit_reason,
        "bars_held": exit_index - entry_index + 1,
        "tp1_reached": tp1_done,
    }


def _max_drawdown(equity_curve: list[float]) -> float:
    if not equity_curve:
        return 0.0
    high_water = equity_curve[0]
    worst = 0.0
    for value in equity_curve:
        high_water = max(high_water, value)
        if high_water > 0:
            worst = min(worst, (value / high_water - 1) * 100)
    return round(abs(worst), 4)


def run_crypto_backtest(
    symbol: str,
    frames: dict[str, list[list[Any]]],
    provider: str,
    pair: str,
    config: BacktestConfig | None = None,
    test_start_ms: int | None = None,
    test_end_ms: int | None = None,
) -> dict[str, Any]:
    config = config or BacktestConfig()
    config.validate()
    signal_frame = build_backtest_signal_frame(frames)
    hourly = _frame(frames["1h"], "1h", 80)
    # Use canonical, sorted hourly OHLCV in the execution simulator.
    hourly_rows = hourly[["timestamp", "open", "high", "low", "close", "volume"]].to_dict("records")
    signal_rows = signal_frame.to_dict("records")

    equity = config.starting_capital
    equity_curve = [equity]
    trades: list[dict[str, Any]] = []
    if test_start_ms is None:
        start_index = 0
    else:
        start_index = next(
            (i for i, row in enumerate(signal_rows) if int(row["timestamp"]) >= test_start_ms),
            len(signal_rows),
        )
    if test_end_ms is None:
        end_index = len(hourly_rows)
    else:
        end_index = next(
            (i for i, row in enumerate(hourly_rows) if int(row["timestamp"]) >= test_end_ms),
            len(hourly_rows),
        )
    if start_index >= end_index - 1:
        raise ValueError("No hay suficientes velas dentro del periodo de evaluación.")
    execution_rows = hourly_rows[:end_index]
    index = start_index
    while index < end_index - 1:
        row = signal_rows[index]
        if row["signal"] not in {"LONG", "SHORT"} or pd.isna(row["atr14"]):
            index += 1
            continue
        trade = _simulate_trade(row, execution_rows, index + 1, equity, config)
        if trade is None:
            index += 1
            continue
        equity_before = equity
        trade["equity_before"] = round(equity_before, 8)
        trade["equity_return_pct"] = round(trade["net_pnl"] / equity_before * 100, 8)
        trades.append(trade)
        equity = round(equity + trade["net_pnl"], 8)
        equity_curve.append(equity)
        index = max(index + 1, next(
            (
                j for j in range(index + 1, len(signal_rows))
                if int(signal_rows[j]["timestamp"]) > trade["exit_time"]
            ),
            len(signal_rows) - 1,
        ))

    pnls = [trade["net_pnl"] for trade in trades]
    wins = [value for value in pnls if value > 0]
    losses = [value for value in pnls if value < 0]
    gross_wins = sum(wins)
    gross_losses = abs(sum(losses))
    test_hourly_rows = hourly_rows[start_index:end_index]
    first_time = int(test_hourly_rows[0]["timestamp"])
    last_time = int(test_hourly_rows[-1]["timestamp"])
    elapsed_days = max(0.0, (last_time - first_time) / TIMEFRAME_MS["1d"])
    net_return = (equity / config.starting_capital - 1) * 100
    annualized = None
    if elapsed_days >= 30 and equity > 0:
        annualized = ((equity / config.starting_capital) ** (365.25 / elapsed_days) - 1) * 100

    return {
        "symbol": symbol.upper(),
        "market_pair": pair,
        "provider": provider,
        "execution_mode": "HISTORICAL_SIMULATION_ONLY",
        "period": {
            "start": datetime.fromtimestamp(first_time / 1000, timezone.utc).isoformat(),
            "end": datetime.fromtimestamp(last_time / 1000, timezone.utc).isoformat(),
            "calendar_days": round(elapsed_days, 2),
            "candles_1h": len(test_hourly_rows),
            "warmup_candles_excluded": start_index,
        },
        "assumptions": {
            "starting_capital": config.starting_capital,
            "risk_pct_per_trade": config.risk_pct,
            "fee_pct_per_side": config.fee_pct,
            "slippage_bps_per_side": config.slippage_bps,
            "max_position_pct": config.max_position_pct,
            "max_holding_bars": config.max_holding_bars,
            "one_position_at_a_time": True,
            "entry": "Next 1H candle open after a completed signal candle",
            "same_candle_ambiguity": "Stop takes precedence over targets",
            "tp1": "Close 50%; move remaining stop to entry",
            "tp2": "Close remaining 50% at 2R",
            "short_costs": "Borrow, funding, margin and liquidation costs are not modeled; SHORT results are research-only.",
            "data_policy": "Completed candles only; same provider for 1D, 4H and 1H.",
        },
        "metrics": {
            "trades": len(trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate_pct": round(len(wins) / len(trades) * 100, 2) if trades else 0.0,
            "net_pnl": round(sum(pnls), 4),
            "net_return_pct": round(net_return, 4),
            "annualized_return_pct": round(annualized, 4) if annualized is not None else None,
            "profit_factor": round(gross_wins / gross_losses, 4) if gross_losses else None,
            "expectancy_per_trade": round(float(np.mean(pnls)), 4) if trades else 0.0,
            "average_r_multiple": round(float(np.mean([t["r_multiple"] for t in trades])), 4) if trades else 0.0,
            "max_drawdown_realized_pct": _max_drawdown(equity_curve),
            "ending_equity": round(equity, 4),
            "buy_and_hold_return_pct": round(
                (float(test_hourly_rows[-1]["close"]) / float(test_hourly_rows[0]["open"]) - 1) * 100, 4
            ),
        },
        "trades": trades[-500:],
        "notice": (
            "Resultado histórico simulado, no pronóstico. No demuestra rentabilidad futura. "
            "No incorpora funding/borrow para SHORT ni latencia real de ejecución."
        ),
    }
