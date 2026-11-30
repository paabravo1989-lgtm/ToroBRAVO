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
