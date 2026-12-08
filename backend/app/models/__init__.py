from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


SIDES = "('attack', 'defend')"
WIN_TYPES = "('elim', 'boom', 'defuse', 'time')"
BUY_CLASSES = "('eco', 'semi-eco', 'semi-buy', 'full-buy')"
ECONOMY = (
    "team1_loadout_value",
    "team2_loadout_value",
    "team1_remaining_credits",
    "team2_remaining_credits",
    "team1_buy_class",
    "team2_buy_class",
)
# A round has all six economy values or none of them.
ECONOMY_TOGETHER = " AND ".join(
    f"({ECONOMY[0]} IS NULL) = ({column} IS NULL)" for column in ECONOMY[1:]
)


class DatasetRevision(Base):
    """The normalized build the observations came from (scripts.build_vct). A database holds
    one: observations of another build are refused, never merged."""

    __tablename__ = "dataset_revisions"
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    rows: Mapped[dict] = mapped_column(JSON)
    table_hashes: Mapped[dict] = mapped_column(JSON)


class Tournament(Base):
    __tablename__ = "tournaments"
    id: Mapped[int] = mapped_column(primary_key=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(200))


class Stage(Base):
    """A stage of one tournament. `source_id` is the dataset's stage ID, which several
    tournaments can share, so it is not the key."""

    __tablename__ = "stages"
    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", name="fk_stages_tournament"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    source_id: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("tournament_id", "name", name="uq_stages_name"),)


class Match(Base):
    """A series. The dataset has no dates: `sequence` is the order of play, 1 for the first
    series, built from season, tournament, stage and round names (ml.preprocessing.vct_order).
    """

    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", name="fk_matches_tournament"), index=True
    )
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("stages.id", name="fk_matches_stage"), index=True
    )
    bracket_round: Mapped[str] = mapped_column(String(100))
    sequence: Mapped[int] = mapped_column(Integer, index=True, unique=True)
    split: Mapped[str] = mapped_column(String(16), index=True)


class Team(Base):
    """`source_id` is NULL when the dataset has no ID for the name and `id` was generated."""

    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    source_id: Mapped[int | None] = mapped_column(Integer)


class Player(Base):
    """`source_id` is NULL when the dataset has no ID for the name and `id` was generated."""

    __tablename__ = "players"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    source_id: Mapped[int | None] = mapped_column(Integer)


class Game(Base):
    __tablename__ = "games"
    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    map: Mapped[str] = mapped_column(String(40), index=True)
    team1_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    team2_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    team1_name: Mapped[str] = mapped_column(String(200))
    team2_name: Mapped[str] = mapped_column(String(200))
    team1_score: Mapped[int] = mapped_column(Integer)
    team2_score: Mapped[int] = mapped_column(Integer)
    num_rounds: Mapped[int] = mapped_column(Integer)
    winner_side: Mapped[int | None] = mapped_column(Integer)
    outcome_reliable: Mapped[bool]
    # Order of play over all maps, and this map's number among the maps its series played.
    sequence: Mapped[int] = mapped_column(Integer, index=True, unique=True)
    map_number: Mapped[int] = mapped_column(Integer)
    team1_first_side: Mapped[str] = mapped_column(String(16))
    __table_args__ = (CheckConstraint(f"team1_first_side IN {SIDES}", name="ck_game_first_side"),)


class GamePlayer(Base):
    __tablename__ = "game_players"
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True, index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    team_side: Mapped[int] = mapped_column(Integer)
    agent: Mapped[str] = mapped_column(String(40), index=True)
    team_won: Mapped[bool | None]
    kills: Mapped[float] = mapped_column(Float)
    deaths: Mapped[float] = mapped_column(Float)
    assists: Mapped[float] = mapped_column(Float)
    # The dataset has no combat score, damage or first kills for some maps, mostly in the
    # China league. They stay NULL; nothing is filled in.
    acs: Mapped[float | None] = mapped_column(Float)
    adr: Mapped[float | None] = mapped_column(Float)
    first_kills: Mapped[float | None] = mapped_column(Float)
    first_deaths: Mapped[float | None] = mapped_column(Float)
    stats: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        Index(
            "ix_game_players_summary",
            "player_id",
            "game_id",
            "agent",
            "acs",
            "adr",
            "kills",
            "deaths",
            "first_kills",
            "first_deaths",
        ),
    )


class Round(Base):
    __tablename__ = "rounds"
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    team1_pre_score: Mapped[int] = mapped_column(Integer)
    team2_pre_score: Mapped[int] = mapped_column(Integer)
    team1_side: Mapped[str] = mapped_column(String(16))
    team1_won: Mapped[bool]
    win_type: Mapped[str] = mapped_column(String(20))
    # Buy-phase values, known before the round is played. NULL where the dataset has none:
    # whole maps, and overtime rounds from 2023. Never zero-filled.
    team1_loadout_value: Mapped[int | None] = mapped_column(Integer)
    team2_loadout_value: Mapped[int | None] = mapped_column(Integer)
    team1_remaining_credits: Mapped[int | None] = mapped_column(Integer)
    team2_remaining_credits: Mapped[int | None] = mapped_column(Integer)
    team1_buy_class: Mapped[str | None] = mapped_column(String(16))
    team2_buy_class: Mapped[str | None] = mapped_column(String(16))
    __table_args__ = (
        CheckConstraint(f"team1_side IN {SIDES}", name="ck_round_side"),
        CheckConstraint(f"win_type IN {WIN_TYPES}", name="ck_round_win_type"),
        CheckConstraint(ECONOMY_TOGETHER, name="ck_round_economy"),
        CheckConstraint(
            f"team1_buy_class IN {BUY_CLASSES} AND team2_buy_class IN {BUY_CLASSES}",
            name="ck_round_buy_class",
        ),
    )


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    metrics: Mapped[dict] = mapped_column(JSON)
    manifest: Mapped[dict] = mapped_column(JSON)


class ImpactPrediction(Base):
    __tablename__ = "impact_predictions"
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True, index=True)
    version: Mapped[str] = mapped_column(ForeignKey("model_versions.id"), primary_key=True)
    score: Mapped[float] = mapped_column(Float, index=True)
    percentile: Mapped[float] = mapped_column(Float)
    association_probability: Mapped[float] = mapped_column(Float)
    detail: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        Index("ix_impact_version_player", "version", "player_id", "game_id", "score"),
        ForeignKeyConstraint(
            ["game_id", "player_id"],
            ["game_players.game_id", "game_players.player_id"],
            name="fk_impact_performance",
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_impact_score"),
        CheckConstraint("percentile BETWEEN 0 AND 100", name="ck_impact_percentile"),
        CheckConstraint("association_probability BETWEEN 0 AND 1", name="ck_impact_probability"),
    )


class PlayerSummary(Base):
    """Per-version player totals for the unfiltered GET /api/players listing.

    Observations never change after import and predictions are immutable per version, so the
    import rebuilds these rows once instead of every request aggregating every player record.
    `rank` is the listing order: most games first, then player id.
    """

    __tablename__ = "player_summaries"
    version: Mapped[str] = mapped_column(ForeignKey("model_versions.id"), primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)
    games: Mapped[int] = mapped_column(Integer)
    # Averages over the games that have the value; NULL when none of a player's games does.
    acs: Mapped[float | None] = mapped_column(Float)
    adr: Mapped[float | None] = mapped_column(Float)
    kills: Mapped[float] = mapped_column(Float)
    deaths: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    __table_args__ = (Index("ix_player_summaries_rank", "version", "rank", unique=True),)


class PlayerSeasonSummary(Base):
    """Per-version player totals within one season, for GET /api/players?season=.

    One row per season a player has a map in, so the rows of a season are exactly the players
    who played in it, and each total covers that season's maps only. Rebuilt with
    `PlayerSummary` in the import transaction. `rank` is the listing order within the season.
    """

    __tablename__ = "player_season_summaries"
    version: Mapped[str] = mapped_column(ForeignKey("model_versions.id"), primary_key=True)
    season: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)
    games: Mapped[int] = mapped_column(Integer)
    acs: Mapped[float | None] = mapped_column(Float)
    adr: Mapped[float | None] = mapped_column(Float)
    kills: Mapped[float] = mapped_column(Float)
    deaths: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    __table_args__ = (
        Index("ix_player_season_summaries_rank", "version", "season", "rank", unique=True),
    )


class RoundPrediction(Base):
    __tablename__ = "round_predictions"
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(ForeignKey("model_versions.id"), primary_key=True)
    probability: Mapped[float] = mapped_column(Float)
    __table_args__ = (
        ForeignKeyConstraint(
            ["game_id", "round_number"],
            ["rounds.game_id", "rounds.number"],
            name="fk_prediction_round",
        ),
        CheckConstraint("probability BETWEEN 0 AND 1", name="ck_round_probability"),
    )


class CoachingReport(Base):
    __tablename__ = "coaching_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    version: Mapped[str] = mapped_column(ForeignKey("model_versions.id"))
    report: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        UniqueConstraint("game_id", "player_id", "version"),
        ForeignKeyConstraint(
            ["game_id", "player_id"],
            ["game_players.game_id", "game_players.player_id"],
            name="fk_coach_performance",
        ),
    )
