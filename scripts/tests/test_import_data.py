"""Import an artificial build into an empty migrated database: SQLite, or PostgreSQL in CI."""

import hashlib
import json
import os
import sys
from uuid import uuid4

import joblib
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.core.config import settings
from backend.app.core.database import create_database_engine
from backend.app.models import (
    DatasetRevision,
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    PlayerSeasonSummary,
    PlayerSummary,
    Round,
    RoundPrediction,
    Stage,
    Team,
    Tournament,
)
from backend.app.repositories.release import verified_import_counts
from ml.preprocessing.vct_build import build, generated_id, write
from ml.tests.vct_dataset import Dataset, regulation
from scripts import import_data

OVERTIME = "AB" * 12 + "AA"
VERSION = "v1-import-test"


@pytest.fixture
def database(tmp_path, monkeypatch):
    """An empty database at the head migration, with the importer pointed at it."""
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'import.db'}"
    admin = None
    if make_url(url).get_backend_name() == "postgresql":
        assert make_url(url).database == "impactai_test"
        schema = "import_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        url = (
            make_url(url)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
    engine = create_database_engine(url)
    try:
        monkeypatch.setattr(settings, "database_url", url)
        command.upgrade(Config("alembic.ini"), "head")
        monkeypatch.setattr(import_data, "engine", engine)
        yield engine
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            admin.dispose()


def dataset(root):
    """Three seasons. One map has no economy, one no damage, one player no ID anywhere."""
    data = Dataset(root)
    data.add_map(2022, 50, 501, regulation(13, 7), map_name="Bind", stage="Group Stage")
    data.add_map(2022, 50, 502, OVERTIME, map_name="Haven", stage="Group Stage")
    # The final's page was created first: lower Match ID, played after the semifinal.
    data.add_map(2024, 70, 701, regulation(13, 5), match_type="Grand Final", team_b="Gamma")
    data.add_map(2024, 71, 711, OVERTIME, economy="regulation", loadouts=(7000, 12000))
    bare = data.add_map(2025, 80, 801, regulation(13, 9), economy=None, kills_stats=False)
    for row in data.table(2025, "overview"):
        if row["Match Name"] == bare["Match Name"]:
            row.update({"Average Damage Per Round": "", "Average Combat Score": ""})
    for season in (2022, 2024, 2025):
        data.player_ids[(season, "Alpha 1")] = None
    return data


@pytest.fixture
def built(tmp_path):
    output = tmp_path / "normalized"
    report = write(*build(dataset(tmp_path / "vct").write()), output)
    return output, report


def table_counts(engine):
    with engine.connect() as db:
        return import_data.observation_counts(db)


def test_observations_arrive_as_the_build_wrote_them(database, built, capsys):
    output, report = built
    counts = import_data.import_observations(output)
    assert counts == report["rows"] == table_counts(database)
    assert counts["games"] == 5 and counts["rounds"] == 20 + 26 + 18 + 26 + 22
    assert "Verified observations" in capsys.readouterr().out
    with Session(database) as db:
        recorded = db.scalars(select(DatasetRevision)).one()
        assert recorded.revision == report["revision"]
        assert recorded.rows == report["rows"] and recorded.table_hashes == report["table_hashes"]

        assert db.scalars(select(Tournament.season).order_by(Tournament.id)).all() == [
            2022,
            2024,
            2025,
        ]
        stage = db.scalars(select(Stage).where(Stage.name == "Group Stage")).one()
        assert (stage.tournament_id, stage.source_id) == (2022, 1)

        series = db.scalars(select(Match).order_by(Match.sequence)).all()
        assert [(m.id, m.sequence, m.season, m.split) for m in series] == [
            (50, 1, 2022, "train"),
            (71, 2, 2024, "train"),
            (70, 3, 2024, "train"),
            (80, 4, 2025, "validation"),
        ]
        assert [m.bracket_round for m in series] == ["Semifinals"] * 2 + [
            "Grand Final",
            "Semifinals",
        ]
        assert series[0].stage_id == stage.id and series[0].tournament_id == 2022
        assert not hasattr(Match, "date") and not hasattr(Match, "patch")

        games = db.scalars(select(Game).order_by(Game.sequence)).all()
        assert [(g.id, g.sequence, g.map_number) for g in games] == [
            (501, 1, 1),
            (502, 2, 2),
            (711, 3, 1),
            (701, 4, 1),
            (801, 5, 1),
        ]
        haven = games[1]
        assert (haven.team1_name, haven.team2_name, haven.map) == ("Alpha", "Beta", "Haven")
        assert (haven.team1_score, haven.team2_score, haven.num_rounds) == (14, 12, 26)
        assert (haven.winner_side, haven.outcome_reliable, haven.team1_first_side) == (
            1,
            True,
            "attack",
        )
        assert db.get(Team, haven.team2_id).name == "Beta"


def test_rounds_keep_sides_win_methods_and_economy_or_nothing(database, built):
    import_data.import_observations(built[0])
    with Session(database) as db:
        rounds = db.scalars(select(Round).where(Round.game_id == 711).order_by(Round.number)).all()
        assert [r.team1_side for r in rounds] == ["attack"] * 12 + ["defend"] * 12 + [
            "attack",
            "defend",
        ]
        assert [r.team1_won for r in rounds] == [True, False] * 12 + [True, True]
        assert (rounds[0].win_type, rounds[1].win_type) == ("boom", "defuse")
        assert (rounds[25].team1_pre_score, rounds[25].team2_pre_score) == (13, 12)
        first = rounds[0]
        assert (first.team1_loadout_value, first.team2_loadout_value) == (7000, 12000)
        assert (first.team1_remaining_credits, first.team2_remaining_credits) == (700, 1200)
        assert (first.team1_buy_class, first.team2_buy_class) == ("semi-eco", "semi-buy")
        # The file stops at round 24 from 2023: overtime has no economy, and no zeros.
        for late in rounds[24:]:
            assert late.team1_loadout_value is None and late.team2_remaining_credits is None
            assert late.team1_buy_class is None and late.team2_buy_class is None
        without = select(func.count()).where(Round.game_id == 801)
        assert db.scalar(without.where(Round.team1_loadout_value.is_(None))) == 22
        assert db.scalar(select(func.count()).where(Round.team1_loadout_value == 0)) == 0


def test_scoreboard_rows_keep_missing_statistics_missing(database, built):
    import_data.import_observations(built[0])
    made = generated_id("player", "Alpha 1")
    with Session(database) as db:
        assert db.get(Player, made).source_id is None
        listed = db.scalars(select(Player).where(Player.name == "Alpha 2")).one()
        assert listed.source_id == listed.id
        row = db.get(GamePlayer, (501, made))
        assert (row.team_side, row.agent, row.team_won) == (1, "jett", True)
        assert (row.kills, row.deaths, row.assists, row.acs, row.adr) == (15, 12, 4, 210, 140)
        assert (row.first_kills, row.first_deaths) == (2, 1)
        assert db.get(Game, 501).team1_id == row.team_id
        assert row.stats["PlayerName"] == "Alpha 1" and row.stats["HS_Percent"] == 0.25
        assert (row.stats["Num_2Ks"], row.stats["Num_3Ks"], row.stats["Plants"]) == (3, 0, 2)
        bare = db.get(GamePlayer, (801, made))
        assert (bare.kills, bare.acs, bare.adr, bare.first_kills) == (15, None, None, 2)
        assert bare.stats["ADR"] is None and bare.stats["Num_2Ks"] is None
        loser = db.scalars(select(GamePlayer).where(GamePlayer.game_id == 501)).all()
        assert sorted(p.team_won for p in loser) == [False] * 5 + [True] * 5


def test_importing_the_same_build_again_changes_nothing(database, built, monkeypatch, capsys):
    output, report = built
    import_data.import_observations(output)
    monkeypatch.setattr(import_data, "upsert", lambda *args: pytest.fail("Rows were complete"))
    assert import_data.import_observations(output) == report["rows"]
    assert "Observations already imported" in capsys.readouterr().out
    assert table_counts(database) == report["rows"]


def test_another_build_is_refused_and_the_database_is_left_alone(database, built, tmp_path):
    output, report = built
    import_data.import_observations(output)
    other = dataset(tmp_path / "other")
    other.add_map(2025, 81, 811, regulation(13, 2), team_b="Delta")
    changed = tmp_path / "changed"
    assert write(*build(other.write()), changed)["revision"] != report["revision"]
    with pytest.raises(ValueError, match="another dataset build"):
        import_data.import_observations(changed)
    assert table_counts(database) == report["rows"]
    with Session(database) as db:
        assert db.scalars(select(DatasetRevision.revision)).all() == [report["revision"]]


def test_an_interrupted_import_leaves_nothing_behind(database, built, monkeypatch):
    output, report = built
    original = import_data.upsert

    def interrupt(conn, model, records):
        if model is Round:
            raise InterruptedError("Interrupted before the rounds")
        original(conn, model, records)

    with monkeypatch.context() as patch:
        patch.setattr(import_data, "upsert", interrupt)
        with pytest.raises(InterruptedError):
            import_data.import_observations(output)
    assert not any(table_counts(database).values())

    def incomplete(conn, model, records):
        original(conn, model, records[:-1] if model is Round else records)

    with monkeypatch.context() as patch:
        patch.setattr(import_data, "upsert", incomplete)
        with pytest.raises(ValueError, match="Observation import is incomplete"):
            import_data.import_observations(output)
    assert not any(table_counts(database).values())
    assert import_data.import_observations(output) == report["rows"]


def test_a_build_that_changed_on_disk_is_refused(database, built):
    output, _ = built
    with (output / "games.csv").open("a") as handle:
        handle.write("\n")
    with pytest.raises(ValueError, match="games.csv does not match"):
        import_data.import_observations(output)
    assert not any(table_counts(database).values())


def test_rows_without_a_recorded_build_are_refused(database, built):
    with database.begin() as db:
        db.execute(Team.__table__.insert(), {"id": 1, "name": "stray"})
    with pytest.raises(ValueError, match="no record of where they came from"):
        import_data.import_observations(built[0])


def write_artifact(root, version, revision, counts, tables):
    """The files a trained version consists of, with one prediction per observation."""
    directory = root / version
    directory.mkdir(parents=True)
    joblib.dump({"version": version}, directory / "bundle.joblib")
    (directory / "metrics.json").write_text(json.dumps({"version": version}))
    (directory / "audit.json").write_text(json.dumps({"counts": counts}))
    (directory / "feature-schema.json").write_text("{}")
    with (directory / "player-predictions.jsonl").open("w") as handle:
        for number, row in enumerate(tables["game_players"].itertuples()):
            item = {
                "game_id": int(row.GameID),
                "player_id": int(row.PlayerID),
                "model_version": version,
                "score": float(number % 100),
                "percentile": 50.0,
                "association_probability": 0.5,
            }
            handle.write(json.dumps(item) + "\n")
    rounds = tables["rounds"]
    pd.DataFrame(
        {
            "game_id": rounds.GameID.astype("int64"),
            "round_number": rounds.RoundNumber.astype("int64"),
            "probability": 0.5,
        }
    ).to_parquet(directory / "round-predictions.parquet")
    names = [path.name for path in directory.iterdir()]
    hashes = {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in names}
    manifest = {"version": version, "source_revision": revision, "sha256": hashes}
    (directory / "manifest.json").write_text(json.dumps(manifest))


@pytest.fixture
def trained(database, built, tmp_path, monkeypatch):
    """Observations imported, and a version whose predictions cover every one of them."""
    output, report = built
    import_data.import_observations(output)
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(settings, "artifact_dir", artifacts)
    counts = {
        "games": report["rows"]["games"],
        "players": report["rows"]["game_players"],
        "rounds": report["rows"]["rounds"],
    }
    tables, _ = import_data.load(output)
    write_artifact(artifacts, VERSION, report["revision"], counts, tables)
    return artifacts, report, counts, tables


def test_a_version_brings_predictions_and_player_totals_for_the_new_shape(database, trained):
    artifacts, _, counts, _ = trained
    import_data.import_version(VERSION)
    assert not (artifacts / "current.json").exists()
    made = generated_id("player", "Alpha 1")
    with Session(database) as db:
        verified = verified_import_counts(db, VERSION, counts)
        assert verified == {
            "games": 5,
            "player_records": 50,
            "rounds": 112,
            "impact_predictions": 50,
            "round_predictions": 112,
            "player_summary_games": 50,
            "player_season_summary_games": 50,
        }
        summaries = db.scalars(select(PlayerSummary).order_by(PlayerSummary.rank)).all()
        assert [s.rank for s in summaries] == list(range(1, 16))
        # Alpha's five played all five maps; Beta's four of them; Gamma's one.
        assert [s.games for s in summaries] == [5] * 5 + [4] * 5 + [1] * 5
        alpha = db.get(PlayerSummary, (VERSION, made))
        # Four of the five maps have a combat score; the average is over those four.
        assert (alpha.games, alpha.acs, alpha.adr, alpha.kills, alpha.deaths) == (
            5,
            210,
            140,
            75,
            60,
        )
        assert db.scalar(select(ModelVersion.manifest))["source_revision"]


def test_a_version_brings_player_totals_for_each_season(database, trained):
    import_data.import_version(VERSION)
    made = generated_id("player", "Alpha 1")
    season = PlayerSeasonSummary
    with Session(database) as db:
        # Alpha and Beta played 2022 and 2025; Gamma only one map of 2024.
        per_season = db.execute(
            select(season.season, func.count(), func.sum(season.games))
            .group_by(season.season)
            .order_by(season.season)
        ).all()
        assert [tuple(row) for row in per_season] == [
            (2022, 10, 20),
            (2024, 15, 20),
            (2025, 10, 10),
        ]
        ranked = db.scalars(select(season).where(season.season == 2024).order_by(season.rank)).all()
        assert [s.rank for s in ranked] == list(range(1, 16))
        assert [s.games for s in ranked] == [2] * 5 + [1] * 10
        alpha = db.get(season, (VERSION, 2024, made))
        assert (alpha.games, alpha.acs, alpha.adr, alpha.kills, alpha.deaths) == (
            2,
            210,
            140,
            30,
            24,
        )
        # The one map of 2025 has no combat score or damage: that season's averages are empty.
        alpha = db.get(season, (VERSION, 2025, made))
        assert (alpha.games, alpha.acs, alpha.adr, alpha.kills, alpha.deaths) == (
            1,
            None,
            None,
            15,
            12,
        )
        assert db.get(season, (VERSION, 2023, made)) is None


def test_player_totals_are_empty_not_zero_when_no_game_has_the_statistic(database, trained):
    import_data.import_version(VERSION)
    with database.begin() as db:
        db.execute(GamePlayer.__table__.update().values(acs=None))
        import_data.rebuild_player_summaries(db, VERSION)
    with Session(database) as db:
        assert db.scalars(select(PlayerSummary.acs).distinct()).all() == [None]
        assert db.scalar(select(func.min(PlayerSummary.adr))) == 140


def test_a_version_import_can_be_repeated_repaired_and_activated(database, trained, monkeypatch):
    artifacts, _, counts, _ = trained
    import_data.import_version(VERSION)
    with monkeypatch.context() as patch:
        patch.setattr(import_data, "import_predictions", lambda *a: pytest.fail("Rows complete"))
        with monkeypatch.context() as complete:
            # Importing a complete version again writes nothing, the totals included.
            complete.setattr(
                import_data, "rebuild_player_summaries", lambda *a: pytest.fail("Totals complete")
            )
            complete.setattr(
                import_data, "refresh_query_statistics", lambda *a: pytest.fail("Nothing changed")
            )
            import_data.import_version(VERSION)
        # A database imported before a summary table existed: only the totals are rebuilt.
        for summary in (PlayerSummary, PlayerSeasonSummary):
            with database.begin() as db:
                db.execute(delete(summary))
            with Session(database) as db:
                assert verified_import_counts(db, VERSION, counts) is None
            import_data.import_version(VERSION)
            with Session(database) as db:
                assert verified_import_counts(db, VERSION, counts) is not None
    with database.begin() as db:
        db.execute(delete(RoundPrediction).where(RoundPrediction.round_number == 1))
    monkeypatch.setattr(sys, "argv", ["scripts.import_data", "--version", VERSION, "--activate"])
    import_data.main()
    assert json.loads((artifacts / "current.json").read_text()) == {"version": VERSION}
    with Session(database) as db:
        assert verified_import_counts(db, VERSION, counts) is not None
        assert db.scalar(select(func.count()).select_from(ImpactPrediction)) == 50
    monkeypatch.setattr(sys, "argv", ["scripts.import_data"])
    import_data.main()  # no arguments: the active version again


def test_a_version_trained_on_another_build_is_refused(database, trained):
    artifacts, report, counts, tables = trained
    write_artifact(artifacts, "v1-other-build", "0" * 64, counts, tables)
    with pytest.raises(ValueError, match="do not match the imported dataset"):
        import_data.import_version("v1-other-build")
    # A version trained before builds were recorded has no source_revision at all.
    write_artifact(artifacts, "v1-old", report["revision"], counts, tables)
    manifest = json.loads((artifacts / "v1-old" / "manifest.json").read_text())
    del manifest["source_revision"]
    (artifacts / "v1-old" / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="do not match the imported dataset"):
        import_data.import_version("v1-old")
    fewer = {**counts, "rounds": counts["rounds"] - 1}
    write_artifact(artifacts, "v1-fewer", report["revision"], fewer, tables)
    with pytest.raises(ValueError, match="do not match the imported dataset"):
        import_data.import_version("v1-fewer")
    with Session(database) as db:
        assert db.scalars(select(ModelVersion.id)).all() == []


def test_a_version_needs_observations_first(database, built, tmp_path, monkeypatch):
    output, report = built
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(settings, "artifact_dir", artifacts)
    tables, _ = import_data.load(output)
    write_artifact(artifacts, VERSION, report["revision"], {}, tables)
    with pytest.raises(ValueError, match="No observations"):
        import_data.import_version(VERSION)


def test_command_imports_observations_without_needing_a_model(database, built, monkeypatch):
    output, report = built
    monkeypatch.setattr(settings, "artifact_dir", output / "no-artifacts")
    monkeypatch.setattr(sys, "argv", ["scripts.import_data", "--observations", str(output)])
    import_data.main()
    assert table_counts(database) == report["rows"]
    monkeypatch.setattr(sys, "argv", ["scripts.import_data", "--activate"])
    with pytest.raises(SystemExit):
        import_data.main()


def test_migration_refuses_a_database_that_holds_another_datasets_observations(
    tmp_path, monkeypatch
):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    monkeypatch.setattr(settings, "database_url", url)
    config = Config("alembic.ini")
    command.upgrade(config, "c4e2a9d7f1b3")
    engine = create_engine(url)
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO teams (id, name) VALUES (1, 'old')")
    with pytest.raises(RuntimeError, match="table teams has rows.*new, empty database"):
        command.upgrade(config, "head")
    with engine.begin() as db:
        # Nothing was changed: the old columns are still there.
        assert db.exec_driver_sql("SELECT date, event, patch FROM matches").all() == []
        db.exec_driver_sql("DELETE FROM teams")
    command.upgrade(config, "head")
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO teams (id, name) VALUES (1, 'new')")
    with pytest.raises(RuntimeError, match="Cannot downgrade to the old dataset schema"):
        command.downgrade(config, "c4e2a9d7f1b3")
    engine.dispose()
