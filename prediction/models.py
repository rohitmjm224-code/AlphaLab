"""Models share two methods: fit(features, target) and predict_proba(features).

predict_proba returns the estimated probability that the next bar is up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


class MajorityBaseline:
    """Ignores the features and repeats the training share of up bars.

    Any useful model has to do better than this on unseen data.
    """

    def fit(self, features: pd.DataFrame, target: pd.Series) -> None:
        self.share_up = float(target.mean())

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        return np.full(len(features), self.share_up)
