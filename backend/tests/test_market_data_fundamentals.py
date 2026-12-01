from app.market_data import _extract_fundamental_ratios
from app.models import AssetClass, MarketSnapshot


def test_yahoo_roa_and_roic_are_mapped_to_distinct_fields():
    ratios = _extract_fundamental_ratios({
        "returnOnEquity": 1.42,
        "returnOnAssets": 0.25,
        "returnOnInvestedCapital": 0.18,
        "revenueGrowth": 0.117,
    })

    assert ratios == {
        "revenue_growth": 0.117,
        "roe": 1.42,
        "roa": 0.25,
        "roic": 0.18,
    }


def test_missing_yahoo_roic_remains_none_and_does_not_use_roa():
    ratios = _extract_fundamental_ratios({
        "returnOnAssets": 0.25868,
        "returnOnInvestedCapital": None,
    })

    assert ratios["roa"] == 0.25868
    assert ratios["roic"] is None


def test_market_snapshot_exposes_roa_separately_from_roic():
    snapshot = MarketSnapshot(
        symbol="TEST",
        name="Test",
        asset_class=AssetClass.US_EQUITY,
        exchange="NASDAQ",
        currency="USD",
        price=100,
        roa=0.25,
        roic=None,
    )

    assert snapshot.roa == 0.25
    assert snapshot.roic is None
