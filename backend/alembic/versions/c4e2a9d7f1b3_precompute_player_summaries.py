"""Precompute per-version player totals for the default GET /api/players listing."""

import sqlalchemy as sa
from alembic import op

revision = "c4e2a9d7f1b3"
down_revision = "b91537ac901e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "player_summaries",
        sa.Column("version", sa.String(length=80), nullable=False),
        sa.Column("player_id", sa.Integer(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("games", sa.Integer(), nullable=False),
        sa.Column("acs", sa.Float(), nullable=False),
        sa.Column("adr", sa.Float(), nullable=False),
        sa.Column("kills", sa.Float(), nullable=False),
        sa.Column("deaths", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["player_id"], ["players.id"]),
        sa.ForeignKeyConstraint(["version"], ["model_versions.id"]),
        sa.PrimaryKeyConstraint("version", "player_id"),
    )
    op.create_index(
        "ix_player_summaries_rank", "player_summaries", ["version", "rank"], unique=True
    )
    # Backfill every imported version so an upgraded database stays ready without a re-import.
    # Imports rebuild these rows with backend.app.repositories.analytics.rebuild_player_summaries.
    op.execute(
        """
        INSERT INTO player_summaries
            (version, player_id, rank, games, acs, adr, kills, deaths, score)
        SELECT version, player_id,
               ROW_NUMBER() OVER (PARTITION BY version ORDER BY games DESC, player_id),
               games, acs, adr, kills, deaths, score
        FROM (
            SELECT ip.version AS version, gp.player_id AS player_id,
                   COUNT(gp.game_id) AS games, AVG(gp.acs) AS acs, AVG(gp.adr) AS adr,
                   SUM(gp.kills) AS kills, SUM(gp.deaths) AS deaths, AVG(ip.score) AS score
            FROM players p
            JOIN game_players gp ON gp.player_id = p.id
            JOIN impact_predictions ip
              ON ip.game_id = gp.game_id AND ip.player_id = gp.player_id
            GROUP BY ip.version, gp.player_id
        ) AS totals
        """
    )
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ANALYZE")


def downgrade():
    op.drop_index("ix_player_summaries_rank", table_name="player_summaries")
    op.drop_table("player_summaries")
