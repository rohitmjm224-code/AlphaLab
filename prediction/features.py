"""Features known when a bar closes, and the next bar's direction.

Every feature of a row uses only that bar and earlier ones, so it is available
at ``available_at`` (the bar's close). The target describes the following bar.
A row is dropped if any bar it needs is missing.
"""

from __future__ import annotations

import pandas as pd

from data_layer.bars import BarDataset

WINDOW = 24
RSI_WINDOW = 14


def build_features(dataset: BarDataset) -> tuple[pd.DataFrame, list[str]]:
    """Return the research table and the names of its feature columns.

    ``next_up`` is 1 when the next close is higher than this one; an unchanged
    price counts as 0. Windows are counted in bars, whatever the timeframe.
    """
    bars = dataset.frame.set_index("timestamp")
    # Put gaps back as empty rows, so no calculation can silently span them.
    grid = pd.date_range(bars.index[0], bars.index[-1], freq=dataset.timeframe)
    bars = bars.reindex(grid)
    close, volume = bars["close"], bars["volume"]
    change = close - close.shift(1)

    table = pd.DataFrame(index=grid)
    one_bar = close / close.shift(1) - 1
    table["return_1"] = one_bar
    table["return_6"] = close / close.shift(6) - 1
    table["return_24"] = close / close.shift(WINDOW) - 1
    table["volatility_24"] = one_bar.rolling(WINDOW).std()
    table["ma_ratio_24"] = close / close.rolling(WINDOW).mean() - 1

    # RSI from simple averages, so it depends only on the last 14 changes.
    gain = change.clip(lower=0).rolling(RSI_WINDOW).mean()
    loss = (-change).clip(lower=0).rolling(RSI_WINDOW).mean()
    total = gain + loss
    table["rsi_14"] = (100 * gain / total).mask(total == 0, 50.0)

    average_volume = volume.rolling(WINDOW).mean()
    table["volume_ratio_24"] = (volume / average_volume).mask(
        average_volume == 0, 1.0
    )
    if {"buy_volume", "sell_volume"} <= set(bars.columns):
        traded = bars["buy_volume"] + bars["sell_volume"]
        table["imbalance"] = (
            (bars["buy_volume"] - bars["sell_volume"]) / traded
        ).mask(traded == 0, 0.0)

    features = list(table.columns)
    table["next_return"] = one_bar.shift(-1)
    table = table.dropna()
    table["next_up"] = (table["next_return"] > 0).astype(int)
    table = table.rename_axis("timestamp").reset_index()
    table.insert(1, "available_at", table["timestamp"] + dataset.timeframe)
    return table, features
