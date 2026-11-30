# Binance as TORO BRAVO's Primary Public Crypto Market Data Source

## Scope

Binance Spot is the primary provider for all crypto market data in TORO BRAVO:
- Opportunity Scanner crypto snapshots.
- Crypto Signal Lab OHLCV.
- Crypto historical backtesting.
- Walk-forward and Monte Carlo inputs.

Equities, ETFs and Mexican shares continue to use Yahoo Finance through yfinance.

## Binance public-only connection

The Binance adapter uses CCXT with:
- Exchange: Binance Spot.
- REST market-data host: `https://data-api.binance.vision/api/v3`.
- Rate limiting enabled.
- 15-second network timeout.
- No API key.
- No API secret.
- No private account endpoints.
- No exchange order methods.

Binance documents `data-api.binance.vision` as a market-data-only REST hostname that does not require authentication. Supported public endpoints include klines, exchange information, trades and ticker data. See the official [Market Data Only documentation](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md).

The client explicitly clears `apiKey` and `secret` and routes CCXT's public REST API base URL to the market-data-only host.

## Provider priority and failover

1. Binance Spot public REST API (primary).
2. OKX Spot public OHLCV (fallback).
3. Bybit Spot public OHLCV (fallback).

For signal and historical datasets, the same provider must supply all 1D, 4H and 1H candles. The system does not mix candles from different exchanges inside one analysis.

Every response records the provider that actually supplied the data. Crypto scanner snapshots label Binance as `Binance Spot public API`; fallback snapshots disclose the alternate provider and that Binance was unavailable.

## Symbols and quote currency

The current crypto universe uses:
- BTC-USD → BTC/USDT
- ETH-USD → ETH/USDT
- SOL-USD → SOL/USDT
- XRP-USD → XRP/USDT

The data returned by the Spot provider is denominated in USDT. TORO BRAVO reports `currency=USDT`; it does not silently treat USDT as USD in currency accounting.

## API visibility

`GET /market/providers` reports the provider priority, public REST base URL, fallback order and read-only security flags.

`GET /health` reports Binance as the configured primary crypto provider.

## Operational boundaries

- This configuration retrieves public market data only.
- It does not connect to a user's Binance account.
- It cannot read balances, personal trades, deposits or withdrawals.
- It cannot create, amend or cancel exchange orders.
- There are no trading or withdrawal permissions because there are no credentials.
- Paper trading remains a separate internal simulation.

## Validation

Automated tests verify:
- Binance is first in the provider order.
- The Binance CCXT client points to the official public market-data-only host.
- No API key or secret is retained.
- OKX and Bybit remain ordered fallbacks.
- Crypto scanner snapshots use Binance OHLCV and disclose a fallback provider.
