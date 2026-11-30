# Backend

FastAPI service for public cryptocurrency market data and transparent technical analysis.

## Requirements

- Python 3.11 or newer
- Network access to Binance public market-data endpoints

## Run locally

From the repository root:

```bash
python -m venv .venv
```

Activate the environment, then:

```bash
python -m pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Health check: http://127.0.0.1:8000/health

Interactive API docs: http://127.0.0.1:8000/docs

## Endpoints

- GET /health
- GET /api/v1/market/ohlcv?symbol=BTC%2FUSDT&timeframe=4h&limit=300
- GET /api/v1/analysis?symbol=BTC%2FUSDT&timeframe=4h&limit=300

The analysis endpoint requires at least 220 candles for EMA(200) plus warm-up.

## Notes

- This initial API uses public Binance market data through CCXT and does not require API keys.
- The initial score is a transparent heuristic, not a probability or prediction.
- No real order placement or exchange trading credentials are used.
