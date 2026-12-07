from sqlalchemy import func, select

from backend.app.models import Game, GamePlayer, ImpactPrediction, Round, RoundPrediction


def verified_import_counts(db, version, expected):
    """Composite foreign keys and per-version primary keys ensure each count covers distinct observations."""
    checks = [
        (Game, "games", expected["games"]),
        (GamePlayer, "player_records", expected["players"]),
        (Round, "rounds", expected["rounds"]),
        (ImpactPrediction, "impact_predictions", expected["players"]),
        (RoundPrediction, "round_predictions", expected["rounds"]),
    ]
    counts = {}
    for model, label, total in checks:
        query = select(func.count()).select_from(model)
        if model in (ImpactPrediction, RoundPrediction):
            query = query.where(model.version == version)
        counts[label] = db.scalar(query)
        if counts[label] != total:
            return None
    return counts
