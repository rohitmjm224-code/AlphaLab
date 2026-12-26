"""Walk-forward folds, the sealed holdout, the baseline and the metrics."""

import numpy as np
import pandas as pd
import pytest

from prediction.evaluation import classification_metrics, run_walk_forward
from prediction.models import MajorityBaseline
from prediction.validation import HOLDOUT_START, walk_forward

HOUR = pd.Timedelta(hours=1)


def make_table(start="2025-12-01", end="2026-11-30 23:00", up=None):
    times = pd.date_range(start, end, freq="h", tz="UTC")
    next_up = (np.arange(len(times)) % 3 == 0).astype(int) if up is None else up
    return pd.DataFrame({
        "timestamp": times,
        "available_at": times + HOUR,
        "x": np.arange(len(times), dtype=float),
        "next_return": np.where(next_up == 1, 0.01, -0.01),
        "next_up": next_up,
    })


def utc(text):
    return pd.Timestamp(text, tz="UTC")


def test_one_fold_per_month_from_march_to_august():
    folds = list(walk_forward(make_table()))

    assert [test["timestamp"].iloc[0] for _, test in folds] == [
        utc(f"2026-{month:02d}-01") for month in range(3, 9)
    ]
    assert HOLDOUT_START == utc("2026-09-01")


def test_training_only_uses_answers_known_before_the_test_month():
    for train, test in walk_forward(make_table()):
        start = test["timestamp"].iloc[0]
        answer_known = train["available_at"] + HOUR

        assert answer_known.max() <= start
        assert train["timestamp"].iloc[0] == utc("2025-12-01")


def test_the_training_window_grows():
    sizes = [len(train) for train, _ in walk_forward(make_table())]

    assert sizes == sorted(sizes) and len(set(sizes)) == len(sizes)


def test_holdout_is_never_touched():
    for train, test in walk_forward(make_table()):
        for part in (train, test):
            assert (part["available_at"] + HOUR).max() <= HOLDOUT_START


def test_holdout_values_cannot_change_any_result():
    table = make_table()
    changed = table.copy()
    later = changed["timestamp"] >= HOLDOUT_START - HOUR
    changed.loc[later, ["x", "next_up"]] = [999.0, 1]

    first = run_walk_forward(MajorityBaseline, table, ["x"])
    second = run_walk_forward(MajorityBaseline, changed, ["x"])

    pd.testing.assert_frame_equal(first, second)


def test_baseline_learns_the_share_of_up_bars():
    model = MajorityBaseline()
    model.fit(pd.DataFrame({"x": range(4)}), pd.Series([1, 0, 0, 0]))

    assert list(model.predict_proba(pd.DataFrame({"x": [1, 2]}))) == [0.25, 0.25]


def test_each_fold_gets_a_new_model_that_sees_only_features():
    seen = []

    class Spy(MajorityBaseline):
        def fit(self, features, target):
            seen.append((self, list(features.columns)))
            super().fit(features, target)

    predictions = run_walk_forward(Spy, make_table(), ["x"])

    assert len({id(model) for model, _ in seen}) == 6
    assert all(columns == ["x"] for _, columns in seen)
    assert list(predictions.columns) == [
        "timestamp", "fold", "probability_up", "actual_up", "next_return",
    ]


def test_metrics_on_a_worked_example():
    predictions = pd.DataFrame({
        "probability_up": [0.9, 0.8, 0.7, 0.2, 0.1],
        "actual_up": [1, 1, 0, 1, 0],
    })

    result = classification_metrics(predictions)

    assert result["confusion"] == {"tp": 2, "fp": 1, "fn": 1, "tn": 1}
    assert result["accuracy"] == 0.6
    assert result["precision"] == pytest.approx(2 / 3)
    assert result["recall"] == pytest.approx(2 / 3)
    assert result["f1"] == pytest.approx(2 / 3)
    assert result["brier"] == pytest.approx(
        (0.01 + 0.04 + 0.49 + 0.64 + 0.01) / 5
    )


def test_never_predicting_up_has_no_precision_to_report():
    result = classification_metrics(
        pd.DataFrame({"probability_up": [0.4, 0.4], "actual_up": [1, 0]})
    )

    assert (result["precision"], result["recall"], result["f1"]) == (0, 0, 0)


def test_missing_months_are_an_error():
    with pytest.raises(ValueError):
        list(walk_forward(make_table(end="2026-04-15")))
