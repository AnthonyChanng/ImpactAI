"""The round model as it is served: one prediction for every round, with or without economy."""

import numpy as np

from ml.features.build import ROUND_ECONOMY, economy_features, has_economy


def with_economy(x):
    """`x` with every economy column, recomputed from the four values it carries.

    A frame that has none of them, such as a request that does not send economy, gets them all
    missing. The differences are always recomputed, so they cannot disagree with the values.
    """
    return x.drop(columns=[c for c in ROUND_ECONOMY if c in x]).join(economy_features(x))


class RoundModel:
    """`primary` predicts every round, unless there is a `fallback`.

    With a fallback, `primary` was trained on rounds that have economy and only predicts those;
    `fallback` uses no economy input and predicts the rest. Without one, `primary` takes every
    round and treats missing economy as missing.
    """

    def __init__(self, primary, fallback=None):
        self.primary = primary
        self.fallback = fallback

    def uses_primary(self, x):
        """True for the rows `primary` predicts."""
        if self.fallback is None:
            return np.ones(len(x), dtype=bool)
        return has_economy(x).to_numpy()

    def predict_proba(self, x):
        x = with_economy(x)
        first = self.uses_primary(x)
        out = np.empty((len(x), 2))
        if first.any():
            out[first] = self.primary.predict_proba(x[first])
        if not first.all():
            out[~first] = self.fallback.predict_proba(x[~first])
        return out
