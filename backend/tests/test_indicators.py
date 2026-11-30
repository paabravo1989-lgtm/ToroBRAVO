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


def test_analysis_score_is_normalized_and_explained():
    candles = []
    for index in range(250):
        close = 100.0 + index * 0.25
        candles.append([index, close, close + 1, close - 1, close, 1000 + index])
    result = analyze_ohlcv(candles)
    breakdown = result["score_breakdown"]
    assert 0 <= result["score"] <= 100
    assert result["score"] == round(breakdown["raw_score"] / breakdown["raw_maximum"] * 100)
    assert breakdown["raw_score"] <= breakdown["raw_maximum"] == 80
    assert sum(breakdown[key] for key in ("trend", "momentum", "volume")) == breakdown["raw_score"]
    assert result["score_type"] == "heuristic_0_100_not_probability"
