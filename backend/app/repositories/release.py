from sqlalchemy import func, select

from backend.app.models import (
    Game,
    GamePlayer,
    ImpactPrediction,
    PlayerSeasonSummary,
    PlayerSummary,
    Round,
    RoundPrediction,
)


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
    # Every player record is summarized exactly once in each table: once for its player, and
    # once for its player and season. So the game counts of each table add up to the number of
    # player records. Summing these small tables keeps readiness checks cheap.
    for summary, label in (
        (PlayerSummary, "player_summary_games"),
        (PlayerSeasonSummary, "player_season_summary_games"),
    ):
        counts[label] = db.scalar(
            select(func.coalesce(func.sum(summary.games), 0)).where(summary.version == version)
        )
        if counts[label] != expected["players"]:
            return None
    return counts
