# Crypto Historical Backtesting — TORO BRAVO

## Purpose

Validate the LONG/SHORT/WAIT rule set against historical 1D, 4H and 1H crypto candles. This module is a deterministic research simulator. It never submits exchange orders.

## Data acquisition

- Source: public spot OHLCV through CCXT.
- Fallback order: Binance → OKX → Bybit.
- One exchange must provide all three timeframes for each test. Data from different venues is never silently combined.
- Pagination downloads the selected history; it does not rely on the 300-candle live-signal window.
- An additional 220 calendar days of EMA200 warm-up data are downloaded before the requested evaluation window and excluded from P&L, trade count and Buy & Hold metrics.
- Only completed candles are retained.
- Minimum data coverage: 90% of expected bars per timeframe.
- A provider attempt fails if any timeframe is incomplete or stale.
- Supported test window: 180–1095 calendar days (approximately 6 months to 3 years). Five-year tests are not yet exposed.

## Signal timing and look-ahead controls

- 1D/4H regime is joined to 1H by candle close timestamp.
- A higher-timeframe candle is visible only when its close timestamp is less than or equal to the 1H signal candle close timestamp.
- Signal is evaluated on a completed 1H candle.
- Entry is simulated at the next 1H candle open, not the signal candle close.
- The engine tests that changing future OHLCV does not change earlier aligned regimes or signals.
- If stop and target are both crossed in the same candle, the stop is assumed first (conservative tie-break).

## Entry rules

LONG:
1. 1D regime bullish: close > EMA50 > EMA200 and EMA50 rising over 5 bars.
2. 4H regime bullish under the same condition.
3. 1H pullback to EMA20 in the previous 5 bars and close back above EMA20; EMA20 rising over 5 bars.
4. RSI(14) 45–65.
5. MACD histogram positive and increasing.
6. Relative volume at least 1.20.

SHORT is symmetric with a bearish 1D/4H regime, rejection under EMA20, declining EMA20, RSI 35–55, negative/falling MACD histogram and relative volume at least 1.20.

All six conditions must pass. Otherwise, WAIT. The six-condition confluence is not a probability or forecast.

## Position sizing and exits

- Reference risk budget: configurable from 0.1% to 2.0% of current realized equity.
- Maximum position notional: 10% of current realized equity in this first version.
- Entry risk distance: ATR(14) and recent 11-bar swing from the completed signal candle.
- Stop: at least 1.5 × ATR, widened to account for the recent swing.
- TP1: 1R; close 50% and move remaining stop to entry.
- TP2: 2R; close the remainder.
- Stop is checked before targets. If TP1 and the new break-even stop could both be crossed in the same candle, the remaining half is closed at break-even.
- One position at a time; no overlapping trades.
- Maximum holding period defaults to 720 hourly candles (30 days).

## Costs and assumptions

- Configurable fee per side (default 0.10%).
- Configurable adverse slippage per side (default 5 basis points).
- Fees and slippage are included in simulated P&L and position sizing.
- SHORT trades are mathematical directional simulations only. Borrow availability, funding, margin, liquidation and venue-specific futures costs are not modeled.
- No latency, partial exchange fills, spread widening, market impact or tax are modeled.
- Buy & Hold is shown as an uncosted reference, not a directly equivalent strategy.

## Metrics

- Trade count, wins, losses and win rate.
- Maximum drawdown is calculated on the realized equity curve at closed-trade boundaries. It does not include unrealized intratrade drawdown in this first release.
- Net P&L and net return.
- Annualized return (only when the tested history is at least 30 days).
- Profit Factor (gross winning P&L / absolute gross losing P&L).
- Expectancy per trade, average R multiple and maximum drawdown.
- Ending equity and uncosted Buy & Hold return.

When there are no losing trades, Profit Factor is shown as null rather than infinity. When no trades occur, win rate and expectancy are zero and the result explicitly reports zero trades.

## API

`GET /crypto/backtest/BTC-USD?days=365&capital=10000&risk_pct=1&fee_pct=0.1&slippage_bps=5`

Parameters:
- `days`: 180–1095
- `capital`: positive reference capital in USDT
- `risk_pct`: 0.1–2.0
- `fee_pct`: one-way percent, 0–1
- `slippage_bps`: one-way basis points, 0–100

## Validation gates before treating the strategy as useful

1. No-lookahead tests pass.
2. OHLCV coverage and source are recorded.
3. Backtest includes fees and slippage.
4. At least three years are reviewed for each major crypto pair.
5. Separate train/validation/test windows and walk-forward checks are run.
6. Rule significance and Monte Carlo robustness are evaluated.
7. Out-of-sample paper monitoring is completed.
8. Strategy is compared with Buy & Hold and a simple benchmark strategy.

A passing software test does not prove that a strategy has an edge. No profitability claim is made until out-of-sample evidence supports it.
