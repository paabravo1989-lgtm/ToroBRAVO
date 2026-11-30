# Backend — FastAPI

FastAPI service for TORO BRAVO 1.0.0. Supports a curated market universe covering US equities, ETFs, Mexican equities and cryptoassets.

## Run locally

From repository root:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Interactive API docs: http://127.0.0.1:8000/docs

## Endpoints

- `GET /health`
- `GET /universe`
- `GET /market/quote/{symbol}`
- `GET /scan?horizon=MEDIUM&asset_class=US_EQUITY`
- `GET /paper/account`
- `POST /paper/account/capital`
- `POST /paper/orders`

Market snapshots use Yahoo Finance via yfinance. Availability, delay and symbol coverage are provider-dependent. The API returns per-symbol errors from scanner runs rather than substituting fabricated prices.

## Paper trading

SQLite is used for local development. The ledger is a single local account and is not a secure multi-user cloud portfolio. On Render Free, local filesystem data is ephemeral. Public paper-trading writes are therefore disabled by setting `PAPER_TRADING_ENABLED=false`; local runs default to enabled.

Before enabling public paper trading, integrate authenticated per-user accounts, durable persistence and authorization.
