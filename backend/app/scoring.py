from .models import MarketSnapshot, Opportunity, Horizon

WEIGHTS = {"fundamental":25,"valuation":20,"trend":20,"growth":15,"momentum":10,"sentiment":5,"risk":5}
def clamp(x): return max(0.0, min(100.0, float(x)))

def score_snapshot(s: MarketSnapshot, horizon: Horizon) -> Opportunity:
    factors, reasons, blockers = {}, [], []
    if s.ema20 is not None and s.ema50 is not None:
        parts = [100 if s.ema20 > s.ema50 else 20]
        if s.sma200 is not None: parts.append(100 if s.price > s.sma200 else 15)
        factors["trend"] = sum(parts)/len(parts)
        reasons.append("Tendencia evaluada con EMA20/EMA50 y SMA200 disponibles")
    if s.rsi14 is not None:
        factors["momentum"] = clamp(100 - abs(s.rsi14-58)*2)
        reasons.append("Momentum evaluado con RSI(14)")
    if s.relative_volume is not None:
        vscore = clamp(50+(s.relative_volume-1)*30)
        factors["momentum"] = (factors.get("momentum",vscore)+vscore)/(2 if "momentum" in factors else 1)
    fund = []
    if s.roe is not None: fund.append(clamp(50+s.roe*100))
    if s.roic is not None: fund.append(clamp(50+s.roic*100))
    if fund: factors["fundamental"] = sum(fund)/len(fund)
    if s.pe is not None and s.pe > 0:
        factors["valuation"] = clamp(100-max(0,s.pe-10)*2)
    if s.revenue_growth is not None:
        factors["growth"] = clamp(50+s.revenue_growth*100)
    if s.atr_pct is not None:
        factors["risk"] = clamp(100-s.atr_pct*12)
    weight = sum(WEIGHTS[k] for k in factors)
    coverage = weight
    score = sum(factors[k]*WEIGHTS[k] for k in factors)/weight if weight else 0
    if s.is_demo: blockers.append("Datos de demostración: bloquean cualquier operación")
    if coverage < 40: blockers.append("Cobertura de factores inferior al 40%")
    if s.as_of.tzinfo is None: blockers.append("Timestamp sin zona horaria")
    if s.price <= 0: blockers.append("Precio inválido")
    if score >= 85: cls="EXCEPCIONAL"
    elif score >= 75: cls="ATRACTIVA"
    elif score >= 60: cls="OBSERVACION"
    elif score >= 40: cls="NEUTRAL"
    else: cls="DESCARTAR"
    # Ranking only prioritizes research; execution remains behind risk + explicit paper order.
    decision = "REVISAR" if score >= 60 and not blockers else "NO_OPERAR"
    if horizon == Horizon.SWING and s.atr_pct is not None and s.atr_pct > 8:
        blockers.append("Volatilidad diaria elevada para swing trading")
        decision = "NO_OPERAR"
    return Opportunity(
        symbol=s.symbol,name=s.name,asset_class=s.asset_class,currency=s.currency,
        price=s.price,change_pct=s.change_pct,horizon=horizon,score=round(score,2),
        coverage=round(coverage,2),classification=cls,decision=decision,
        factors={k:round(v,2) for k,v in factors.items()},reasons=reasons,blockers=blockers,
        provider=s.provider,as_of=s.as_of,is_demo=s.is_demo
    )
