# Walk-forward and Monte Carlo Validation — TORO BRAVO

## Purpose

Evaluate the existing frozen LONG/SHORT/WAIT rules over chronological out-of-sample periods and estimate how sensitive the observed trade-return sequence is to reordering. This is not parameter optimization and does not prove a market edge.

## Walk-forward layout

- The selected evaluation horizon is 730–1095 days.
- The initial reference window defaults to 365 days.
- Subsequent out-of-sample windows default to 90 days, non-overlapping and chronological.
- A final partial window is included only when it has at least 30 days; shorter remaining tails are reported but not tested.
- The initial reference window is not used to fit a model or tune thresholds. The current rules remain frozen across all folds.
- Each fold starts from the configured reference capital. The aggregate OOS result compounds each closed trade's net return on equity in chronological order.
- Positions are closed at the last available candle inside the fold; they do not leak into the next fold.
- Indicators are built causally from the full preceding history, but each higher-timeframe candle is only available after its close. The 220-day EMA200 warm-up remains outside the evaluation horizon.

## Monte Carlo

The module resamples the sequence of closed out-of-sample net trade returns using a circular moving-block bootstrap:
- Default: 1000 paths.
- Default block size: 3 consecutive trades.
- Fixed default random seed: 42 for reproducibility.
- Minimum sample: 20 OOS trades. Below that, the endpoint returns `INSUFFICIENT_SAMPLE` and does not manufacture percentiles.
- Each path compounds the sampled net trade return percentages against the starting capital.

Reported outputs:
- Ending-equity percentiles: P05, P25, P50, P75, P95.
- Maximum realized-equity drawdown percentiles: P50, P75, P95.
- Bootstrap frequency of a negative total return.
- Bootstrap frequency of realized drawdown above 10% and 20%.

This is a conditional bootstrap of the observed sample. It assumes blocks from the observed sequence can represent future sequences. It does not create unseen market regimes, remove selection bias, model order-book execution or produce a real-world probability of loss. Block bootstrap preserves some local sequence structure but is not a complete model of serial dependence.

## Performance and execution assumptions

Walk-forward folds reuse the historical simulator:
- Signals are evaluated on completed 1H candles.
- Entry is at the next 1H candle open.
- Same-candle stop/target ambiguity is resolved in favor of the stop.
- TP1 closes 50%, then the remaining stop moves to breakeven; TP2 is 2R.
- Fee and slippage assumptions are deducted from simulated P&L.
- One position at a time.
- SHORT is mathematical directional research only; borrow, funding, margin and liquidation are not modeled.
- Drawdown uses realized equity at closed-trade boundaries; intratrade mark-to-market drawdown is not measured.

## API

`GET /crypto/validation/BTC-USD?days=1095&initial_window_days=365&test_window_days=90&capital=10000&risk_pct=1&fee_pct=0.1&slippage_bps=5&simulations=1000&block_size=3`

Query parameters:
- `days`: 730–1095
- `initial_window_days`: 180–730
- `test_window_days`: 30–180
- `capital`: positive USDT reference capital
- `risk_pct`: 0.1–2.0
- `fee_pct`: one-way percent, 0–1
- `slippage_bps`: one-way basis points, 0–100
- `simulations`: 100–10000
- `block_size`: 1–20 trades

## Interpretation

A strategy should not be promoted because its in-sample window looks good. Review the count and stability of OOS folds, sample size, net expectancy after costs, Profit Factor, realized drawdown and Monte Carlo stress distribution together. If OOS trades are too few, collect more data or extend monitoring rather than loosening the entry rules solely to create more trades.

No result is a forecast or guarantee. Results must still be compared with an appropriate benchmark and then observed in out-of-sample paper mode.
