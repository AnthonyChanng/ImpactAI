"""Train-only smoothed reference distributions and a transparent heuristic index."""

import numpy as np
import pandas as pd

from ml.features.build import COMPONENTS, component_values


class ContextIndex:
    """How one scoreboard row compares with training rows of the same agent, map and length.

    A component whose input is missing is left out of the row's score and named in
    `missing_components`. Nothing is filled in for it: the score is the mean of the components
    the row has, and a reference mean is the mean of the training rows that have the value.
    """

    levels = [
        ["Agent"],
        ["Agent", "Map"],
        ["Agent", "Map", "LengthBand"],
    ]

    def fit(self, train):
        values = component_values(train)
        self.rows = len(train)
        self.count = values.notna().sum().to_numpy()
        self.mean = values.mean().to_numpy()
        self.var = values.var(ddof=0).clip(lower=1e-6).to_numpy()
        self.groups = []
        for cols in self.levels:
            table = pd.concat([train[cols], values], axis=1)
            groups = {}
            for key, rows in table.groupby(cols, observed=True):
                key = key if isinstance(key, tuple) else (key,)
                a = rows[COMPONENTS].to_numpy(dtype=float)
                n = (~np.isnan(a)).sum(axis=0)
                total, squares = np.nansum(a, axis=0), np.nansum(a * a, axis=0)
                with np.errstate(invalid="ignore", divide="ignore"):
                    groups[key] = (len(a), n, total / n, squares / n)
            self.groups.append(groups)
        self.reference = train[["Agent", "Map"]].copy()
        z, _, _ = self.standardize(train)
        self.reference["score"] = self.score(z)
        self.global_scores = np.sort(self.reference.score.to_numpy())
        self.peer_scores = {}
        for cols in [["Agent"], ["Agent", "Map"]]:
            for key, rows in self.reference.groupby(cols, observed=True):
                key = key if isinstance(key, tuple) else (key,)
                if len(rows) >= 50:
                    self.peer_scores[key] = np.sort(rows.score.to_numpy())
        return self

    @staticmethod
    def score(z):
        """50 is the peer mean and 15 points one standardized unit, over the components present."""
        return np.clip(50 + 15 * np.nanmean(z, axis=1), 0, 100)

    def standardize(self, x):
        """z per component (missing where the value is), the peer means, and the peer rows."""
        values = component_values(x).to_numpy(dtype=float)
        means = np.tile(self.mean, (len(x), 1))
        seconds = np.tile(self.var + self.mean**2, (len(x), 1))
        counts = np.zeros(len(x), dtype=int)
        nothing = (0, np.zeros(len(COMPONENTS), dtype=int), self.mean, self.var + self.mean**2)
        for cols, lookup in zip(self.levels, self.groups):
            found = [lookup.get(k, nothing) for k in x[cols].itertuples(index=False, name=None)]
            n = np.array([item[1] for item in found], dtype=float).reshape(len(x), -1)
            # A group where no row has the component says nothing about it: weight zero.
            local_mean = np.nan_to_num(np.array([item[2] for item in found]).reshape(len(x), -1))
            local_second = np.nan_to_num(np.array([item[3] for item in found]).reshape(len(x), -1))
            weight = n / (n + 50)
            means = weight * local_mean + (1 - weight) * means
            seconds = weight * local_second + (1 - weight) * seconds
            counts = np.array([item[0] for item in found], dtype=int)
        std = np.sqrt(np.maximum(seconds - means**2, self.var * 0.1))
        return np.clip((values - means) / std, -3, 3), means, counts

    def transform(self, x):
        z, means, counts = self.standardize(x)
        score = self.score(z)
        records = []
        raw = component_values(x).to_numpy(dtype=float)
        for i, row in enumerate(x.itertuples()):
            key = (row.Agent, row.Map)
            level = "agent_map"
            if key not in self.peer_scores:
                key, level = (row.Agent,), "agent"
            ref = self.peer_scores.get(key, self.global_scores)
            if key not in self.peer_scores:
                level = "global"
            # Midrank handles large masses of tied objective/clutch observations.
            rank = (
                np.searchsorted(ref, score[i], "left") + np.searchsorted(ref, score[i], "right")
            ) / 2
            present = ~np.isnan(z[i])
            records.append(
                {
                    "score": float(score[i]),
                    "percentile": float(100 * rank / len(ref)),
                    "peer_count": len(ref),
                    "peer_level": level,
                    "exact_context_count": int(counts[i]),
                    "components": {
                        c: {
                            "z": float(z[i, j]),
                            "value": float(raw[i, j]),
                            "peer_mean": float(means[i, j]),
                        }
                        for j, c in enumerate(COMPONENTS)
                        if present[j]
                    },
                    "missing_components": [c for j, c in enumerate(COMPONENTS) if not present[j]],
                }
            )
        return records
