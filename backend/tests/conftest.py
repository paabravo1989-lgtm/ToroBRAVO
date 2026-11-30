"""Shared test isolation for process-local market caches."""
import pytest

from app.market_data import clear_snapshot_cache
from app.market_observability import query_tracker, registry


@pytest.fixture(autouse=True)
def isolate_market_snapshot_cache():
    clear_snapshot_cache()
    query_tracker.reset()
    registry.reset()
    yield
    clear_snapshot_cache()
    query_tracker.reset()
    registry.reset()
