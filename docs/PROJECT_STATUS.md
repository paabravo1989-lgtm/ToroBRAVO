# Project status

Last updated: 2026-11-30

## Verified in this repository

- Public GitHub repository: paabravo1989-lgtm/ToroBRAVO.
- Default branch: main.
- Repository was empty at the time development began in this recovery session.
- Initial README, security templates, FastAPI backend, indicator engine and tests are being added as a clean reconstruction.

## Historical project context retained from prior work

The prior local project was reported to run a FastAPI backend and a Next.js/TypeScript frontend. Previous tests were described for BTC/USDT at 4h with EMA 9/21/50/200, RSI, MACD, relative volume and a heuristic score. Ollama/Qwen and a Supabase project were also discussed.

Those historical reports are not proof that the original source code or its full implementation has been recovered. The original source files were not found in the GitHub account during this recovery review.

## Current reconstruction baseline

- Public market data adapter: Binance through CCXT.
- Backend framework: FastAPI.
- Initial indicators: EMA 9/21/50/200, RSI(14), MACD(12,26,9), relative volume.
- Initial score: deterministic heuristic with visible component breakdown; not a probability.
- Initial scope: market data and analysis only; no exchange order execution.
- Automated tests: indicator and score invariants.

## Not yet implemented or verified

- Original frontend and its visual design.
- Supabase persistence and row-level security policies in the reconstructed app.
- Ollama/Qwen explanation endpoint.
- Multi-symbol scanner.
- Pattern recognition.
- Strategy engine, risk engine and backtesting.
- Paper trading ledger and portfolio simulation.
- Hosted deployment and public interactive demo.
- End-to-end tests against live exchange data.

## Acceptance gates

1. Backend unit tests pass.
2. Health endpoint responds successfully.
3. Market data endpoint returns valid OHLCV rows.
4. Analysis endpoint returns the required indicators and a traceable score breakdown.
5. No secrets or private credentials are present in the Git history.
6. Deployment is documented and verified before describing the app as publicly live.
