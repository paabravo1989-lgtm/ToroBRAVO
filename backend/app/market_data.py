from datetime import datetime, timezone
import pandas as pd
from .universe import UNIVERSE
from .models import MarketSnapshot

def _last_num(series):
    try:
        x = series.dropna().iloc[-1]
        return float(x)
    except Exception:
        return None

def fetch_snapshot(symbol: str) -> MarketSnapshot:
    inst = next((x for x in UNIVERSE if x.symbol.upper() == symbol.upper()), None)
    if inst is None:
        raise ValueError(f"Símbolo no incluido en el universo: {symbol}")
    try:
        import yfinance as yf
    except ImportError as exc:
        raise RuntimeError('Falta instalar yfinance. Ejecuta: pip install -r requirements.txt') from exc
    ticker = yf.Ticker(inst.symbol)
    hist = ticker.history(period="1y", interval="1d", auto_adjust=True)
    if hist is None or hist.empty or "Close" not in hist:
        raise RuntimeError(f"El proveedor no devolvió histórico para {symbol}")
    close = hist["Close"].dropna()
    volume = hist["Volume"].dropna() if "Volume" in hist else pd.Series(dtype=float)
    price = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) > 1 else None
    ema20 = _last_num(close.ewm(span=20, adjust=False).mean())
    ema50 = _last_num(close.ewm(span=50, adjust=False).mean())
    sma200 = _last_num(close.rolling(200).mean())
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = _last_num(100 - (100 / (1 + rs)))
    if rsi is None and len(close) >= 15:
        rsi = 100.0
    relvol = None
    if len(volume) >= 21:
        avg = float(volume.iloc[-21:-1].mean())
        if avg > 0: relvol = float(volume.iloc[-1]) / avg
    atr_pct = None
    if all(c in hist.columns for c in ["High","Low","Close"]) and len(hist) >= 15:
        tr = pd.concat([
            hist["High"] - hist["Low"],
            (hist["High"] - hist["Close"].shift()).abs(),
            (hist["Low"] - hist["Close"].shift()).abs()
        ], axis=1).max(axis=1)
        atr = _last_num(tr.rolling(14).mean())
        if atr is not None: atr_pct = atr / price * 100
    info = {}
    try: info = ticker.get_info() or {}
    except Exception: pass
    def ratio(key):
        v = info.get(key)
        try: return float(v) if v is not None else None
        except (TypeError, ValueError): return None
    asof = close.index[-1]
    if getattr(asof, "tzinfo", None) is None:
        asof = asof.tz_localize("UTC")
    else:
        asof = asof.tz_convert("UTC")
    return MarketSnapshot(
        symbol=inst.symbol, name=info.get("shortName") or inst.name,
        asset_class=inst.asset_class, exchange=inst.exchange, currency=info.get("currency") or inst.currency,
        price=price, previous_close=prev,
        change_pct=((price/prev)-1)*100 if prev else None,
        ema20=ema20, ema50=ema50, sma200=sma200, rsi14=rsi,
        relative_volume=relvol, atr_pct=atr_pct,
        revenue_growth=ratio("revenueGrowth"), roe=ratio("returnOnEquity"),
        roic=ratio("returnOnAssets"), fcf_yield=None,
        pe=ratio("trailingPE"), market_cap=ratio("marketCap"),
        provider="Yahoo Finance via yfinance", as_of=asof.to_pydatetime(), is_demo=False
    )
