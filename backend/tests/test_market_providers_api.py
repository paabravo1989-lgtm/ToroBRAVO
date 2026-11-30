from fastapi.testclient import TestClient

from app.main import app, health, market_providers


def test_market_provider_endpoint_declares_binance_public_primary():
    result = market_providers()
    crypto = result["crypto"]
    assert crypto["primary_provider"] == "Binance"
    assert crypto["primary_rest_base_url"] == "https://data-api.binance.vision/api/v3"
    assert crypto["fallback_providers"] == ["OKX", "Bybit"]
    assert crypto["authentication_required"] is False
    assert crypto["private_account_access"] is False
    assert crypto["order_execution_enabled"] is False
    assert result["equities_etfs_mexico"]["primary_provider"] == "Yahoo Finance via yfinance"


def test_health_discloses_binance_crypto_provider():
    response = health()
    assert response["crypto_market_primary_provider"] == "Binance"
    assert response["crypto_market_authentication_required"] is False


def test_market_providers_is_publicly_readable():
    response = TestClient(app).get("/market/providers")
    assert response.status_code == 200
    assert response.json()["crypto"]["primary_provider"] == "Binance"
