
"""Performance and risk analytics for AlphaLab backtests."""

import numpy as np
import pandas as pd


def calculate_performance_metrics(
    backtest: pd.DataFrame,
    position_column: str,
    periods_per_year: int = 365,
    risk_free_rate: float = 0.0,
) -> dict:
    """
    Calculate strategy and buy-and-hold performance metrics.

    CAGR uses elapsed calendar days, while volatility and Sharpe use
    the specified number of daily periods per year.

    Win rate is the percentage of invested days with positive net returns.
    """

    if not isinstance(backtest, pd.DataFrame):
        raise TypeError("backtest must be a pandas DataFrame.")

    required_columns = [
        "date",
        "net_strategy_return",
        "strategy_equity",
        "buy_hold_return",
        "buy_hold_equity",
        "turnover",
        "transaction_cost",
        position_column,
    ]

    missing = [
        column for column in required_columns
        if column not in backtest.columns
    ]

    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    if backtest.empty:
        raise ValueError("backtest cannot be empty.")

    if (
        isinstance(periods_per_year, bool)
        or not isinstance(periods_per_year, int)
        or periods_per_year <= 0
    ):
        raise ValueError("periods_per_year must be a positive integer.")

    if (
        isinstance(risk_free_rate, bool)
        or not isinstance(risk_free_rate, (int, float))
        or not np.isfinite(risk_free_rate)
        or risk_free_rate < 0
    ):
        raise ValueError(
            "risk_free_rate must be a finite non-negative number."
        )

    data = backtest.copy()

    numeric_columns = [
        "net_strategy_return",
        "strategy_equity",
        "buy_hold_return",
        "buy_hold_equity",
        "turnover",
        "transaction_cost",
        position_column,
    ]

    for column in numeric_columns:
        data[column] = pd.to_numeric(data[column], errors="coerce")

        if data[column].isna().any():
            raise ValueError(f"{column} contains missing or non-numeric values.")

        if not np.isfinite(data[column]).all():
            raise ValueError(f"{column} contains non-finite values.")

    if not data[position_column].isin([0, 1]).all():
        raise ValueError("Positions must be either 0 (cash) or 1 (long).")

    if (data["strategy_equity"] <= 0).any():
        raise ValueError("Strategy equity must remain positive.")

    if (data["buy_hold_equity"] <= 0).any():
        raise ValueError("Buy-and-hold equity must remain positive.")

    if (data["turnover"] < 0).any():
        raise ValueError("Turnover cannot be negative.")

    if (data["transaction_cost"] < 0).any():
        raise ValueError("Transaction costs cannot be negative.")

    dates = pd.to_datetime(data["date"], errors="coerce")

    if dates.isna().any():
        raise ValueError("Dates contain invalid values.")

    if dates.duplicated().any() or not dates.is_monotonic_increasing:
        raise ValueError("Dates must be unique and chronological.")

    elapsed_days = (dates.iloc[-1] - dates.iloc[0]).total_seconds() / 86400

    if elapsed_days <= 0:
        raise ValueError("At least two distinct dates are required.")

    def calculate_return_metrics(returns, equity):
        returns = returns.astype(float)
        equity = equity.astype(float)

        daily_risk_free_rate = risk_free_rate / periods_per_year

        daily_excess_returns = returns - daily_risk_free_rate

        daily_volatility = returns.std(ddof=1)

        if pd.isna(daily_volatility) or daily_volatility == 0:
            annualized_volatility = np.nan
            sharpe_ratio = np.nan
        else:
            annualized_volatility = (
                daily_volatility * np.sqrt(periods_per_year)
            )

            sharpe_ratio = (
                daily_excess_returns.mean()
                / daily_volatility
                * np.sqrt(periods_per_year)
            )

        cagr = (
            equity.iloc[-1] ** (365.0 / elapsed_days)
        ) - 1.0

        drawdown = equity / equity.cummax() - 1.0
        max_drawdown = abs(drawdown.min())

        calmar_ratio = (
            cagr / max_drawdown
            if max_drawdown > 0
            else np.nan
        )

        return {
            "cagr": float(cagr),
            "annualized_volatility": float(annualized_volatility),
            "sharpe_ratio": float(sharpe_ratio),
            "max_drawdown": float(max_drawdown),
            "calmar_ratio": float(calmar_ratio),
        }

    strategy_metrics = calculate_return_metrics(
        data["net_strategy_return"],
        data["strategy_equity"],
    )

    benchmark_metrics = calculate_return_metrics(
        data["buy_hold_return"],
        data["buy_hold_equity"],
    )

    active_days = int(data[position_column].sum())

    winning_active_days = int(
        (
            (data[position_column] == 1)
            & (data["net_strategy_return"] > 0)
        ).sum()
    )

    win_rate = (
        winning_active_days / active_days
        if active_days > 0
        else np.nan
    )

    return {
        "strategy_cagr": strategy_metrics["cagr"],
        "benchmark_cagr": benchmark_metrics["cagr"],
        "strategy_annualized_volatility": (
            strategy_metrics["annualized_volatility"]
        ),
        "benchmark_annualized_volatility": (
            benchmark_metrics["annualized_volatility"]
        ),
        "strategy_sharpe_ratio": strategy_metrics["sharpe_ratio"],
        "benchmark_sharpe_ratio": benchmark_metrics["sharpe_ratio"],
        "strategy_max_drawdown": strategy_metrics["max_drawdown"],
        "benchmark_max_drawdown": benchmark_metrics["max_drawdown"],
        "strategy_calmar_ratio": strategy_metrics["calmar_ratio"],
        "benchmark_calmar_ratio": benchmark_metrics["calmar_ratio"],
        "win_rate": float(win_rate),
        "market_exposure": float(active_days / len(data)),
        "active_days": active_days,
        "total_turnover": float(data["turnover"].sum()),
        "total_transaction_cost": float(
            data["transaction_cost"].sum()
        ),
    }
