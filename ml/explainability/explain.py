import numpy as np
import shap


def explain(model, frame, limit=None):
    """Contributions to the uncalibrated log-odds; never causal effects."""
    if limit:
        frame = frame.iloc[:limit]
    transformed = model.named_steps["pre"].transform(frame)
    estimator = model.named_steps["model"]
    names = model.named_steps["pre"].get_feature_names_out().tolist()
    if hasattr(estimator, "get_booster"):
        explainer = shap.TreeExplainer(estimator)
        values = np.asarray(explainer.shap_values(transformed))
        base = float(explainer.expected_value)
        method = "TreeSHAP (tree-path dependent)"
    else:
        # Training-centred linear terms: additive explanation, not mislabeled as TreeSHAP.
        values = transformed * estimator.coef_[0]
        base = float(estimator.intercept_[0])
        method = "Linear log-odds contributions (standardized training baseline)"
    return values, base, names, method


def fold_imputed(values, names, inputs):
    """Move the term of a filled-in input onto the column that says it was missing.

    A linear model replaces a missing input with the training median and adds an indicator
    column. For a row whose input was missing, the term of the filled-in value says nothing
    about the player, so it is added to the indicator's term: the two then read as one
    statement, "this input was missing". Row sums are unchanged. Tree models take missing
    values as they are and have no indicator columns, so nothing moves for them.
    """
    values = np.array(values, dtype=float)
    position = {name: i for i, name in enumerate(names)}
    for column in inputs:
        feature = position.get(f"numeric__{column}")
        indicator = position.get(f"numeric__missingindicator_{column}")
        if feature is None or indicator is None:
            continue
        absent = inputs[column].isna().to_numpy()
        values[absent, indicator] += values[absent, feature]
        values[absent, feature] = 0.0
    return values
