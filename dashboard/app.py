
from pathlib import Path
import sys

import pandas as pd
import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

DATA_DIR = PROJECT_ROOT / "data" / "samples"

MA_FILE = DATA_DIR / "btc_ma_backtest.csv"
MOMENTUM_FILE = DATA_DIR / "btc_momentum_backtest.csv"
SIGNALS_FILE = DATA_DIR / "btc_signals.csv"
REPORT_FILE = DATA_DIR / "btc_performance_report.csv"


st.set_page_config(
    page_title="AlphaLab | Quant Research",
    page_icon="📈",
    layout="wide",
)


def load_csv(path: Path, required_columns: list[str]) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Required data file not found: {path}")

    data = pd.read_csv(path)

    missing = [column for column in required_columns if column not in data.columns]
    if missing:
        raise ValueError(
            f"{path.name} is missing required columns: {missing}"
        )

    return data


def format_percent(value) -> str:
    if pd.isna(value):
        return "N/A"
    return f"{value:.2%}"


def format_number(value, decimals: int = 3) -> str:
    if pd.isna(value):
        return "N/A"
    return f"{value:.{decimals}f}"


@st.cache_data
def load_dashboard_data():
    ma = load_csv(
        MA_FILE,
        [
            "date",
            "net_strategy_return",
            "strategy_equity",
            "buy_hold_equity",
            "turnover",
            "transaction_cost",
            "ma_position",
        ],
    )

    momentum = load_csv(
        MOMENTUM_FILE,
        [
            "date",
            "net_strategy_return",
            "strategy_equity",
            "buy_hold_equity",
            "turnover",
            "transaction_cost",
            "momentum_position",
        ],
    )

    signals = load_csv(
        SIGNALS_FILE,
        ["date", "close", "ma_position", "momentum_position"],
    )

    report = load_csv(
        REPORT_FILE,
        ["strategy"],
    )

    for frame in (ma, momentum, signals):
        frame["date"] = pd.to_datetime(frame["date"], errors="raise")
        frame = frame.sort_values("date").reset_index(drop=True)

        # Replace the original frame contents with the sorted version.
        if frame is ma:
            ma = frame
        elif frame is momentum:
            momentum = frame
        else:
            signals = frame

    return ma, momentum, signals, report


st.title("📈 AlphaLab")
st.subheader("Quantitative Trading Signal Research Platform")

st.caption(
    "Research dashboard for historical market data, technical signals, "
    "backtesting, and risk analytics."
)


# Load data
try:
    ma_data, momentum_data, signals_data, report = load_dashboard_data()

except (
    FileNotFoundError,
    ValueError,
    KeyError,
    pd.errors.ParserError,
) as error:
    st.error(f"Unable to load dashboard data: {error}")
    st.info(
        "Run the market-data, signal-generation, backtesting, and "
        "performance scripts before launching the dashboard."
    )
    st.stop()


# Sidebar
st.sidebar.header("Research Controls")

strategy_choice = st.sidebar.selectbox(
    "Select strategy",
    ["Moving Average", "Momentum", "Compare Both"],
)

date_min = max(
    ma_data["date"].min(),
    momentum_data["date"].min(),
)

date_max = min(
    ma_data["date"].max(),
    momentum_data["date"].max(),
)

selected_dates = st.sidebar.date_input(
    "Select date range",
    value=(date_min.date(), date_max.date()),
    min_value=date_min.date(),
    max_value=date_max.date(),
)

if not isinstance(selected_dates, (tuple, list)) or len(selected_dates) != 2:
    st.warning("Select both a start date and an end date.")
    st.stop()

start_date, end_date = selected_dates

if start_date > end_date:
    st.error("The start date must not be later than the end date.")
    st.stop()


def filter_dates(data: pd.DataFrame) -> pd.DataFrame:
    return data[
        (data["date"].dt.date >= start_date)
        & (data["date"].dt.date <= end_date)
    ].copy()


ma_filtered = filter_dates(ma_data)
momentum_filtered = filter_dates(momentum_data)
signals_filtered = filter_dates(signals_data)

if ma_filtered.empty or momentum_filtered.empty:
    st.warning("No backtest observations are available in this date range.")
    st.stop()


# Performance metrics
st.header("Strategy Performance")

st.caption(
    "The following metric cards show full-period results from the "
    "Day 5 performance report. The date filter below applies to charts "
    "and displayed historical data."
)

metric_columns = st.columns(2)

for column, strategy_name in zip(
    metric_columns,
    ["Moving Average", "Momentum"],
):
    row = report[
        report["strategy"].astype(str).str.lower() == strategy_name.lower()
    ]

    with column:
        st.markdown(f"#### {strategy_name}")

        if row.empty:
            st.warning("Performance report entry not found.")
            continue

        metrics = row.iloc[0]

        metric_definitions = [
            ("strategy_cagr", "CAGR", "percent"),
            (
                "strategy_annualized_volatility",
                "Annualized Volatility",
                "percent",
            ),
            (
                "strategy_max_drawdown",
                "Maximum Drawdown",
                "percent",
            ),
            ("strategy_sharpe_ratio", "Sharpe Ratio", "number"),
        ]

        for metric_name, label, metric_type in metric_definitions:
            if metric_name not in report.columns:
                continue

            value = metrics[metric_name]

            if metric_type == "percent":
                display_value = format_percent(value)
            else:
                display_value = format_number(value)

            st.metric(label, display_value)


st.divider()


# Align strategy datasets by date before comparing them.
comparison = pd.merge(
    ma_filtered[
        ["date", "strategy_equity", "buy_hold_equity"]
    ].rename(
        columns={
            "strategy_equity": "Moving Average",
            "buy_hold_equity": "Buy and Hold",
        }
    ),
    momentum_filtered[
        ["date", "strategy_equity"]
    ].rename(
        columns={"strategy_equity": "Momentum"}
    ),
    on="date",
    how="inner",
    validate="one_to_one",
)

if comparison.empty:
    st.warning("No matching dates are available for strategy comparison.")
    st.stop()


# Equity curve
st.header("Equity Curve")

equity_chart = comparison.set_index("date")[
    ["Buy and Hold"]
]

if strategy_choice in ("Moving Average", "Compare Both"):
    equity_chart["Moving Average"] = comparison["Moving Average"].values

if strategy_choice in ("Momentum", "Compare Both"):
    equity_chart["Momentum"] = comparison["Momentum"].values

st.line_chart(
    equity_chart,
    width="stretch",
)

st.caption(
    "Equity curves begin at 1.0. Values represent the growth of one unit "
    "of starting capital under the historical backtest assumptions."
)


# Drawdown
st.header("Drawdown Analysis")


def calculate_drawdown(equity: pd.Series) -> pd.Series:
    running_peak = equity.cummax()
    return equity / running_peak - 1.0


drawdown_chart = pd.DataFrame(
    {"Date": comparison["date"]}
).set_index("Date")

if strategy_choice in ("Moving Average", "Compare Both"):
    drawdown_chart["Moving Average"] = calculate_drawdown(
        comparison["Moving Average"]
    ).values

if strategy_choice in ("Momentum", "Compare Both"):
    drawdown_chart["Momentum"] = calculate_drawdown(
        comparison["Momentum"]
    ).values

drawdown_chart["Buy and Hold"] = calculate_drawdown(
    comparison["Buy and Hold"]
).values

st.line_chart(
    drawdown_chart,
    width="stretch",
)


# Trading signals
st.header("Trading Signals")

if not signals_filtered.empty:
    signal_display = signals_filtered[
        ["date", "close", "ma_position", "momentum_position"]
    ].tail(30).copy()

    signal_display["ma_position"] = signal_display["ma_position"].map(
        {1: "LONG", 0: "CASH"}
    )

    signal_display["momentum_position"] = signal_display[
        "momentum_position"
    ].map({1: "LONG", 0: "CASH"})

    signal_display = signal_display.sort_values(
        "date",
        ascending=False,
    )

    st.dataframe(
        signal_display,
        width="stretch",
        hide_index=True,
    )
else:
    st.info("No signal observations are available for this date range.")


# Backtest data
st.header("Backtest Data")

with st.expander("View Moving Average backtest data"):
    st.dataframe(
        ma_filtered.tail(100).sort_values(
            "date",
            ascending=False,
        ),
        width="stretch",
        hide_index=True,
    )

with st.expander("View Momentum backtest data"):
    st.dataframe(
        momentum_filtered.tail(100).sort_values(
            "date",
            ascending=False,
        ),
        width="stretch",
        hide_index=True,
    )


# Methodology
st.divider()

st.header("Research Methodology")

st.markdown(
    """
    - **Asset:** Bitcoin (BTC-USD).
    - **Data frequency:** Daily.
    - **Signals:** Moving-average crossover and momentum.
    - **Execution assumption:** Signals are lagged by one day.
    - **Transaction costs:** 10 basis points fee and 5 basis points
      slippage per unit of turnover.
    - **Benchmark:** Buy-and-hold.
    - **Annualization:** 365 periods per year for the BTC performance report.
    """
)

st.warning(
    "Historical performance is not a guarantee of future returns. "
    "These strategies are research examples, not investment recommendations. "
    "Further out-of-sample and walk-forward validation is required."
)

st.caption("AlphaLab | Educational Quantitative Research Project")
