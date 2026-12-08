"""Validated, transactional, idempotent imports. No source data is replaced or fabricated.

Two things are imported, in this order:

    python -m scripts.import_data --observations data/normalized
    python -m scripts.import_data --version v1-... [--activate]

Observations are the tables scripts.build_vct wrote from the VCT dataset. A database holds the
observations of one build: importing the same build again changes nothing, and another build
is refused. A model version brings the predictions made for those observations; it is refused
unless it was trained on the same build. With no arguments the active version is imported
again, which repairs or repeats an earlier import.
"""

import argparse
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.app.core.config import settings
from backend.app.core.database import engine
from backend.app.models import (
    DatasetRevision,
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    Round,
    RoundPrediction,
    Stage,
    Team,
    Tournament,
)
from backend.app.repositories.analytics import rebuild_player_summaries
from backend.app.repositories.release import verified_import_counts
from ml.models.inference import artifact_directory, load_bundle
from ml.preprocessing.vct_build import load

# Build table -> database table, parents before the tables that refer to them.
OBSERVATIONS = {
    "tournaments": Tournament,
    "stages": Stage,
    "matches": Match,
    "teams": Team,
    "players": Player,
    "games": Game,
    "game_players": GamePlayer,
    "rounds": Round,
}
# Build column -> database column, for the tables that are copied column by column.
COPIED = {
    "tournaments": {"TournamentID": "id", "Season": "season", "Tournament": "name"},
    "stages": {
        "StageID": "id",
        "TournamentID": "tournament_id",
        "Stage": "name",
        "SourceStageID": "source_id",
    },
    "matches": {
        "MatchID": "id",
        "Season": "season",
        "TournamentID": "tournament_id",
        "StageID": "stage_id",
        "MatchType": "bracket_round",
        "Sequence": "sequence",
        "Split": "split",
    },
    "teams": {"TeamID": "id", "Team": "name", "SourceTeamID": "source_id"},
    "players": {"PlayerID": "id", "PlayerName": "name", "SourcePlayerID": "source_id"},
    "games": {
        "GameID": "id",
        "MatchID": "match_id",
        "Map": "map",
        "Team1ID": "team1_id",
        "Team2ID": "team2_id",
        "Team1": "team1_name",
        "Team2": "team2_name",
        "Team1_Rounds": "team1_score",
        "Team2_Rounds": "team2_score",
        "NumRounds": "num_rounds",
        "GameWinnerSide": "winner_side",
        "Sequence": "sequence",
        "MapNumber": "map_number",
        "Team1_FirstSide": "team1_first_side",
    },
    "rounds": {
        "GameID": "game_id",
        "RoundNumber": "number",
        "Team1_PreScore": "team1_pre_score",
        "Team2_PreScore": "team2_pre_score",
        "Team1_Side": "team1_side",
        "Team1_RoundWon": "team1_won",
        "WinType_POST_ROUND": "win_type",
        "Team1_LoadoutValue": "team1_loadout_value",
        "Team2_LoadoutValue": "team2_loadout_value",
        "Team1_RemainingCredits": "team1_remaining_credits",
        "Team2_RemainingCredits": "team2_remaining_credits",
        "Team1_BuyClass": "team1_buy_class",
        "Team2_BuyClass": "team2_buy_class",
    },
}
PLAYER_COLUMNS = {
    "GameID": "game_id",
    "PlayerID": "player_id",
    "TeamSide": "team_side",
    "Agent": "agent",
    "Kills": "kills",
    "Deaths": "deaths",
    "Assists": "assists",
    "ACS": "acs",
    "ADR": "adr",
    "FirstKills": "first_kills",
    "FirstDeaths": "first_deaths",
}


def upsert(connection, model, records):
    if not records:
        return
    insert = pg_insert if connection.dialect.name == "postgresql" else sqlite_insert
    statement = insert(model.__table__).on_conflict_do_nothing()
    for start in range(0, len(records), 5000):
        connection.execute(statement, records[start : start + 5000])


def clean_records(frame):
    """Rows as plain Python values; a missing value becomes None, never NaN or zero."""
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def lock_imports(connection):
    # Imports run one at a time, so two cannot both find the database empty.
    if connection.dialect.name == "postgresql":
        connection.execute(text("LOCK TABLE dataset_revisions IN SHARE ROW EXCLUSIVE MODE"))
        connection.execute(text("LOCK TABLE model_versions IN SHARE ROW EXCLUSIVE MODE"))
    else:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def refresh_query_statistics(connection, tables=None):
    if connection.dialect.name == "sqlite" or tables is None:
        # Fresh imports need cardinalities so joins choose the covering indexes.
        connection.execute(text("ANALYZE"))
    else:
        # Rebuilt rows are read right after activation, before autovacuum analyzes them.
        for table in tables:
            connection.execute(text(f"ANALYZE {table}"))


def activate_version(pointer: Path, version: str):
    # Readers see either the old or the complete new pointer, including during a restart.
    with TemporaryDirectory(dir=pointer.parent) as staging:
        temporary = Path(staging) / pointer.name
        with temporary.open("w") as handle:
            json.dump({"version": version}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(pointer)


def observation_counts(connection):
    return {
        name: connection.scalar(select(func.count()).select_from(model))
        for name, model in OBSERVATIONS.items()
    }


def observation_records(tables):
    """{build table: rows for its database table}. Nothing is derived except what follows
    from the build: a player's team, and the outcome every kept map is known to have."""
    records = {}
    for name, columns in COPIED.items():
        frame = tables[name][list(columns)].rename(columns=columns)
        if name == "rounds":
            frame = frame.assign(team1_won=frame.team1_won.astype(bool))
        if name == "games":
            # The build keeps only maps whose final score is a finished map.
            frame = frame.assign(outcome_reliable=True)
        records[name] = clean_records(frame)
    games = tables["games"].set_index("GameID")
    board = tables["game_players"]
    team1 = board.GameID.map(games.Team1ID)
    team2 = board.GameID.map(games.Team2ID)
    rows = board[list(PLAYER_COLUMNS)].rename(columns=PLAYER_COLUMNS)
    rows = rows.assign(
        team_id=team1.where(board.TeamSide == 1, team2), team_won=board.TeamWon.astype(bool)
    )
    records["game_players"] = [
        {**row, "stats": stats}
        for row, stats in zip(clean_records(rows), clean_records(board), strict=True)
    ]
    return {name: records[name] for name in OBSERVATIONS}


def import_observations(directory):
    """Import one build's tables, or confirm they are already there. Returns the row counts."""
    started = time.perf_counter()
    tables, report = load(directory)
    with engine.begin() as conn:
        lock_imports(conn)
        recorded = conn.scalars(select(DatasetRevision.revision)).all()
        counts = observation_counts(conn)
        if recorded and recorded != [report["revision"]]:
            raise ValueError(
                "Database holds observations of another dataset build. Use a new database; "
                "observations will not be silently overwritten."
            )
        if not recorded and any(counts.values()):
            raise ValueError("Database has observations but no record of where they came from")
        if recorded and counts == report["rows"]:
            print(f"Observations already imported: build {report['revision'][:12]}")
            return counts
        for name, records in observation_records(tables).items():
            upsert(conn, OBSERVATIONS[name], records)
            print(f"Imported {name}: {len(records)} rows", flush=True)
        upsert(
            conn,
            DatasetRevision,
            [
                {
                    "revision": report["revision"],
                    "rows": report["rows"],
                    "table_hashes": report["table_hashes"],
                }
            ],
        )
        counts = observation_counts(conn)
        if counts != report["rows"]:
            raise ValueError("Observation import is incomplete")
        refresh_query_statistics(conn)
    print(
        f"Verified observations: build {report['revision'][:12]} "
        f"in {time.perf_counter() - started:.1f} s"
    )
    return counts


def import_version(version, activate=False):
    directory = artifact_directory(settings.artifact_dir, version)
    _, manifest = load_bundle(directory)
    artifact_audit = json.loads((directory / "audit.json").read_text())
    metrics = json.loads((directory / "metrics.json").read_text())
    if metrics["version"] != version:
        raise ValueError("Metrics version does not match candidate")
    with engine.begin() as conn:
        lock_imports(conn)
        revision = conn.scalar(select(DatasetRevision.revision))
        if revision is None:
            raise ValueError(
                "No observations. Run python -m scripts.import_data --observations first."
            )
        counts = observation_counts(conn)
        expected = {
            "games": counts["games"],
            "players": counts["game_players"],
            "rounds": counts["rounds"],
        }
        if manifest.get("source_revision") != revision or artifact_audit["counts"] != expected:
            raise ValueError("Training artifacts do not match the imported dataset")
        existing = conn.scalar(select(ModelVersion.manifest).where(ModelVersion.id == version))
        if existing is not None and existing != manifest:
            raise ValueError("An imported version already has a different artifact manifest")
        if existing is None or verified_import_counts(conn, version, expected) is None:
            if existing is not None:
                # The records may be complete with only per-player summaries missing or stale.
                rebuild_player_summaries(conn, version)
            if verified_import_counts(conn, version, expected) is None:
                import_predictions(conn, directory, version, manifest, metrics)
                rebuild_player_summaries(conn, version)
                if verified_import_counts(conn, version, expected) is None:
                    raise ValueError("Candidate import is incomplete")
            # Only rebuilt rows need new statistics. A complete import is left untouched.
            refresh_query_statistics(conn, ["player_summaries", "player_season_summaries"])
    # A failed commit must leave the serving version untouched. A failure here is safe to retry.
    if activate:
        activate_version(settings.artifact_dir / "current.json", version)
        print(f"Activated {version}. Restart API processes to load this release.")
    else:
        print(f"Verified import: {version}")


def import_predictions(conn, directory, version, manifest, metrics):
    upsert(conn, ModelVersion, [{"id": version, "metrics": metrics, "manifest": manifest}])
    predictions = []
    with (directory / "player-predictions.jsonl").open() as handle:
        for line in handle:
            item = json.loads(line)
            if item["model_version"] != version:
                raise ValueError("Player prediction version does not match candidate")
            predictions.append(
                {
                    "game_id": item["game_id"],
                    "player_id": item["player_id"],
                    "version": version,
                    "score": item["score"],
                    "percentile": item["percentile"],
                    "association_probability": item["association_probability"],
                    "detail": item,
                }
            )
    upsert(conn, ImpactPrediction, predictions)
    upsert(
        conn,
        RoundPrediction,
        [
            {**row, "version": version}
            for row in clean_records(pd.read_parquet(directory / "round-predictions.parquet"))
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--observations", type=Path, help="Import the tables scripts.build_vct wrote here."
    )
    parser.add_argument("--version", help="Import this candidate; defaults to the active version.")
    parser.add_argument(
        "--activate", action="store_true", help="Switch to --version after verified import."
    )
    args = parser.parse_args()
    if args.activate and not args.version:
        parser.error("--activate requires an explicit --version")
    if args.observations:
        import_observations(args.observations)
    version = args.version
    if version is None:
        if args.observations:
            return
        pointer = settings.artifact_dir / "current.json"
        if not pointer.exists():
            parser.error("No active version. Use --version VERSION --activate after training.")
        version = json.loads(pointer.read_text())["version"]
    import_version(version, args.activate)


if __name__ == "__main__":
    main()
