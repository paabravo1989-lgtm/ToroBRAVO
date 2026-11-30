"""Walk-forward and block-bootstrap robustness analysis for TORO BRAVO.

The trading rules remain frozen; this module evaluates them on chronological,
non-overlapping out-of-sample windows and resamples realized trade returns.
No optimization or exchange execution occurs here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np

from .crypto_backtesting import BacktestConfig, _max_drawdown, run_crypto_backtest

DAY_MS = 86_400_000


def _iso(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000, timezone.utc).isoformat()


def _trade_return_metrics(trades: list[dict[str, Any]], starting_capital: float) -> dict[str, Any]:
    equity = float(starting_capital)
    equity_curve = [equity]
    pnls: list[float] = []
    wins = losses = 0
    for trade in trades:
        return_pct = float(trade["equity_return_pct"])
        pnl = equity * return_pct / 100.0
        equity += pnl
        pnls.append(pnl)
        equity_curve.append(equity)
        if pnl > 0:
            wins += 1
        elif pnl < 0:
            losses += 1

    gross_wins = sum(value for value in pnls if value > 0)
    gross_losses = abs(sum(value for value in pnls if value < 0))
    count = len(trades)
    return {
        "trades": count,
        "winning_trades": wins,
        "losing_trades": losses,
        "win_rate_pct": round(wins / count * 100, 2) if count else 0.0,
        "net_pnl": round(equity - starting_capital, 4),
        "net_return_pct": round((equity / starting_capital - 1) * 100, 4),
        "profit_factor": round(gross_wins / gross_losses, 4) if gross_losses else None,
        "expectancy_per_trade": round(float(np.mean(pnls)), 4) if count else 0.0,
        "average_trade_return_pct": round(float(np.mean([t["equity_return_pct"] for t in trades])), 4) if count else 0.0,
        "max_drawdown_realized_pct": _max_drawdown(equity_curve),
        "ending_equity": round(equity, 4),
    }


def run_trade_monte_carlo(
    trades: list[dict[str, Any]],
    starting_capital: float,
    simulations: int = 1000,
    block_size: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Circular moving-block bootstrap of net trade returns.

    Trade returns are resampled in contiguous blocks to retain some local
    sequencing dependence. It is still a bootstrap approximation, not a
    forecast and not a model of market regimes or execution mechanics.
    """
    if starting_capital <= 0 or not np.isfinite(starting_capital):
        raise ValueError("El capital inicial debe ser positivo.")
    if not 100 <= simulations <= 10_000:
        raise ValueError("Las simulaciones deben estar entre 100 y 10000.")
    if not 1 <= block_size <= 20:
        raise ValueError("El bloque debe contener entre 1 y 20 operaciones.")

    returns = np.asarray(
        [float(trade["equity_return_pct"]) for trade in trades],
        dtype=float,
    )
    if not np.all(np.isfinite(returns)):
        raise ValueError("Hay rendimientos de operaciones no finitos.")
    if np.any(returns <= -100):
        raise ValueError("Un rendimiento por operación no puede ser menor o igual a -100%.")

    sample_size = int(returns.size)
    if sample_size < 20:
        return {
            "status": "INSUFFICIENT_SAMPLE",
            "sample_size": sample_size,
            "minimum_sample_size": 20,
            "simulations": 0,
            "notice": "Se requieren al menos 20 operaciones fuera de muestra para reportar Monte Carlo.",
        }

    rng = np.random.default_rng(seed)
    ending_equities = np.empty(simulations, dtype=float)
    max_drawdowns = np.empty(simulations, dtype=float)
    losing_paths = 0
    paths_over_10_dd = 0
    paths_over_20_dd = 0

    block_count = int(np.ceil(sample_size / block_size))
    offsets = np.arange(block_size)
    for path_index in range(simulations):
        starts = rng.integers(0, sample_size, size=block_count)
        sampled_indices = ((starts[:, None] + offsets[None, :]) % sample_size).reshape(-1)[:sample_size]
        sampled_returns = returns[sampled_indices]

        equity = float(starting_capital)
        high_water = equity
        worst_drawdown = 0.0
        for trade_return in sampled_returns:
            equity *= 1.0 + trade_return / 100.0
            high_water = max(high_water, equity)
            if high_water > 0:
                worst_drawdown = min(worst_drawdown, (equity / high_water - 1.0) * 100.0)

        ending_equities[path_index] = equity
        max_drawdowns[path_index] = abs(worst_drawdown)
        if equity < starting_capital:
            losing_paths += 1
        if abs(worst_drawdown) > 10:
            paths_over_10_dd += 1
        if abs(worst_drawdown) > 20:
            paths_over_20_dd += 1

    end_pct = np.percentile(ending_equities, [5, 25, 50, 75, 95])
    dd_pct = np.percentile(max_drawdowns, [50, 75, 95])
    return {
        "status": "OK",
        "sample_size": sample_size,
        "minimum_sample_size": 20,
        "simulations": simulations,
        "seed": seed,
        "bootstrap_method": "Circular moving-block bootstrap of sequential net trade returns",
        "block_size_trades": block_size,
        "ending_equity_percentiles": {
            "p05": round(float(end_pct[0]), 4),
            "p25": round(float(end_pct[1]), 4),
            "p50": round(float(end_pct[2]), 4),
            "p75": round(float(end_pct[3]), 4),
            "p95": round(float(end_pct[4]), 4),
        },
        "max_drawdown_percentiles": {
            "p50": round(float(dd_pct[0]), 4),
            "p75": round(float(dd_pct[1]), 4),
            "p95": round(float(dd_pct[2]), 4),
        },
        "probability_of_negative_return_pct": round(losing_paths / simulations * 100, 2),
        "probability_max_drawdown_over_10_pct": round(paths_over_10_dd / simulations * 100, 2),
        "probability_max_drawdown_over_20_pct": round(paths_over_20_dd / simulations * 100, 2),
        "notice": (
            "Bootstrap histórico condicional a la muestra observada. No es una probabilidad real de mercado, "
            "no corrige sesgo de selección y no garantiza resultados futuros."
        ),
    }


def run_crypto_walk_forward(
    symbol: str,
    frames: dict[str, list[list[Any]]],
    provider: str,
    pair: str,
    config: BacktestConfig | None = None,
    evaluation_start_ms: int | None = None,
    evaluation_end_ms: int | None = None,
    initial_window_days: int = 365,
    test_window_days: int = 90,
    monte_carlo_simulations: int = 1000,
    monte_carlo_block_size: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Evaluate frozen rules in chronological, non-overlapping OOS windows."""
    config = config or BacktestConfig()
    config.validate()
    if not 180 <= initial_window_days <= 730:
        raise ValueError("La ventana inicial debe estar entre 180 y 730 días.")
    if not 30 <= test_window_days <= 180:
        raise ValueError("Cada ventana fuera de muestra debe estar entre 30 y 180 días.")
    if evaluation_start_ms is None:
        all_daily = frames["1d"]
        if not all_daily:
            raise ValueError("No hay datos diarios para determinar el periodo.")
        evaluation_start_ms = int(all_daily[0][0])
    if evaluation_end_ms is None:
        all_hourly = frames["1h"]
        if not all_hourly:
            raise ValueError("No hay datos horarios para determinar el periodo.")
        evaluation_end_ms = int(all_hourly[-1][0]) + 1
    if evaluation_end_ms <= evaluation_start_ms:
        raise ValueError("El final del periodo debe ser posterior al inicio.")

    initial_end_ms = evaluation_start_ms + initial_window_days * DAY_MS
    if initial_end_ms + test_window_days * DAY_MS > evaluation_end_ms:
        raise ValueError("El periodo solicitado no alcanza para ventana inicial y al menos una prueba.")
    test_window_ms = test_window_days * DAY_MS
    min_partial_window_ms = 30 * DAY_MS

    # Reference period is reported separately. The strategy is frozen; no rules
    # or thresholds are fitted on this initial period.
    reference = run_crypto_backtest(
        symbol, frames, provider, pair, config,
        test_start_ms=evaluation_start_ms,
        test_end_ms=initial_end_ms,
    )

    folds: list[dict[str, Any]] = []
    all_oos_trades: list[dict[str, Any]] = []
    fold_start = initial_end_ms
    fold_number = 1
    while fold_start < evaluation_end_ms:
        fold_end = min(fold_start + test_window_ms, evaluation_end_ms)
        if fold_end - fold_start < min_partial_window_ms:
            break
        result = run_crypto_backtest(
            symbol, frames, provider, pair, config,
            test_start_ms=fold_start,
            test_end_ms=fold_end,
        )
        fold_trades = result["trades"]
        all_oos_trades.extend(fold_trades)
        folds.append({
            "fold": fold_number,
            "test_start": _iso(fold_start),
            "test_end": _iso(fold_end),
            "test_days": round((fold_end - fold_start) / DAY_MS, 2),
            "metrics": result["metrics"],
            "data_period": result["period"],
        })
        fold_number += 1
        fold_start = fold_end

    oos_metrics = _trade_return_metrics(all_oos_trades, config.starting_capital)
    monte_carlo = run_trade_monte_carlo(
        all_oos_trades,
        starting_capital=config.starting_capital,
        simulations=monte_carlo_simulations,
        block_size=monte_carlo_block_size,
        seed=seed,
    )
    tested_days = round((evaluation_end_ms - initial_end_ms) / DAY_MS, 2)
    used_days = sum(fold["test_days"] for fold in folds)
    return {
        "symbol": symbol.upper(),
        "market_pair": pair,
        "provider": provider,
        "execution_mode": "WALK_FORWARD_RESEARCH_ONLY",
        "methodology": {
            "rules_frozen": True,
            "initial_window_role": "Reference only; no model fitting or threshold optimization.",
            "initial_window_days": initial_window_days,
            "test_window_days": test_window_days,
            "folds_are_non_overlapping": True,
            "test_windows_are_chronological": True,
            "warmup_data": "220 additional days used for EMA200 and excluded from the evaluation window.",
            "oos_aggregation": "Sequential compounding of each closed trade's net return on equity.",
        },
        "evaluation_period": {
            "start": _iso(evaluation_start_ms),
            "end": _iso(evaluation_end_ms),
            "calendar_days": round((evaluation_end_ms - evaluation_start_ms) / DAY_MS, 2),
        },
        "initial_reference_window": {
            "start": reference["period"]["start"],
            "end": _iso(initial_end_ms),
            "metrics": reference["metrics"],
            "notice": "No se utilizó para ajustar parámetros; solo sirve como referencia histórica.",
        },
        "out_of_sample": {
            "fold_count": len(folds),
            "tested_days": round(used_days, 2),
            "unallocated_tail_days": round(max(0.0, tested_days - used_days), 2),
            "metrics": oos_metrics,
            "folds": folds,
        },
        "monte_carlo": monte_carlo,
        "assumptions": {
            "starting_capital": config.starting_capital,
            "risk_pct_per_trade": config.risk_pct,
            "fee_pct_per_side": config.fee_pct,
            "slippage_bps_per_side": config.slippage_bps,
            "short_costs": "Borrow, funding, margin and liquidation are not modeled.",
            "drawdown": "Realized equity at closed-trade boundaries; not intratrade mark-to-market drawdown.",
            "no_parameter_search": True,
        },
        "notice": (
            "La estrategia se mantiene congelada. Los resultados fuera de muestra y Monte Carlo son históricos "
            "y condicionales a los datos disponibles; no prueban una ventaja futura. Si hay menos de 20 trades "
            "fuera de muestra, Monte Carlo se marca como muestra insuficiente."
        ),
    }
