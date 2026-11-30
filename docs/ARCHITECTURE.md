# Architecture

## Product boundary

TORO BRAVO INTELLIGENCE is a crypto-only market analysis platform. Initial trading functionality is simulation-only (paper trading). The public repository contains no production credentials.

## Data flow

1. Market Data Engine retrieves public OHLCV data from Binance, with OKX and Bybit public spot adapters as sequential fallbacks.
2. Validation normalizes symbol, timeframe, timestamps and candle values.
3. Quantitative Engine computes technical indicators and an explicit score breakdown.
4. AI Intelligence may explain already-computed facts; it must not replace indicators, fabricate quotes, or change the score.
5. Web Dashboard presents source, timestamp, indicators, score, limitations and data freshness.

## Modules planned

| Module | Responsibility | Initial status |
|---|---|---|
| Market Data Engine | Public OHLCV ingestion | Binance, then OKX and Bybit public spot fallbacks via CCXT |
| Quantitative Engine | EMA, RSI, MACD, relative volume, heuristic score | Initial implementation |
| Scanner | Multi-symbol and multi-timeframe screening | Planned |
| Pattern Recognition | Explicitly defined chart patterns | Planned |
| AI Intelligence | Evidence-grounded explanations | Planned |
| Strategy Engine | Rule-based strategy definitions | Planned |
| Risk Management | Exposure, drawdown and position constraints | Planned |
| Backtesting | Historical strategy evaluation | Planned |
| Paper Trading | Simulated orders and portfolio ledger | Planned |
| Web Dashboard | Analysis and traceability UI | Planned |

## Quantitative score

The initial score is a deterministic heuristic from 0 to 100. It is not a probability, win rate, price target, or guarantee. Each component must remain visible and testable. Changes to weights require regression tests and documentation.

## AI boundary

The quantitative engine is the source of truth for numeric facts. An AI model can summarize the provided analysis payload, state uncertainty, and explain the rules. It must not invent price data, indicators, exchange events, or claims of profitability.

## Security boundary

- Keep all real credentials in local environment files or deployment secret stores.
- Never commit .env, service-role keys, private exchange keys, or access tokens.
- Use public exchange endpoints for the initial MVP.
- Do not expose Supabase service-role credentials to the browser.
- Keep real order execution outside the initial product scope.
