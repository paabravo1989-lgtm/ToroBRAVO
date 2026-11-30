import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

DB_PATH = Path(__file__).resolve().parents[1] / "toro_bravo.db"
def connect():
    c=sqlite3.connect(DB_PATH); c.row_factory=sqlite3.Row; return c
def init_db():
    with connect() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS paper_orders(
          id TEXT PRIMARY KEY, symbol TEXT NOT NULL, side TEXT NOT NULL,
          quantity REAL NOT NULL, reference_price REAL NOT NULL, currency TEXT NOT NULL,
          gross REAL NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, note TEXT NOT NULL)''')
        c.execute('''CREATE TABLE IF NOT EXISTS paper_settings(
          id INTEGER PRIMARY KEY CHECK(id=1), starting_cash REAL NOT NULL, currency TEXT NOT NULL)''')
        c.execute("INSERT OR IGNORE INTO paper_settings(id,starting_cash,currency) VALUES(1,100000,'MXN')")
def account():
    init_db()
    with connect() as c:
        s=dict(c.execute("SELECT * FROM paper_settings WHERE id=1").fetchone())
        orders=[dict(x) for x in c.execute("SELECT * FROM paper_orders ORDER BY created_at DESC")]
    cash=s["starting_cash"]
    positions={}
    for o in reversed(orders):
        sym=o["symbol"]; pos=positions.setdefault(sym,{"symbol":sym,"quantity":0.0,"cost":0.0,"currency":o["currency"]})
        if o["side"]=="BUY":
            cash -= o["gross"]
            pos["quantity"] += o["quantity"]; pos["cost"] += o["gross"]
        else:
            cash += o["gross"]
            old_qty = pos["quantity"]
            avg_cost = pos["cost"] / old_qty if old_qty > 0 else 0
            pos["quantity"] -= o["quantity"]
            # Reduce book cost using average cost, not sale proceeds.
            pos["cost"] = max(0, pos["cost"] - avg_cost * o["quantity"])
            if pos["quantity"] <= 1e-9: pos["quantity"]=0; pos["cost"]=0
    positions={k:v for k,v in positions.items() if v["quantity"]>1e-9}
    for p in positions.values():
        p["average_cost"]=p["cost"]/p["quantity"] if p["quantity"] else 0
    return {"starting_cash":s["starting_cash"],"account_currency":s["currency"],"cash_ledger":round(cash,2),"positions":list(positions.values()),"orders":orders}
def set_starting_cash(amount,currency):
    if amount<=0: raise ValueError("El capital inicial debe ser positivo")
    init_db()
    with connect() as c:
        count=c.execute("SELECT COUNT(*) FROM paper_orders").fetchone()[0]
        if count: raise ValueError("No se puede cambiar el capital después de registrar órdenes")
        c.execute("UPDATE paper_settings SET starting_cash=?,currency=? WHERE id=1",(amount,currency.upper()))
    return account()
def create_order(symbol,side,qty,price,currency,note):
    init_db()
    side=side.upper()
    if side not in {"BUY","SELL"}: raise ValueError("side debe ser BUY o SELL")
    if qty<=0 or price<=0: raise ValueError("Cantidad y precio deben ser positivos")
    gross=qty*price
    a=account()
    same=[p for p in a["positions"] if p["symbol"]==symbol.upper()]
    if side=="BUY":
        if currency.upper()!=a["account_currency"]:
            raise ValueError("Moneda de la orden distinta a la cuenta; convierte fondos primero en una versión posterior")
        if gross>a["cash_ledger"]: raise ValueError("Efectivo insuficiente en la cuenta simulada")
    else:
        if not same or same[0]["quantity"]+1e-9<qty: raise ValueError("Tenencia insuficiente para vender")
    oid=str(uuid4()); now=datetime.now(timezone.utc).isoformat()
    with connect() as c:
        c.execute("INSERT INTO paper_orders VALUES(?,?,?,?,?,?,?,?,?,?)",
          (oid,symbol.upper(),side,qty,price,currency.upper(),gross,"SIMULATED",now,note))
    return {"id":oid,"symbol":symbol.upper(),"side":side,"quantity":qty,"reference_price":price,
            "currency":currency.upper(),"gross":round(gross,2),"status":"SIMULATED","created_at":now}
