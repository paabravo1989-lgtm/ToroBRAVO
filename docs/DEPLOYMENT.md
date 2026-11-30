# Deployment — TORO BRAVO 1.0.0

The Render Blueprint in the repository root defines two services:

1. `toro-bravo-api`: Python 3.12 FastAPI web service.
2. `toro-bravo-dashboard`: Next.js static export served by Render Static Site.

The Next.js app is configured with `output: "export"` and publishes the `frontend/out` directory. The static site receives `NEXT_PUBLIC_API_URL` from the API service's `RENDER_EXTERNAL_URL` at build time. The API allows CORS from the public dashboard URL.

## Important data and paper-trading limits

- Yahoo Finance/yfinance is not a guaranteed institutional real-time feed.
- Render Free backend filesystem is ephemeral. SQLite cannot be treated as durable cloud storage.
- Public paper trading is disabled in the Blueprint until user authentication and per-user persistence are implemented.
- Do not place service-role keys or private API credentials in the public repository or NEXT_PUBLIC variables.

## Deployment process

1. Validate backend tests and frontend build in GitHub Actions.
2. Merge the recovery branch into `main` only after review.
3. Render detects the main-branch commit and runs the Blueprint build.
4. Verify API `/health`, `/universe`, and `/scan`.
5. Verify the dashboard loads and reaches the API without CORS errors.
6. Check provider data freshness and symbol coverage before using rankings.

## Health and market-provider diagnostics

- `GET /health/api` verifies API liveness.
- `GET /health/market` reports the last observed valid timestamp and state for Yahoo Finance, Binance, OKX and Bybit.
- `GET /health` combines both sections; an API process can be healthy while market data is degraded or unavailable.
- Scanner status is `COMPLETO`, `PARCIAL` or `SIN_OPORTUNIDADES`. If every selected symbol fails, the endpoint responds with HTTP 503 and `PROVIDER_UNAVAILABLE`.
- Provider events are emitted as structured JSON to stdout; inspect the service's Render Logs for `market_provider_result`. For crypto, each Binance / OKX / Bybit attempt is logged separately with the HTTP status when exposed by CCXT.
- A cache hit is not considered proof that the external provider recovered. A previous upstream error remains visible until a new successful provider response.

Operational environment variables are in `.env.example`; defaults are documented in [OBSERVABILIDAD_DATOS.md](OBSERVABILIDAD_DATOS.md).

### Render region and Binance HTTP 451/403

The region selected for `toro-bravo-api` must be checked in the Render Dashboard; the Blueprint does not set it. A response from a developer's local network is not equivalent to the service's outbound route. The current code logs HTTP status to allow an actual observation from Render Logs. No 451/403 result from the Render region is claimed by this repository change because no Render shell/log access was available during implementation.

### SQLite persistence

The local database file remains under the backend project directory for local development. Do not treat it as durable storage in Render Free: the service's filesystem is ephemeral. No persistent disk or Postgres configuration is applied by this block. See [OBSERVABILIDAD_DATOS.md](OBSERVABILIDAD_DATOS.md) for the Postgres recommendation and persistent-disk tradeoffs.
