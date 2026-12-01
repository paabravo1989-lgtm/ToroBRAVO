from enum import Enum
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from typing import Optional

class AssetClass(str, Enum):
    US_EQUITY = "US_EQUITY"
    ETF = "ETF"
    MX_EQUITY = "MX_EQUITY"
    CRYPTO = "CRYPTO"

class Horizon(str, Enum):
    SWING = "SWING"
    MEDIUM = "MEDIUM"
    LONG = "LONG"

class Instrument(BaseModel):
    symbol: str
    name: str
    asset_class: AssetClass
    exchange: str
    currency: str

class MarketSnapshot(BaseModel):
    symbol: str
    name: str
    asset_class: AssetClass
    exchange: str
    currency: str
    price: float = Field(gt=0)
    previous_close: Optional[float] = None
    change_pct: Optional[float] = None
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    sma200: Optional[float] = None
    rsi14: Optional[float] = Field(default=None, ge=0, le=100)
    relative_volume: Optional[float] = Field(default=None, ge=0)
    atr_pct: Optional[float] = Field(default=None, ge=0)
    revenue_growth: Optional[float] = None
    roe: Optional[float] = None
    roa: Optional[float] = None
    roic: Optional[float] = None
    fcf_yield: Optional[float] = None
    pe: Optional[float] = None
    market_cap: Optional[float] = None
    provider: str = "yfinance"
    as_of: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_demo: bool = False

class Opportunity(BaseModel):
    symbol: str
    name: str
    asset_class: AssetClass
    currency: str
    price: float
    change_pct: Optional[float]
    horizon: Horizon
    score: float
    coverage: float
    classification: str
    decision: str
    factors: dict[str, float]
    reasons: list[str]
    blockers: list[str]
    provider: str
    as_of: datetime
    is_demo: bool

class PaperOrderIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    side: str
    quantity: float = Field(gt=0)
    reference_price: float = Field(gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    note: str = ""
