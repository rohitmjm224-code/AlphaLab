"""Out-of-sample predictions and classification metrics."""

from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from prediction.validation import walk_forward


def run_walk_forward(
    make_model: Callable[[], object],
    table: pd.DataFrame,
    features: list[str],
) -> pd.DataFrame:
    """Train a new model per fold and collect its predictions."""
    results = []
    for train, test in walk_forward(table):
        model = make_model()
        model.fit(train[features], train["next_up"])
        results.append(pd.DataFrame({
            "timestamp": test["timestamp"],
            "fold": f"{test['timestamp'].iloc[0]:%Y-%m}",
            "probability_up": model.predict_proba(test[features]),
            "actual_up": test["next_up"],
            "next_return": test["next_return"],
        }))
    return pd.concat(results, ignore_index=True)


def classification_metrics(predictions: pd.DataFrame) -> dict:
    """"Up" is predicted when the probability is above one half.

    Precision, recall and F1 are reported as 0 when they are undefined.
    The Brier score is the mean squared error of the probability.
    """
    probability = predictions["probability_up"].to_numpy(dtype=float)
    actual = predictions["actual_up"].to_numpy(dtype=int)
    predicted = (probability > 0.5).astype(int)

    tp = int(((predicted == 1) & (actual == 1)).sum())
    fp = int(((predicted == 1) & (actual == 0)).sum())
    fn = int(((predicted == 0) & (actual == 1)).sum())
    tn = int(((predicted == 0) & (actual == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "rows": len(actual),
        "accuracy": (tp + tn) / len(actual),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "brier": float(np.mean((probability - actual) ** 2)),
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }
