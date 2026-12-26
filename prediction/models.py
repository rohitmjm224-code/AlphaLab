"""Models share two methods: fit(features, target) and predict_proba(features).

predict_proba returns the estimated probability that the next bar is up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


class MajorityBaseline:
    """Ignores the features and repeats the training share of up bars.

    Any useful model has to do better than this on unseen data.
    """

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None:
        self.share_up = float(target.mean())

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.share_up)


class LogisticModel:
    """Regularised logistic regression on standardised features.

    The scaling is learned from the training rows only. Regularisation is left
    at scikit-learn's default strength, fixed before looking at any results.
    """

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None:
        if target.nunique() < 2:
            raise ValueError("Training needs both up and not-up examples.")
        self.features = list(features.columns)
        self.pipeline = make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=1000),
        )
        self.pipeline.fit(features, target)

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return self.pipeline.predict_proba(features[self.features])[:, 1]

    def coefficients(self) -> dict[str, float]:
        """Weight per standardised feature; positive favours "up"."""
        weights = self.pipeline[-1].coef_[0]
        return dict(zip(self.features, map(float, weights)))
