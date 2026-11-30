"""Shared test isolation for process-local market state."""
import pytest

from app import main
from app.market_data import clear_snapshot_cache, clear_fundamentals_cache
from app.market_observability import registry
from app.market_usage import traffic


@pytest.fixture(autouse=True)
def isolate_market_state(monkeypatch):
    clear_snapshot_cache()
    clear_fundamentals_cache()
    registry.reset()
    traffic.reset()
    main.clear_scan_rate_limits()
    monkeypatch.setattr(main, "SCAN_MIN_INTERVAL_SECONDS", 0.0)
    yield
    clear_snapshot_cache()
    clear_fundamentals_cache()
    registry.reset()
    traffic.reset()
    main.clear_scan_rate_limits()
