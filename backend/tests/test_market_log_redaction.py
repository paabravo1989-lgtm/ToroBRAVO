import io
import json
import logging

from app.market_observability import logger as market_logger, record_provider_event


def test_structured_market_log_redacts_keys_tokens_auth_and_url_credentials():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    market_logger.addHandler(handler)
    try:
        record_provider_event(
            provider="Yahoo Finance",
            symbol="AAPL",
            latency_ms=123.4,
            success=False,
            error=(
                "GET https://url-user:url-password@provider.example/quote"
                "?token=query-token&api_key=query-key "
                "api_key=assignment-key Authorization: Bearer authorization-token "
                "Cookie: session=cookie-token"
            ),
            http_status=403,
        )
    finally:
        market_logger.removeHandler(handler)

    raw_log = stream.getvalue()
    event = json.loads(raw_log)

    secrets = (
        "url-user",
        "url-password",
        "query-token",
        "query-key",
        "assignment-key",
        "authorization-token",
        "cookie-token",
    )
    for secret in secrets:
        assert secret not in raw_log

    assert "[REDACTED]" in event["error"]
    assert event["http_status"] == 403
    assert set(event) == {
        "event",
        "timestamp",
        "provider",
        "symbol",
        "latency_ms",
        "in_flight_queries",
        "orphaned_queries",
        "success",
        "cache_hit",
        "http_status",
        "error",
        "data_timestamp",
    }


def test_provider_registry_does_not_keep_raw_secret_in_health_snapshot():
    record_provider_event(
        provider="Binance",
        symbol="BTC/USDT",
        latency_ms=7,
        success=False,
        error="Authorization: Bearer private-token api_key=private-key",
        http_status=403,
    )

    from app.market_observability import market_health

    provider = market_health()["providers"]["Binance"]
    assert "private-token" not in provider["last_error"]
    assert "private-key" not in provider["last_error"]
    assert "[REDACTED]" in provider["last_error"]
