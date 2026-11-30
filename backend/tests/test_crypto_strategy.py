from datetime import datetime, timezone

import pytest

from app import crypto_strategy as strategy


def metrics(
    close=110,
    ema20=108,
    ema50=105,
    ema200=100,
    ema50_slope_up=True,
    ema20_slope_up=True,
    ema20_slope_down=False,
    rsi14=55,
    macd_hist=1.5,
    macd_hist_previous=1.0,
    atr14=2,
    relative_volume=1.5,
    pullback_reclaimed=True,
    pullback_rejected=False,
    swing_low=107,
    swing_high=112,
):
    return strategy.FrameMetrics(
        close=close, ema20=ema20, ema50=ema50, ema200=ema200,
        ema50_slope_up=ema50_slope_up,
        ema50_slope_down=not ema50_slope_up,
        ema20_slope_up=ema20_slope_up,
        ema20_slope_down=ema20_slope_down,
        rsi14=rsi14, macd_hist=macd_hist,
        macd_hist_previous=macd_hist_previous, atr14=atr14,
        relative_volume=relative_volume,
        pullback_reclaimed=pullback_reclaimed,
        pullback_rejected=pullback_rejected,
        swing_low=swing_low, swing_high=swing_high,
        candle_timestamp=1_900_000_000_000,
    )


def use_metrics(monkeypatch, daily, four_hour, hourly):
    results = iter([daily, four_hour, hourly])
    monkeypatch.setattr(strategy, "_indicators", lambda *args, **kwargs: next(results))


def dummy_frames():
    return {"1d": [[0]], "4h": [[0]], "1h": [[0]]}


def test_long_signal_has_entry_stop_targets_and_position_size(monkeypatch):
    use_metrics(monkeypatch, metrics(), metrics(), metrics())
    result = strategy.evaluate_crypto_signal(
        "BTC-USD", dummy_frames(), "TestExchange", "BTC/USDT",
        capital=10_000, risk_pct=1,
    )
    assert result["signal"] == "LONG"
    assert result["signal_quality"] == 100
    assert result["entry_price"] == 110
    assert result["stop_loss"] < result["entry_price"]
    assert result["take_profit_1"] > result["entry_price"]
    assert result["take_profit_2"] > result["take_profit_1"]
    assert result["risk_reward_tp1"] == 1
    assert result["risk_reward_tp2"] == 2
    assert result["estimated_risk"] <= result["risk_budget"]
    assert result["execution_mode"] == "ANALYTICAL_ONLY"
    assert result["short_execution_supported"] is False


def test_short_signal_is_analytical_and_levels_are_inverted(monkeypatch):
    bearish = metrics(
        close=90, ema20=92, ema50=95, ema200=100,
        ema50_slope_up=False, ema20_slope_up=False, ema20_slope_down=True,
        rsi14=45, macd_hist=-1.5, macd_hist_previous=-1.0,
        pullback_reclaimed=False, pullback_rejected=True,
        swing_low=88, swing_high=93,
    )
    use_metrics(monkeypatch, bearish, bearish, bearish)
    result = strategy.evaluate_crypto_signal(
        "BTC-USD", dummy_frames(), "TestExchange", "BTC/USDT",
        capital=10_000, risk_pct=0.5,
    )
    assert result["signal"] == "SHORT"
    assert result["entry_price"] == 90
    assert result["stop_loss"] > result["entry_price"]
    assert result["take_profit_1"] < result["entry_price"]
    assert result["take_profit_2"] < result["take_profit_1"]
    assert "derivados/margen" in result["note"]


def test_wait_when_daily_and_four_hour_regimes_conflict(monkeypatch):
    bearish = metrics(
        close=90, ema20=92, ema50=95, ema200=100,
        ema50_slope_up=False, ema20_slope_up=False, ema20_slope_down=True,
        rsi14=45, macd_hist=-1.5, macd_hist_previous=-1.0,
        pullback_reclaimed=False, pullback_rejected=True,
        swing_low=88, swing_high=93,
    )
    use_metrics(monkeypatch, metrics(), bearish, metrics())
    result = strategy.evaluate_crypto_signal(
        "BTC-USD", dummy_frames(), "TestExchange", "BTC/USDT"
    )
    assert result["signal"] == "WAIT"
    assert "entry_price" not in result
    assert result["blockers"]


def test_signal_rejects_invalid_risk_parameters(monkeypatch):
    use_metrics(monkeypatch, metrics(), metrics(), metrics())
    with pytest.raises(ValueError, match="entre 0.1% y 2.0%"):
        strategy.evaluate_crypto_signal(
            "BTC-USD", dummy_frames(), "TestExchange", "BTC/USDT",
            risk_pct=3,
        )


def test_level_sizing_respects_max_notional_and_risk_budget():
    result = strategy._levels("LONG", 100, 2, 98, 103, 10_000, 1)
    assert result["notional_value"] <= 1_000
    assert result["estimated_risk"] <= result["risk_budget"]


def test_indicators_reject_insufficient_hourly_candles():
    candles = [[i * 3_600_000, 100, 101, 99, 100, 1000] for i in range(40)]
    with pytest.raises(ValueError, match="80 velas"):
        strategy._indicators(candles, "1H", True)
