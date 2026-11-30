"""Shared test isolation for process-local market caches."""
import pytest

from app.market_data import clear_snapshot_cache


@pytest.fixture(autouse=True)
def isolate_market_snapshot_cache():
    clear_snapshot_cache()
    yield
    clear_snapshot_cache()
