from fastapi.testclient import TestClient

from app import main


def test_backtest_endpoint_passes_parameters_and_returns_simulation(monkeypatch):
    frames = {"1d": [], "4h": [], "1h": []}
    monkeypatch.setattr(
        main,
        "fetch_crypto_history",
        lambda symbol, days: (frames, "MockExchange", "BTC/USDT", {"1d": 100, "4h": 100, "1h": 100}),
    )
    monkeypatch.setattr(
        main,
        "run_crypto_backtest",
        lambda symbol, data, provider, pair, config, **kwargs: {
            "symbol": symbol,
            "provider": provider,
            "execution_mode": "HISTORICAL_SIMULATION_ONLY",
            "metrics": {"trades": 0, "net_return_pct": 0},
        },
    )

    response = TestClient(main.app).get(
        "/crypto/backtest/BTC-USD?days=365&capital=12000&risk_pct=0.5&fee_pct=0.12&slippage_bps=8"
    )
    assert response.status_code == 200
    assert response.json()["execution_mode"] == "HISTORICAL_SIMULATION_ONLY"
    assert response.json()["requested_days"] == 365
    assert response.json()["data_coverage_pct"]["1d"] == 100


def test_backtest_endpoint_rejects_period_over_limit():
    response = TestClient(main.app).get("/crypto/backtest/BTC-USD?days=1500")
    assert response.status_code == 422
