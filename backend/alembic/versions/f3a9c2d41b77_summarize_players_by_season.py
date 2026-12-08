"""Precompute per-version player totals within each season for GET /api/players?season=."""

import sqlalchemy as sa
from alembic import op

revision = "f3a9c2d41b77"
down_revision = "e5b7c1d09a42"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "player_season_summaries",
        sa.Column("version", sa.String(length=80), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("games", sa.Integer(), nullable=False),
        sa.Column("acs", sa.Float(), nullable=True),
        sa.Column("adr", sa.Float(), nullable=True),
        sa.Column("kills", sa.Float(), nullable=False),
        sa.Column("deaths", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["version"], ["model_versions.id"]),
        sa.PrimaryKeyConstraint("version", "season", "player_id"),
    )
    op.create_index(
        "ix_player_season_summaries_rank",
        "player_season_summaries",
        ["version", "season", "rank"],
        unique=True,
    )
    # Backfill every imported version so an upgraded database stays ready without a re-import.
    # Imports rebuild these rows with backend.app.repositories.analytics.rebuild_player_summaries.
    op.execute(
        """
        INSERT INTO player_season_summaries
            (version, season, player_id, rank, games, acs, adr, kills, deaths, score)
        SELECT version, season, player_id,
               ROW_NUMBER() OVER (PARTITION BY version, season ORDER BY games DESC, player_id),
               games, acs, adr, kills, deaths, score
        FROM (
            SELECT ip.version AS version, m.season AS season, gp.player_id AS player_id,
                   COUNT(gp.game_id) AS games, AVG(gp.acs) AS acs, AVG(gp.adr) AS adr,
                   SUM(gp.kills) AS kills, SUM(gp.deaths) AS deaths, AVG(ip.score) AS score
            FROM game_players gp
            JOIN games g ON g.id = gp.game_id
            JOIN matches m ON m.id = g.match_id
            JOIN impact_predictions ip
              ON ip.game_id = gp.game_id AND ip.player_id = gp.player_id
            GROUP BY ip.version, m.season, gp.player_id
        ) AS totals
        """
    )
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ANALYZE")


def downgrade():
    op.drop_index("ix_player_season_summaries_rank", table_name="player_season_summaries")
    op.drop_table("player_season_summaries")
