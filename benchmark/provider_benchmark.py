"""Benchmark de proveedores para TORO BRAVO (solo lectura).

Mide latencia, errores y bloqueos de Yahoo Finance (yfinance) y de los
exchanges cripto (ccxt) DESDE el entorno donde se ejecuta (p. ej. GitHub Actions).
No escribe en Supabase, no usa secretos y no importa codigo de backend/.

Uso:
    python benchmark/provider_benchmark.py --group all --out benchmark_results.json
"""
import argparse
import json
import os
import re
import statistics
import time

# Tickers solo para MEDIR proveedores. NO es la lista versionada del S&P 100.
STOCK_TICKERS = (
    "AAPL MSFT NVDA AMZN GOOGL META TSLA BRK-B AVGO LLY JPM V UNH XOM MA COST "
    "HD PG JNJ WMT NFLX ABBV BAC CRM CVX KO ORCL AMD MRK PEP TMO ADBE LIN ACN "
    "MCD CSCO ABT WFC DIS GE IBM QCOM CAT TXN VZ INTU AMGN PM ISRG NOW AMAT "
    "GS DHR MS RTX SPGI BKNG NEE T LOW HON UNP PFE AXP BLK ETN SYK C MDT "
    "COP LMT DE CMCSA BA GILD MMM SBUX MO SO DUK CL TGT UPS BMY F GM CVS "
    "AIG USB MDLZ KHC EMR FDX COF DOW LRCX MU INTC PYPL TMUS ADP CHTR BK"
).split()
MX_TICKERS = ["WALMEX.MX", "AMXB.MX", "GFNORTEO.MX", "FEMSAUBD.MX", "GMEXICOB.MX", "CEMEXCPO.MX"]
ETF_TICKERS = ["SPY", "QQQ", "VTI", "IWM"]
STABLES = {"USDT", "USDC", "DAI", "TUSD", "FDUSD", "BUSD", "USDP", "USDD", "PYUSD", "EUR", "WBTC", "WETH"}
EXCHANGES = ["binance", "okx", "bybit"]
TFS = {"1d": 300, "4h": 300, "1h": 100}


def classify(msg: str) -> str:
    m = msg.lower()
    if re.search(r"\b429\b|too many requests|rate limit", m):
        return "rate_limit"
    if re.search(r"\b451\b|restricted location|\b403\b|forbidden|geo", m):
        return "bloqueo_ip_o_region"
    if "timed out" in m or "timeout" in m:
        return "timeout"
    return "otro"


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(len(s) * p))], 3)


def summarize(name, lat, errors, total):
    kinds = {}
    for e in errors:
        kinds[e["tipo"]] = kinds.get(e["tipo"], 0) + 1
    return {
        "grupo": name,
        "solicitudes": total,
        "errores": len(errors),
        "tipos_error": kinds,
        "lat_mediana_s": round(statistics.median(lat), 3) if lat else None,
        "lat_p95_s": pct(lat, 0.95),
        "muestra_errores": errors[:5],
    }


def bench_yahoo(tickers, label, batch=25, pause=2.0):
    import yfinance as yf

    lat, errors = [], []
    t_all = time.time()
    for i in range(0, len(tickers), batch):
        chunk = tickers[i : i + batch]
        t0 = time.time()
        try:
            df = yf.download(chunk, period="1y", interval="1d", group_by="ticker",
                             progress=False, threads=False, auto_adjust=False)
            dt = time.time() - t0
            for t in chunk:
                try:
                    sub = df[t].dropna(how="all") if len(chunk) > 1 else df.dropna(how="all")
                    ok = len(sub) >= 220
                    lat.append(dt / len(chunk))
                    if not ok:
                        errors.append({"simbolo": t, "tipo": "historial_insuficiente", "detalle": f"{len(sub)} velas"})
                except Exception as exc:  # simbolo ausente en el lote
                    errors.append({"simbolo": t, "tipo": "sin_datos", "detalle": str(exc)[:160]})
        except Exception as exc:
            msg = str(exc)
            errors.append({"simbolo": f"lote {i // batch}", "tipo": classify(msg), "detalle": msg[:200]})
        time.sleep(pause)
    res = summarize(label, lat, errors, len(tickers))
    res["duracion_total_s"] = round(time.time() - t_all, 1)
    return res


def bench_exchange(name, top_n=100):
    import ccxt

    out = {"exchange": name}
    ex = getattr(ccxt, name)({"enableRateLimit": True, "timeout": 15000})
    t0 = time.time()
    try:
        ex.load_markets()
        tickers = ex.fetch_tickers()
    except Exception as exc:
        msg = str(exc)
        out.update({"estado": "NO_DISPONIBLE", "tipo": classify(msg), "detalle": msg[:250]})
        return out
    out["estado"] = "OK"
    out["tiempo_markets_s"] = round(time.time() - t0, 2)
    pairs = []
    for sym, tk in tickers.items():
        mk = ex.markets.get(sym)
        if not mk or not mk.get("spot") or mk.get("quote") != "USDT" or not mk.get("active", True):
            continue
        if mk["base"] in STABLES:
            continue
        pairs.append((tk.get("quoteVolume") or 0, sym))
    pairs.sort(reverse=True)
    symbols = [s for _, s in pairs[:top_n]]
    out["pares_usdt_elegibles"] = len(pairs)
    lat, errors, short_hist = [], [], 0
    t_all = time.time()
    for sym in symbols:
        for tf, limit in TFS.items():
            t1 = time.time()
            try:
                rows = ex.fetch_ohlcv(sym, tf, limit=limit)
                lat.append(time.time() - t1)
                need = 220 if tf in ("1d", "4h") else 80
                if len(rows) - 1 < need:  # -1: la ultima vela puede estar abierta
                    short_hist += 1
                    errors.append({"simbolo": sym, "tipo": "historial_insuficiente", "detalle": f"{tf}: {len(rows)} velas"})
            except Exception as exc:
                msg = str(exc)
                errors.append({"simbolo": f"{sym} {tf}", "tipo": classify(msg), "detalle": msg[:200]})
    out.update(summarize(f"cripto/{name}", lat, errors, len(symbols) * len(TFS)))
    out["duracion_total_s"] = round(time.time() - t_all, 1)
    out["simbolos_probados"] = len(symbols)
    out["muestra_simbolos"] = symbols[:10]
    return out


def to_markdown(results):
    lines = ["# Benchmark de proveedores", ""]
    for r in results["yahoo"]:
        lines.append(f"- **Yahoo {r['grupo']}**: {r['solicitudes']} simbolos, errores {r['errores']} {r['tipos_error']}, "
                     f"mediana {r['lat_mediana_s']} s, p95 {r['lat_p95_s']} s, total {r['duracion_total_s']} s")
    for r in results["cripto"]:
        if r.get("estado") != "OK":
            lines.append(f"- **{r['exchange']}**: {r['estado']} ({r.get('tipo')}) {r.get('detalle', '')[:120]}")
        else:
            lines.append(f"- **{r['exchange']}**: {r['simbolos_probados']} pares, errores {r['errores']} {r['tipos_error']}, "
                         f"mediana {r['lat_mediana_s']} s, p95 {r['lat_p95_s']} s, total {r['duracion_total_s']} s")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=["stocks", "crypto", "all"], default="all")
    ap.add_argument("--out", default="benchmark_results.json")
    args = ap.parse_args()
    results = {"yahoo": [], "cripto": [], "entorno": {"github_actions": bool(os.getenv("GITHUB_ACTIONS"))}}
    if args.group in ("stocks", "all"):
        results["yahoo"].append(bench_yahoo(STOCK_TICKERS, "acciones_usa"))
        results["yahoo"].append(bench_yahoo(MX_TICKERS, "acciones_mx", batch=6))
        results["yahoo"].append(bench_yahoo(ETF_TICKERS, "etfs", batch=4))
    if args.group in ("crypto", "all"):
        for name in EXCHANGES:
            results["cripto"].append(bench_exchange(name))
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    md = to_markdown(results)
    print(md)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")


if __name__ == "__main__":
    main()
