from datetime import datetime, timezone
from app.models import MarketSnapshot, AssetClass, Horizon
from app.scoring import score_snapshot

def snap(**kw):
    base=dict(symbol="TEST",name="Test",asset_class=AssetClass.US_EQUITY,exchange="NASDAQ",
      currency="USD",price=100,ema20=101,ema50=99,sma200=90,rsi14=58,
      relative_volume=1.2,atr_pct=2,provider="test",as_of=datetime.now(timezone.utc),is_demo=False)
    base.update(kw); return MarketSnapshot(**base)
def test_score_bounded_and_coverage():
    r=score_snapshot(snap(),Horizon.MEDIUM)
    assert 0<=r.score<=100 and r.coverage==35 and r.decision=="NO_OPERAR"
def test_no_data_blocks():
    r=score_snapshot(snap(ema20=None,ema50=None,sma200=None,rsi14=None,relative_volume=None,atr_pct=None),Horizon.LONG)
    assert r.decision=="NO_OPERAR"
def test_demo_blocks():
    r=score_snapshot(snap(is_demo=True),Horizon.SWING)
    assert r.decision=="NO_OPERAR"
def test_high_volatility_blocks_swing():
    r=score_snapshot(snap(atr_pct=10),Horizon.SWING)
    assert r.decision=="NO_OPERAR"
