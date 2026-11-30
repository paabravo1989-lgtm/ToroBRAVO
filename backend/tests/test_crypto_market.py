from app.crypto_market import (
    TIMEFRAME_MS,
    closed_ohlcv,
    fetch_crypto_frames,
    normalize_crypto_pair,
)


def candle_rows(timeframe, now_ms, count=300):
    duration = TIMEFRAME_MS[timeframe]
    start = now_ms - (count + 2) * duration
    return [
        [start + i * duration, 100, 102, 99, 101, 1000]
        for i in range(count)
    ]


class FakeExchange:
    def __init__(self, now_ms, fail_timeframe=None):
        self.now_ms = now_ms
        self.fail_timeframe = fail_timeframe
        self.closed = False
        self.requested_limits = []

    def fetch_ohlcv(self, symbol, timeframe, limit):
        assert symbol == "BTC/USDT"
        self.requested_limits.append((timeframe, limit))
        if timeframe == self.fail_timeframe:
            raise RuntimeError("simulated provider outage")
        return candle_rows(timeframe, self.now_ms, limit)

    def close(self):
        self.closed = True


def test_normalize_crypto_symbol_aliases():
    assert normalize_crypto_pair("BTC-USD") == "BTC/USDT"
    assert normalize_crypto_pair("ETH") == "ETH/USDT"
    assert normalize_crypto_pair("SOL/USDT") == "SOL/USDT"


def test_reject_unknown_crypto_symbol():
    import pytest
    with pytest.raises(ValueError, match="Símbolo no soportado"):
        normalize_crypto_pair("DOGE-USD")


def test_closed_ohlcv_discards_forming_candle_and_deduplicates():
    now = 2_000_000_000
    duration = TIMEFRAME_MS["1h"]
    rows = [
        [now - 2 * duration, 100, 102, 99, 101, 1000],
        [now - duration, 101, 103, 100, 102, 1100],
        [now - duration, 101, 104, 100, 103, 1200],
        [now, 103, 105, 102, 104, 1300],
    ]
    cleaned = closed_ohlcv(rows, "1h", now_ms=now)
    assert len(cleaned) == 2
    assert cleaned[-1][4] == 103


def test_provider_fallback_uses_one_exchange_for_all_frames():
    now = 2_000_000_000
    first = FakeExchange(now, fail_timeframe="4h")
    second = FakeExchange(now)
    factories = [
        ("Primary", lambda: first),
        ("Backup", lambda: second),
    ]
    frames, provider, pair = fetch_crypto_frames(
        "BTC-USD", exchange_factories=factories, now_ms=now
    )
    assert provider == "Backup"
    assert pair == "BTC/USDT"
    assert set(frames) == {"1d", "4h", "1h"}
    assert {key: len(rows) for key, rows in frames.items()} == {"1d": 220, "4h": 220, "1h": 80}
    assert first.requested_limits == [("1d", 220), ("4h", 220)]
    assert second.requested_limits == [("1d", 220), ("4h", 220), ("1h", 80)]
    assert first.closed and second.closed


def test_provider_failure_does_not_return_partial_frames():
    import pytest
    now = 2_000_000_000
    fake = FakeExchange(now, fail_timeframe="1h")
    with pytest.raises(RuntimeError, match="No se pudieron obtener"):
        fetch_crypto_frames(
            "BTC-USD",
            exchange_factories=[("OnlyProvider", lambda: fake)],
            now_ms=now,
        )
