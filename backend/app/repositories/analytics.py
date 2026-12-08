from sqlalchemy import and_, delete, func, insert, literal, select

from backend.app.models import (
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    Player,
    PlayerSeasonSummary,
    PlayerSummary,
    Stage,
    Tournament,
)


def game_out(game, match, tournament, stage):
    """A map with its place in the dataset. The dataset has no dates: `series_sequence` and
    `map_sequence` are the order of play, 1 for the first series and the first map."""
    return {
        "id": game.id,
        "match_id": game.match_id,
        "map": game.map,
        "map_number": game.map_number,
        "map_sequence": game.sequence,
        "season": match.season,
        "tournament_id": tournament.id,
        "tournament_name": tournament.name,
        "stage": stage.name,
        "round_name": match.bracket_round,
        "series_sequence": match.sequence,
        "split": match.split,
        "team1_name": game.team1_name,
        "team2_name": game.team2_name,
        "team1_score": game.team1_score,
        "team2_score": game.team2_score,
        "num_rounds": game.num_rounds,
        "outcome_reliable": game.outcome_reliable,
    }


def games_query():
    """Maps with the series, tournament and stage that game_out names."""
    return (
        select(Game, Match, Tournament, Stage)
        .join(Match, Match.id == Game.match_id)
        .join(Tournament, Tournament.id == Match.tournament_id)
        .join(Stage, Stage.id == Match.stage_id)
    )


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
    """Player records with their prediction: the newest map first, in order of play. Within a
    map, Team 1 first and the highest score first."""
    query = (
        select(GamePlayer, Player, Game, Match, Tournament, Stage, ImpactPrediction)
        .join(Player, Player.id == GamePlayer.player_id)
        .join(Game, Game.id == GamePlayer.game_id)
        .join(Match, Match.id == Game.match_id)
        .join(Tournament, Tournament.id == Match.tournament_id)
        .join(Stage, Stage.id == Match.stage_id)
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
        Game.sequence.desc(),
        GamePlayer.team_side,
        ImpactPrediction.score.desc(),
        GamePlayer.player_id,
    )


def trend_rows(version, player_id, limit):
    """The player's newest `limit` maps, newest first, with only what a trend point shows.
    The prediction's JSON detail is not read."""
    return (
        select(
            Game.id.label("game_id"),
            Game.sequence.label("map_sequence"),
            Match.season,
            Tournament.id.label("tournament_id"),
            Tournament.name.label("tournament_name"),
            Game.map,
            GamePlayer.agent,
            ImpactPrediction.score,
            GamePlayer.acs,
            GamePlayer.adr,
        )
        .select_from(GamePlayer)
        .join(Game, Game.id == GamePlayer.game_id)
        .join(Match, Match.id == Game.match_id)
        .join(Tournament, Tournament.id == Match.tournament_id)
        .join(
            ImpactPrediction,
            and_(
                ImpactPrediction.game_id == GamePlayer.game_id,
                ImpactPrediction.player_id == GamePlayer.player_id,
                ImpactPrediction.version == version,
            ),
        )
        .where(GamePlayer.player_id == player_id, ImpactPrediction.player_id == player_id)
        .order_by(Game.sequence.desc())
        .limit(limit)
    )


def performance_out(row):
    """One player's map. A statistic the dataset lacks for the map is None, never filled in."""
    gp, game = row.GamePlayer, row.Game
    return {
        "player_id": row.Player.id,
        "player_name": gp.stats.get("PlayerName") or row.Player.name,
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
        "hs_percent": gp.stats.get("HS_Percent"),
        "game": game_out(game, row.Match, row.Tournament, row.Stage),
        "impact": row.ImpactPrediction.detail,
    }


def earlier_performances(db, version, row):
    """The player's maps on the same agent from strictly earlier series, newest first. A series
    has one place in the order of play, so maps of the same series cannot leak in."""
    query = (
        impact_rows(db, version, player_id=row.GamePlayer.player_id)
        .where(Match.sequence < row.Match.sequence, GamePlayer.agent == row.GamePlayer.agent)
        .limit(9)
    )
    return [performance_out(previous) for previous in db.execute(query)]
