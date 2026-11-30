from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import main
from app.crypto_validation import run_crypto_walk_forward, run_trade_monte_carlo


DAY = 86_400_000
HOUR = 3_600_000


def synthetic_frames(days=230):
    daily, four_hour, hourly = [], [], []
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


def sample_trades(count=25):
    returns = [0.8, -0.5, 0.3, -0.2, 0.6] * (count // 5)
    returns += [0.8, -0.5, 0.3, -0.2, 0.6][: count % 5]
    return [{"equity_return_pct": value} for value in returns]


def test_monte_carlo_is_deterministic_and_reports_distribution():
    trades = sample_trades(25)
    first = run_trade_monte_carlo(trades, 10_000, simulations=100, block_size=3, seed=7)
    second = run_trade_monte_carlo(trades, 10_000, simulations=100, block_size=3, seed=7)
    assert first == second
    assert first["status"] == "OK"
    assert first["sample_size"] == 25
    assert first["simulations"] == 100
    assert first["ending_equity_percentiles"]["p05"] <= first["ending_equity_percentiles"]["p50"]
    assert first["ending_equity_percentiles"]["p50"] <= first["ending_equity_percentiles"]["p95"]


def test_monte_carlo_refuses_small_trade_samples():
    result = run_trade_monte_carlo(sample_trades(19), 10_000, simulations=100)
    assert result["status"] == "INSUFFICIENT_SAMPLE"
    assert result["simulations"] == 0
    assert result["minimum_sample_size"] == 20


def test_monte_carlo_rejects_impossible_trade_return():
    with pytest.raises(ValueError, match="menor o igual a -100"):
        run_trade_monte_carlo([{"equity_return_pct": -100}], 10_000, simulations=100)


def test_walk_forward_uses_frozen_rules_and_non_overlapping_oos_windows():
    frames = synthetic_frames()
    result = run_crypto_walk_forward(
        "BTC-USD",
        frames,
        "TestExchange",
        "BTC/USDT",
        evaluation_start_ms=0,
        evaluation_end_ms=220 * DAY,
        initial_window_days=180,
        test_window_days=30,
        monte_carlo_simulations=100,
    )
    wf = result["out_of_sample"]
    assert result["methodology"]["rules_frozen"] is True
    assert result["methodology"]["initial_window_role"].startswith("Reference only")
    assert wf["fold_count"] == 1
    assert wf["tested_days"] == 30
    assert wf["unallocated_tail_days"] == 10
    first = datetime.fromisoformat(wf["folds"][0]["test_start"])
    first_end = datetime.fromisoformat(wf["folds"][0]["test_end"])
    assert (first_end - first).days == 30
    assert result["monte_carlo"]["status"] == "INSUFFICIENT_SAMPLE"


def test_walk_forward_requires_at_least_one_complete_test_window():
    frames = synthetic_frames()
    with pytest.raises(ValueError, match="no alcanza"):
        run_crypto_walk_forward(
            "BTC-USD",
            frames,
            "TestExchange",
            "BTC/USDT",
            evaluation_start_ms=0,
            evaluation_end_ms=200 * DAY,
            initial_window_days=180,
            test_window_days=30,
        )


def test_validation_endpoint_returns_read_only_walk_forward(monkeypatch):
    frames = synthetic_frames()
    monkeypatch.setattr(
        main,
        "fetch_crypto_history",
        lambda symbol, days: (
            frames, "MockExchange", "BTC/USDT",
            {"1d": 99.8, "4h": 99.9, "1h": 99.9},
        ),
    )
    monkeypatch.setattr(
        main,
        "run_crypto_walk_forward",
        lambda **kwargs: {
            "symbol": kwargs["symbol"],
            "execution_mode": "WALK_FORWARD_RESEARCH_ONLY",
            "out_of_sample": {"fold_count": 2},
            "monte_carlo": {"status": "INSUFFICIENT_SAMPLE"},
        },
    )
    response = TestClient(main.app).get(
        "/crypto/validation/BTC-USD?days=1095&initial_window_days=365&test_window_days=90"
    )
    assert response.status_code == 200
    assert response.json()["execution_mode"] == "WALK_FORWARD_RESEARCH_ONLY"
    assert response.json()["out_of_sample"]["fold_count"] == 2
    assert response.json()["data_coverage_pct"]["1h"] == 99.9


def test_validation_endpoint_rejects_short_history():
    response = TestClient(main.app).get("/crypto/validation/BTC-USD?days=365")
    assert response.status_code == 422
