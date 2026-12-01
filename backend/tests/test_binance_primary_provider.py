from types import SimpleNamespace

from app import crypto_market, market_data
from app.crypto_market import BINANCE_PUBLIC_API_URL, TIMEFRAME_MS, crypto_provider_status


def test_binance_is_explicit_first_provider_and_public_only(monkeypatch):
    captured = {}
    fake_exchange = SimpleNamespace(
        urls={"api": {"public": "https://old.example/api/v3", "private": "https://private.example/api/v3"}},
        apiKey="must-be-cleared",
        secret="must-be-cleared",
    )

    def fake_binance(config):
        captured.update(config)
        return fake_exchange

    monkeypatch.setattr(crypto_market.ccxt, "binance", fake_binance)
    factories = crypto_market._exchange_factories()

    assert [name for name, _ in factories] == ["Binance", "OKX", "Bybit"]
    exchange = factories[0][1]()
    assert exchange.urls["api"]["public"] == BINANCE_PUBLIC_API_URL
    assert exchange.apiKey is None
    assert exchange.secret is None
    assert captured["enableRateLimit"] is True
    assert captured["timeout"] == crypto_market.CCXT_REQUEST_TIMEOUT_MS
    assert captured["timeout"] == 2500
    assert captured["options"]["defaultType"] == "spot"


def test_crypto_provider_status_discloses_read_only_policy():
    status = crypto_provider_status()
    assert status["primary_provider"] == "Binance"
    assert status["primary_market"] == "Spot"
    assert status["fallback_providers"] == ["OKX", "Bybit"]
    assert status["authentication_required"] is False
    assert status["api_key_configured"] is False
    assert status["private_account_access"] is False
    assert status["order_execution_enabled"] is False


def test_crypto_scanner_snapshot_uses_primary_binance_frames(monkeypatch):
    now_ms = 2_000_000_000_000
    daily = []
    for i in range(260):
        close = 100 + i * 0.15 + (i % 5) * 0.02
        daily.append([
            now_ms - (260 - i) * TIMEFRAME_MS["1d"],
            close - 0.1,
            close + 0.5,
            close - 0.5,
            close,
            1000 + i * 2,
        ])
    frames = {"1d": daily, "4h": [], "1h": []}
    monkeypatch.setattr(
        market_data,
        "fetch_crypto_frames",
        lambda symbol: (frames, "Binance", "BTC/USDT"),
    )

    snapshot = market_data.fetch_snapshot("BTC-USD")

    assert snapshot.symbol == "BTC-USD"
    assert snapshot.currency == "USDT"
    assert snapshot.exchange == "Binance Spot"
    assert snapshot.provider == "Binance Spot public API"
    assert snapshot.sma200 is not None
    assert snapshot.ema20 is not None
    assert snapshot.ema50 is not None
    assert snapshot.rsi14 is not None
    assert snapshot.relative_volume is not None
    assert snapshot.atr_pct is not None
    assert snapshot.is_demo is False


def test_crypto_scanner_discloses_provider_fallback(monkeypatch):
    daily = []
    now_ms = 2_000_000_000_000
    for i in range(260):
        close = 100 + i * 0.1
        daily.append([
            now_ms - (260 - i) * TIMEFRAME_MS["1d"],
            close - 0.1,
            close + 0.4,
            close - 0.4,
            close,
            1000 + i,
        ])
    monkeypatch.setattr(
        market_data,
        "fetch_crypto_frames",
        lambda symbol: ({"1d": daily, "4h": [], "1h": []}, "OKX", "BTC/USDT"),
    )

    snapshot = market_data.fetch_snapshot("BTC-USD")

    assert snapshot.provider == "OKX Spot fallback (Binance unavailable)"
    assert snapshot.exchange == "OKX Spot"
