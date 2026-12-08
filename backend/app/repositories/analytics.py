from sqlalchemy import and_, delete, func, insert, literal, select

from backend.app.models import (
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    Player,
    PlayerSeasonSummary,
    PlayerSummary,
)


def game_out(game, match):
    return {
        "id": game.id,
        "match_id": game.match_id,
        "map": game.map,
        "team1_name": game.team1_name,
        "team2_name": game.team2_name,
        "team1_score": game.team1_score,
        "team2_score": game.team2_score,
        "num_rounds": game.num_rounds,
        "outcome_reliable": game.outcome_reliable,
        "date": match.date.isoformat(),
        "event": match.event,
        "patch": match.patch,
        "split": match.split,
    }


def player_query(version, by_season=False):
    """Totals over the player records `version` has predictions for: one row per player, or
    with `by_season` one row per player and season, covering that season's maps only.

    An average skips the maps that lack the value and is NULL when every map lacks it.
    """
    columns = [
        Player.id,
        Player.name,
        func.count(GamePlayer.game_id).label("games"),
        func.avg(GamePlayer.acs).label("acs"),
        func.avg(GamePlayer.adr).label("adr"),
        func.sum(GamePlayer.kills).label("kills"),
        func.sum(GamePlayer.deaths).label("deaths"),
        func.avg(ImpactPrediction.score).label("score"),
    ]
    query = (
        select(*([Match.season] if by_season else []), *columns)
        .join(GamePlayer, Player.id == GamePlayer.player_id)
        .join(
            ImpactPrediction,
            and_(
                ImpactPrediction.game_id == GamePlayer.game_id,
                ImpactPrediction.player_id == GamePlayer.player_id,
                ImpactPrediction.version == version,
            ),
        )
    )
    if by_season:
        return (
            query.join(Game, Game.id == GamePlayer.game_id)
            .join(Match, Match.id == Game.match_id)
            .group_by(Match.season, Player.id, Player.name)
        )
    return query.group_by(Player.id, Player.name)


def player_filters(query, q=None, agent=None, map_name=None, season=None):
    if q:
        query = query.where(Player.name.icontains(q, autoescape=True))
    if agent:
        query = query.where(GamePlayer.agent == agent)
    if map_name or season is not None:
        query = query.join(Game, Game.id == GamePlayer.game_id)
    if map_name:
        query = query.where(Game.map == map_name)
    if season is not None:
        query = query.join(Match, Match.id == Game.match_id).where(Match.season == season)
    return query


def live_player_list_queries(version, q=None, agent=None, map_name=None, season=None):
    """Aggregate every matching player record per request. Agent and map filters need this,
    because they change which games each total covers."""
    query = player_filters(player_query(version), q, agent, map_name, season)
    total = select(func.count()).select_from(query.subquery())
    rows = query.order_by(func.count(GamePlayer.game_id).desc(), Player.id)
    return total, rows


def player_list_queries(version, q=None, agent=None, map_name=None, season=None):
    """Statements behind GET /api/players: the total count and the ordered rows to paginate.

    Without agent or map filters, read precomputed per-version totals in rank order: all-time
    totals, or with `season` the totals of the players who played in that season.
    """
    if agent or map_name:
        return live_player_list_queries(version, q, agent, map_name, season)
    summary = PlayerSummary if season is None else PlayerSeasonSummary
    scope = [summary.version == version]
    if season is not None:
        scope.append(summary.season == season)
    rows = (
        select(
            Player.id,
            Player.name,
            summary.games,
            summary.acs,
            summary.adr,
            summary.kills,
            summary.deaths,
            summary.score,
        )
        .join(Player, Player.id == summary.player_id)
        .where(*scope)
    )
    if q:
        rows = rows.where(Player.name.icontains(q, autoescape=True))
        total = select(func.count()).select_from(rows.subquery())
    else:
        total = select(func.count()).select_from(summary).where(*scope)
    return total, rows.order_by(summary.rank)


SUMMARY_TOTALS = ["games", "acs", "adr", "kills", "deaths", "score"]


def rebuild_player_summaries(connection, version):
    """Replace one version's per-player totals, all-time and per season, from its records.

    Uses the same aggregation as the live listing. Run it in the import transaction so readers
    never see a partial rebuild.
    """
    for summary, by_season in ((PlayerSummary, False), (PlayerSeasonSummary, True)):
        totals = player_query(version, by_season).subquery()
        scope = [totals.c.season] if by_season else []
        rank = func.row_number().over(
            partition_by=scope or None, order_by=(totals.c.games.desc(), totals.c.id)
        )
        columns = ["version", *(["season"] if by_season else []), "player_id", "rank"]
        ranked = select(
            literal(version),
            *scope,
            totals.c.id,
            rank,
            *[totals.c[name] for name in SUMMARY_TOTALS],
        )
        connection.execute(delete(summary).where(summary.version == version))
        connection.execute(insert(summary).from_select(columns + SUMMARY_TOTALS, ranked))


def impact_rows(db, version, player_id=None, game_id=None):
    query = (
        select(GamePlayer, Player, Game, Match, ImpactPrediction)
        .join(Player, Player.id == GamePlayer.player_id)
        .join(Game, Game.id == GamePlayer.game_id)
        .join(Match, Match.id == Game.match_id)
        .join(
            ImpactPrediction,
            and_(
                ImpactPrediction.game_id == GamePlayer.game_id,
                ImpactPrediction.player_id == GamePlayer.player_id,
                ImpactPrediction.version == version,
            ),
        )
    )
    if player_id is not None:
        query = query.where(
            GamePlayer.player_id == player_id, ImpactPrediction.player_id == player_id
        )
    if game_id is not None:
        # Make the prediction-key restriction explicit. SQLite otherwise may scan
        # every prediction in a version before applying the transitive game filter.
        query = query.where(GamePlayer.game_id == game_id, ImpactPrediction.game_id == game_id)
    return query.order_by(
        Match.date.desc(), Game.id.desc(), GamePlayer.team_side, ImpactPrediction.score.desc()
    )


def performance_out(row):
    gp, player, game, match, impact = row
    return {
        "player_id": player.id,
        "player_name": gp.stats["PlayerName"],
        "agent": gp.agent,
        "team_side": gp.team_side,
        "team": game.team1_name if gp.team_side == 1 else game.team2_name,
        "team_won": gp.team_won,
        "kills": gp.kills,
        "deaths": gp.deaths,
        "assists": gp.assists,
        "acs": gp.acs,
        "adr": gp.adr,
        "first_kills": gp.first_kills,
        "first_deaths": gp.first_deaths,
        "hs_percent": gp.stats["HS_Percent"],
        "game": game_out(game, match),
        "impact": impact.detail,
    }


def earlier_performances(db, version, row):
    """Strictly earlier series only; same-series maps cannot leak into the comparison."""
    gp, _, _, match, _ = row
    query = (
        impact_rows(db, version, player_id=gp.player_id)
        .where(Match.date < match.date, Match.id != match.id, GamePlayer.agent == gp.agent)
        .limit(9)
    )
    return [performance_out(previous) for previous in db.execute(query)]
