"""Logistic regression: learns real patterns without peeking at test data."""

import numpy as np
import pandas as pd
import pytest

from prediction.evaluation import classification_metrics, run_walk_forward
from prediction.models import LogisticModel


def make_data(rows=600, seed=0):
    """"signal" decides the direction, apart from noise. "noise" does nothing."""
    rng = np.random.default_rng(seed)
    features = pd.DataFrame({
        "signal": rng.normal(size=rows),
        "noise": rng.normal(size=rows),
    })
    target = pd.Series(
        (features["signal"] + 0.3 * rng.normal(size=rows) > 0).astype(int)
    )
    return features, target


def fitted(features, target):
    model = LogisticModel()
    model.fit(features, target)
    return model


def test_learns_a_planted_pattern_on_unseen_rows():
    model = fitted(*make_data(seed=1))
    features, target = make_data(seed=2)

    probability = model.predict_proba(features)

    assert probability.shape == (600,)
    assert ((probability >= 0) & (probability <= 1)).all()
    assert ((probability > 0.5).astype(int) == target).mean() > 0.85


def test_weights_show_what_the_model_relies_on():
    weights = fitted(*make_data()).coefficients()

    assert list(weights) == ["signal", "noise"]
    assert weights["signal"] > 1
    assert abs(weights["noise"]) < 0.5


def test_a_prediction_does_not_depend_on_the_other_test_rows():
    model = fitted(*make_data(seed=1))
    features, _ = make_data(rows=10, seed=2)
    extreme = features.copy()
    extreme.loc[1:, "signal"] = 1000.0  # would distort scaling fitted on test data

    assert model.predict_proba(extreme)[0] == model.predict_proba(features)[0]


def test_the_units_of_a_feature_do_not_matter():
    features, target = make_data()
    rescaled = features.assign(signal=features["signal"] * 0.0001)

    np.testing.assert_allclose(
        fitted(features, target).predict_proba(features),
        fitted(rescaled, target).predict_proba(rescaled),
        rtol=1e-6,
    )


def test_results_are_reproducible():
    features, target = make_data()

    np.testing.assert_array_equal(
        fitted(features, target).predict_proba(features),
        fitted(features, target).predict_proba(features),
    )


def test_one_direction_only_cannot_be_learned():
    features, _ = make_data(rows=20)

    with pytest.raises(ValueError):
        LogisticModel().fit(features, pd.Series([1] * 20))


def test_works_with_walk_forward():
    times = pd.date_range("2025-12-01", "2026-11-30 23:00", freq="h", tz="UTC")
    features, target = make_data(rows=len(times))
    table = features.assign(
        timestamp=times,
        available_at=times + pd.Timedelta(hours=1),
        next_up=target,
        next_return=0.0,
    )

    predictions = run_walk_forward(LogisticModel, table, ["signal", "noise"])

    assert classification_metrics(predictions)["accuracy"] > 0.85
