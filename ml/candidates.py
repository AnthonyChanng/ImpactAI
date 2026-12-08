"""The candidates, declared before any of them is trained.

ml.train trains every candidate here, selects one per model on the first half of the validation
series, and never adds or drops one after seeing a result. Changing this file changes the model
version.
"""

from ml.features.build import PLAYER_CAT, PLAYER_NUM, ROUND_CAT, ROUND_ECONOMY, ROUND_NUM

# Training scopes, chosen between on the validation season: every training season, or only the
# two franchised seasons closest to it.
SCOPES = {"2021-2024": (2021, 2022, 2023, 2024), "2023-2024": (2023, 2024)}
ROUND_KINDS = {
    "logistic": dict(kind="logistic"),
    "xgboost_depth3": dict(kind="xgboost", depth=3),
    "xgboost_depth5": dict(kind="xgboost", depth=5),
}
# How a candidate treats economy:
#   base            no economy input;
#   economy_nan     one model for every round, economy missing where the data has none;
#   economy_routed  a model trained on rounds with economy, and the base model of the same
#                   kind and scope for rounds without it.
ECONOMY_MODES = ("base", "economy_nan", "economy_routed")


def round_candidates():
    """{name: {kind, depth, economy, scope}}. The prior is the same whatever it is trained on."""
    out = {"prior": dict(kind="prior", economy="base", scope="2021-2024")}
    for scope in SCOPES:
        for economy in ECONOMY_MODES:
            for name, kind in ROUND_KINDS.items():
                out[f"{name}__{economy}__{scope}"] = dict(kind, economy=economy, scope=scope)
    return out


def round_columns(economy):
    """(categorical, numeric) inputs of a round estimator."""
    return ROUND_CAT, ROUND_NUM + (ROUND_ECONOMY if economy != "base" else [])


CONTROLS = [
    f"{group}_{stat}" for stat in ("KPR", "DPR", "ADR") for group in ("Teammates", "Opponents")
]
# Candidates named diagnostic_ see the other nine players' scoreboards. They show how much of
# the outcome the rest of the server explains and are never selected.
PLAYER_RECIPES = {
    "kd_only": dict(cat=[], num=["KD"]),
    "acs_only": dict(cat=[], num=["ACS"]),
    "adr_only": dict(cat=[], num=["ADR"]),
    "acs_context": dict(cat=PLAYER_CAT, num=["ACS"]),
    "logistic": dict(cat=PLAYER_CAT, num=PLAYER_NUM),
    "xgboost": dict(cat=PLAYER_CAT, num=PLAYER_NUM, kind="xgboost"),
    "no_openings": dict(cat=PLAYER_CAT, num=[c for c in PLAYER_NUM if c not in ["FKPR", "FDPR"]]),
    "conservative": dict(cat=["Agent", "Map"], num=["KPR", "DPR", "APR", "ADR"]),
    "diagnostic_controls_only": dict(cat=PLAYER_CAT, num=CONTROLS),
    "diagnostic_controls_plus_player": dict(cat=PLAYER_CAT, num=CONTROLS + PLAYER_NUM),
}


def player_candidates():
    """{name: {cat, num, kind, scope}}."""
    out = {"prior": dict(cat=[], num=["KD"], kind="prior", scope="2021-2024")}
    for scope in SCOPES:
        for name, recipe in PLAYER_RECIPES.items():
            out[f"{name}__{scope}"] = dict(recipe, scope=scope)
    return out


def declared():
    """Everything above as plain data, for the selection record and the version fingerprint."""
    return {
        "scopes": {name: list(seasons) for name, seasons in SCOPES.items()},
        "round": round_candidates(),
        "player": player_candidates(),
    }
