import pytest

from app.indicators import analyze_ohlcv, ema, macd, rsi


def test_ema_constant_series_is_constant():
    assert ema([10.0] * 30, 9) == pytest.approx(10.0)


def test_rsi_rising_series_is_100():
    values = [float(index) for index in range(1, 20)]
    assert rsi(values, 14) == pytest.approx(100.0)


def test_macd_returns_line_signal_and_histogram():
    values = [100.0 + index for index in range(50)]
    result = macd(values)
    assert set(result) == {"line", "signal", "histogram"}
    assert result["histogram"] == pytest.approx(result["line"] - result["signal"])


def test_analysis_rejects_insufficient_candles():
    candles = [[index, 1, 1, 1, 1, 1] for index in range(100)]
    with pytest.raises(ValueError, match="220 candles"):
        analyze_ohlcv(candles)


def test_analysis_score_is_bounded_and_explained():
    candles = []
    for index in range(250):
        close = 100.0 + index * 0.25
        candles.append([index, close, close + 1, close - 1, close, 1000 + index])
    result = analyze_ohlcv(candles)
    assert 0 <= result["score"] <= 100
    assert result["score_type"] == "heuristic_0_100_not_probability"
    assert set(result["score_breakdown"]) == {"trend", "momentum", "volume", "maximum"}
