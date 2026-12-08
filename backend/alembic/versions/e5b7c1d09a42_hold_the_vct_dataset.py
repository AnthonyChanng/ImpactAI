"""Hold the VCT 2021-2026 dataset: seasons, tournaments, stages, an order key, economy.

The dataset has no match dates or game patches, so those columns go. A series gets a
`sequence` in their place (ml.preprocessing.vct_order). Rounds gain nullable economy columns.

The observation tables must be empty. Rows of the old dataset have no season, tournament or
sequence, and nothing here could derive them, so the migration refuses instead of guessing.
"""

import sqlalchemy as sa
from alembic import op

revision = "e5b7c1d09a42"
down_revision = "c4e2a9d7f1b3"
branch_labels = None
depends_on = None

OBSERVATIONS = ("matches", "games", "game_players", "rounds", "teams", "players")
SIDES = "('attack', 'defend')"
WIN_TYPES = "('elim', 'boom', 'defuse', 'time')"
BUY_CLASSES = "('eco', 'semi-eco', 'semi-buy', 'full-buy')"
ECONOMY = {
    "team1_loadout_value": sa.Integer(),
    "team2_loadout_value": sa.Integer(),
    "team1_remaining_credits": sa.Integer(),
    "team2_remaining_credits": sa.Integer(),
    "team1_buy_class": sa.String(length=16),
    "team2_buy_class": sa.String(length=16),
}
ECONOMY_TOGETHER = " AND ".join(
    f"(team1_loadout_value IS NULL) = ({column} IS NULL)" for column in list(ECONOMY)[1:]
)
NULLABLE_STATISTICS = ("acs", "adr", "first_kills", "first_deaths")


def require_empty(action, instead):
    if op.get_context().as_sql:
        return
    bind = op.get_bind()
    for table in OBSERVATIONS:
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() is not None:
            raise RuntimeError(
                f"Cannot {action}: table {table} has rows, and observations of one dataset "
                f"cannot be converted into the other's shape. {instead}"
            )


def upgrade():
    require_empty(
        "upgrade to the VCT dataset schema",
        "Use a new, empty database: run 'alembic upgrade head' on it, then "
        "'python -m scripts.import_data --observations data/normalized'.",
    )
    op.create_table(
        "dataset_revisions",
        sa.Column("revision", sa.String(length=64), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("table_hashes", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("revision"),
    )
    op.create_table(
        "tournaments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("season", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tournaments_season", "tournaments", ["season"])
    op.create_table(
        "stages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tournament_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournaments.id"], name="fk_stages_tournament"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tournament_id", "name", name="uq_stages_name"),
    )
    op.create_index("ix_stages_tournament_id", "stages", ["tournament_id"])
    with op.batch_alter_table("matches") as batch:
        for column in ("date", "event", "patch"):
            batch.drop_index(f"ix_matches_{column}")
            batch.drop_column(column)
        batch.add_column(sa.Column("season", sa.Integer(), nullable=False))
        batch.add_column(sa.Column("tournament_id", sa.Integer(), nullable=False))
        batch.add_column(sa.Column("stage_id", sa.Integer(), nullable=False))
        batch.add_column(sa.Column("bracket_round", sa.String(length=100), nullable=False))
        batch.add_column(sa.Column("sequence", sa.Integer(), nullable=False))
        batch.create_foreign_key("fk_matches_tournament", "tournaments", ["tournament_id"], ["id"])
        batch.create_foreign_key("fk_matches_stage", "stages", ["stage_id"], ["id"])
        batch.create_index("ix_matches_season", ["season"])
        batch.create_index("ix_matches_tournament_id", ["tournament_id"])
        batch.create_index("ix_matches_stage_id", ["stage_id"])
        batch.create_index("ix_matches_sequence", ["sequence"], unique=True)
    with op.batch_alter_table("games") as batch:
        batch.drop_column("raw")
        batch.add_column(sa.Column("sequence", sa.Integer(), nullable=False))
        batch.add_column(sa.Column("map_number", sa.Integer(), nullable=False))
        batch.add_column(sa.Column("team1_first_side", sa.String(length=16), nullable=False))
        batch.create_index("ix_games_sequence", ["sequence"], unique=True)
        batch.create_check_constraint("ck_game_first_side", f"team1_first_side IN {SIDES}")
    with op.batch_alter_table("rounds") as batch:
        batch.drop_column("raw")
        batch.alter_column("team1_side", existing_type=sa.String(length=16), nullable=False)
        for name, kind in ECONOMY.items():
            batch.add_column(sa.Column(name, kind, nullable=True))
        batch.create_check_constraint("ck_round_side", f"team1_side IN {SIDES}")
        batch.create_check_constraint("ck_round_win_type", f"win_type IN {WIN_TYPES}")
        batch.create_check_constraint("ck_round_economy", ECONOMY_TOGETHER)
        batch.create_check_constraint(
            "ck_round_buy_class",
            f"team1_buy_class IN {BUY_CLASSES} AND team2_buy_class IN {BUY_CLASSES}",
        )
    with op.batch_alter_table("game_players") as batch:
        for name in NULLABLE_STATISTICS:
            batch.alter_column(name, existing_type=sa.Float(), nullable=True)
    for table in ("teams", "players"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("source_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("player_summaries") as batch:
        for name in ("acs", "adr"):
            batch.alter_column(name, existing_type=sa.Float(), nullable=True)


def downgrade():
    require_empty(
        "downgrade to the old dataset schema",
        "Use a new, empty database and run 'alembic upgrade c4e2a9d7f1b3' on it.",
    )
    with op.batch_alter_table("player_summaries") as batch:
        for name in ("acs", "adr"):
            batch.alter_column(name, existing_type=sa.Float(), nullable=False)
    for table in ("teams", "players"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("source_id")
    with op.batch_alter_table("game_players") as batch:
        for name in NULLABLE_STATISTICS:
            batch.alter_column(name, existing_type=sa.Float(), nullable=False)
    with op.batch_alter_table("rounds") as batch:
        for name in (
            "ck_round_buy_class",
            "ck_round_economy",
            "ck_round_win_type",
            "ck_round_side",
        ):
            batch.drop_constraint(name, type_="check")
        for name in ECONOMY:
            batch.drop_column(name)
        batch.alter_column("team1_side", existing_type=sa.String(length=16), nullable=True)
        batch.add_column(sa.Column("raw", sa.JSON(), nullable=False))
    with op.batch_alter_table("games") as batch:
        batch.drop_constraint("ck_game_first_side", type_="check")
        batch.drop_index("ix_games_sequence")
        for name in ("team1_first_side", "map_number", "sequence"):
            batch.drop_column(name)
        batch.add_column(sa.Column("raw", sa.JSON(), nullable=False))
    with op.batch_alter_table("matches") as batch:
        batch.drop_constraint("fk_matches_stage", type_="foreignkey")
        batch.drop_constraint("fk_matches_tournament", type_="foreignkey")
        for name in ("sequence", "stage_id", "tournament_id", "season"):
            batch.drop_index(f"ix_matches_{name}")
            batch.drop_column(name)
        batch.drop_column("bracket_round")
        batch.add_column(sa.Column("date", sa.DateTime(), nullable=False))
        batch.add_column(sa.Column("event", sa.String(length=500), nullable=False))
        batch.add_column(sa.Column("patch", sa.String(length=300), nullable=True))
        for name in ("date", "event", "patch"):
            batch.create_index(f"ix_matches_{name}", [name])
    op.drop_index("ix_stages_tournament_id", table_name="stages")
    op.drop_table("stages")
    op.drop_index("ix_tournaments_season", table_name="tournaments")
    op.drop_table("tournaments")
    op.drop_table("dataset_revisions")
