from app.crypto_market import TIMEFRAME_MS, fetch_crypto_history


class HistoryExchange:
    def __init__(self, rows_by_timeframe):
        self.rows_by_timeframe = rows_by_timeframe
        self.closed = False

    def fetch_ohlcv(self, symbol, timeframe, since, limit):
        assert symbol == "BTC/USDT"
        return [row for row in self.rows_by_timeframe[timeframe] if row[0] >= since][:limit]

    def close(self):
        self.closed = True


def test_paginated_history_returns_same_provider_for_all_timeframes():
    now_ms = 2_000_000_000_000
    days = 180
    rows = {}
    for timeframe, duration in TIMEFRAME_MS.items():
        total_days = days + 220  # EMA200 warm-up plus requested evaluation window
        first = (now_ms - total_days * TIMEFRAME_MS["1d"])
        first = first - (first % duration)
        last_closed_open = now_ms - (now_ms % duration) - duration
        rows[timeframe] = [
            [ts, 100, 102, 99, 101, 1000]
            for ts in range(first, last_closed_open + 1, duration)
        ]

    exchange = HistoryExchange(rows)
    frames, provider, pair, coverage = fetch_crypto_history(
        "BTC-USD",
        days=days,
        exchange_factories=[("TestExchange", lambda: exchange)],
        now_ms=now_ms,
        limit=300,
    )
    assert provider == "TestExchange"
    assert pair == "BTC/USDT"
    assert set(frames) == {"1d", "4h", "1h"}
    assert all(coverage[key] >= 90 for key in coverage)
    assert all(len(frames[key]) >= 0.9 * (days + 220) * (TIMEFRAME_MS["1d"] / TIMEFRAME_MS[key]) for key in frames)
    assert exchange.closed


def test_history_rejects_period_outside_supported_range():
    import pytest
    with pytest.raises(ValueError, match="entre 180 y 1095"):
        fetch_crypto_history("BTC-USD", days=30, exchange_factories=[])
