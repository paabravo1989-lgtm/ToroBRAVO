# Crypto Signal Engine — TORO BRAVO

## Objective

Expose explicit analytical decisions for the supported crypto universe:
- LONG
- SHORT
- WAIT

This engine is independent of the multi-market equity/ETF/Mexico scanner. It does not send orders and does not claim that a rule score is a win probability.

## Multi-timeframe design

| Role | Timeframe | Conditions |
|---|---|---|
| Regime | 1D | Close vs EMA50/EMA200 and EMA50 slope |
| Confirmation | 4H | Same directional alignment as 1D |
| Entry trigger | 1H | Pullback/reclaim or rejection around EMA20 |
| Momentum | 1H | RSI zone and MACD histogram direction |
| Participation | 1H | Relative volume >= 1.20 |
| Risk | 1H | ATR(14), recent swing and fixed risk budget |

A LONG requires both 1D and 4H bullish regimes, a 1H EMA20 pullback/reclaim, RSI between 45 and 65, positive and rising MACD histogram, and relative volume of at least 1.20.

A SHORT requires both 1D and 4H bearish regimes, a 1H EMA20 rejection, RSI between 35 and 55, negative and falling MACD histogram, and relative volume of at least 1.20.

If all conditions for either direction are not satisfied, the engine returns WAIT. It does not force a trade.

## Entry and exit levels

When a signal is confirmed:
- Reference entry: close of the latest completed 1H candle.
- Stop: at least 1.5 * ATR from entry, widened when the recent 10-candle swing requires it.
- TP1: 1R.
- TP2: 2R.
- Risk budget: configurable from 0.1% to 2.0% of reference capital.
- Position notional is capped at 10% of reference capital in this first release.

At TP1, the suggested plan is to consider reducing half the position and moving the remaining stop to break-even. TP2 closes the remainder. A 4H regime flip invalidates the setup.

The position size is an analytical estimate. It does not include fees, spread, slippage, funding, or liquidation risk; it is not an order ticket.

## Data sources

CCXT public spot OHLCV is tried in this order:
1. Binance
2. OKX
3. Bybit

One provider must supply all 1D/4H/1H data for a signal; the engine will not silently mix exchanges. Incomplete candles are discarded. The latest completed candles must be recent and the history must contain at least 220 1D/4H bars and 80 1H bars.

The original universe uses USD labels, while the spot adapters request USDT pairs. This is disclosed in the response as `market_pair` and `currency=USDT`; USD and USDT are not treated as identical accounting currencies.

## API

- `GET /crypto/signal/BTC-USD?capital=10000&risk_pct=1`
- `GET /crypto/signals?capital=10000&risk_pct=1`

## Research references and integration decisions

| Project | Intended use in TORO BRAVO | Decision |
|---|---|---|
| Jesse | Strategy backtesting, optimization, rule significance and Monte Carlo validation | Primary research-validation reference; MIT license |
| Freqtrade | Crypto backtests, dry-run concepts, FreqAI and lookahead-bias diagnostics | Secondary benchmark; not embedded as a live bot. GPL-3.0 obligations must be respected if redistributed |
| Hummingbot | Directional controllers and execution framework | Later; unnecessary for this analytical signal API |
| TensorTrade | Reinforcement-learning research | Experimental future module only |
| LEAN | Broader multi-asset research engine | Future option; heavier separate runtime |
| FinRL-X | Modular selection/allocation/timing/risk architecture | Architecture reference for portfolio layer |
| Awesome Systematic Trading | Research/resource index | Reference list only, not a runtime dependency |

No third-party project code is copied into this module. The signal rules are implemented natively and are covered by TORO BRAVO tests.

## Validation still required

Before calling any signal strategy useful, the same rules must pass:
1. Historical backtests with realistic trading fees, spread and slippage.
2. Look-ahead and survivorship-bias checks.
3. Walk-forward out-of-sample tests.
4. Rule significance tests.
5. Monte Carlo robustness analysis.
6. Demo/paper monitoring without live orders.

Until these gates pass, signals are experimental research outputs, not trading recommendations.
