import copy

import pandas as pd
import pytest

from app.crypto_backtesting import (
    BacktestConfig,
    _simulate_trade,
    build_backtest_signal_frame,
    run_crypto_backtest,
)


DAY = 86_400_000
HOUR = 3_600_000


def synthetic_frames(days=230):
    daily, four_hour, hourly = [], [], []
    # Deterministic ascending close series; no network or exchange fixtures.
    for i in range(days):
        close = 100 + i * 0.08
        daily.append([i * DAY, close - 0.1, close + 0.7, close - 0.7, close, 1000 + i])
    for i in range(days * 6):
        close = 100 + (i / 6) * 0.08
        four_hour.append([i * 4 * HOUR, close - 0.1, close + 0.5, close - 0.5, close, 200 + i % 7])
    for i in range(days * 24):
        close = 100 + (i / 24) * 0.08
        hourly.append([i * HOUR, close - 0.04, close + 0.2, close - 0.2, close, 50 + i % 13])
    return {"1d": daily, "4h": four_hour, "1h": hourly}


def sample_signal():
    return {
        "signal": "LONG",
        "timestamp": 100 * HOUR,
        "close": 100.0,
        "atr14": 1.0,
        "swing_low": 99.0,
        "swing_high": 101.0,
    }


def rows_for_path(bars):
    return [
        {"timestamp": (100 + i) * HOUR, "open": o, "high": h, "low": l, "close": c, "volume": 1}
        for i, (o, h, l, c) in enumerate(bars)
    ]


def test_higher_timeframe_alignment_has_no_lookahead():
    frames = synthetic_frames()
    baseline = build_backtest_signal_frame(frames)
    cutoff = 220 * DAY
    changed = copy.deepcopy(frames)
    for timeframe, rows in changed.items():
        for row in rows:
            if row[0] >= cutoff:
                row[1] *= 1.7
                row[2] *= 1.7
                row[3] *= 1.7
                row[4] *= 1.7
                row[5] *= 3
    altered = build_backtest_signal_frame(changed)
    left = baseline[baseline["close_time"] <= cutoff].reset_index(drop=True)
    right = altered[altered["close_time"] <= cutoff].reset_index(drop=True)
    pd.testing.assert_series_equal(left["daily_bias"], right["daily_bias"])
    pd.testing.assert_series_equal(left["four_hour_bias"], right["four_hour_bias"])
    pd.testing.assert_series_equal(left["signal"], right["signal"])


def test_stop_precedes_target_when_both_touched_same_candle():
    bars = rows_for_path([
        (100, 100.5, 99.5, 100),
        (100, 102, 98, 100.5),  # both stop and TP1 are crossed
        (100, 100, 100, 100),
    ])
    trade = _simulate_trade(
        sample_signal(), bars, 1, 10_000, BacktestConfig(fee_pct=0, slippage_bps=0)
    )
    assert trade["exit_reason"] == "STOP"
    assert trade["tp1_reached"] is False
    assert trade["net_pnl"] < 0


def test_tp1_closes_half_and_remaining_exits_at_breakeven():
    bars = rows_for_path([
        (100, 100.5, 99.5, 100),
        (100, 102, 100.2, 101.7),  # TP1, no breakeven touched in same candle
        (101.5, 102, 100, 101),  # next candle crosses moved stop at entry
    ])
    trade = _simulate_trade(
        sample_signal(), bars, 1, 10_000, BacktestConfig(fee_pct=0, slippage_bps=0)
    )
    assert trade["tp1_reached"] is True
    assert trade["exit_reason"] == "BREAKEVEN"
    assert trade["net_pnl"] > 0


def test_fees_and_slippage_reduce_trade_pnl():
    bars = rows_for_path([
        (100, 100.5, 99.5, 100),
        (100, 102, 100.2, 101.7),
        (101.8, 104, 101.1, 103.5),  # TP2
    ])
    free = _simulate_trade(
        sample_signal(), bars, 1, 10_000, BacktestConfig(fee_pct=0, slippage_bps=0)
    )
    costs = _simulate_trade(
        sample_signal(), bars, 1, 10_000, BacktestConfig(fee_pct=0.1, slippage_bps=10)
    )
    assert costs["fees_paid"] > free["fees_paid"]
    assert costs["net_pnl"] < free["net_pnl"]


def test_trade_enters_at_next_candle_open_and_respects_notional_cap():
    bars = rows_for_path([
        (100, 100.5, 99.5, 100),
        (101, 102, 100.5, 101.5),
        (102, 103, 101, 102),
    ])
    trade = _simulate_trade(
        sample_signal(), bars, 1, 10_000, BacktestConfig(fee_pct=0, slippage_bps=0)
    )
    assert trade["entry_price"] == 101
    assert trade["notional_value"] <= 1000


def test_backtest_is_read_only_and_has_summary_metrics():
    frames = synthetic_frames()
    result = run_crypto_backtest("BTC-USD", frames, "Test", "BTC/USDT")
    assert result["execution_mode"] == "HISTORICAL_SIMULATION_ONLY"
    assert "profit_factor" in result["metrics"]
    assert "max_drawdown_realized_pct" in result["metrics"]
    assert result["assumptions"]["one_position_at_a_time"] is True



def test_ema_warmup_is_excluded_from_evaluation_period():
    frames = synthetic_frames(days=230)
    result = run_crypto_backtest(
        "BTC-USD",
        frames,
        "Test",
        "BTC/USDT",
        test_start_ms=220 * DAY,
    )
    assert result["period"]["calendar_days"] <= 10.1
    assert result["period"]["warmup_candles_excluded"] == 220 * 24
    assert result["period"]["candles_1h"] <= 10 * 24 + 1
