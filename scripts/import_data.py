"""Validated, transactional, idempotent imports. No source data is replaced or fabricated."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.app.core.config import settings
from backend.app.core.database import engine
from backend.app.models import (
    Game,
    GamePlayer,
    ImpactPrediction,
    Match,
    ModelVersion,
    Player,
    Round,
    RoundPrediction,
    Team,
)
from backend.app.repositories.analytics import rebuild_player_summaries
from backend.app.repositories.release import verified_import_counts
from ml.models.inference import artifact_directory, load_bundle
from ml.preprocessing.audit import audit, load_data


def upsert(connection, model, records):
    if not records:
        return
    table = model.__table__
    insert = pg_insert if connection.dialect.name == "postgresql" else sqlite_insert
    for start in range(0, len(records), 500):
        statement = insert(table).values(records[start : start + 500])
        connection.execute(statement.on_conflict_do_nothing())


def clean_records(frame):
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def refresh_query_statistics(connection):
    if connection.dialect.name == "sqlite":
        # Fresh imports need cardinalities so summary joins choose covering indexes.
        connection.execute(text("ANALYZE"))
    else:
        # Rebuilt summaries are read right after activation, before autovacuum analyzes them.
        connection.execute(text("ANALYZE player_summaries"))


def activate_version(pointer: Path, version: str):
    # Readers see either the old or the complete new pointer, including during a restart.
    with TemporaryDirectory(dir=pointer.parent) as staging:
        temporary = Path(staging) / pointer.name
        with temporary.open("w") as handle:
            json.dump({"version": version}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(pointer)


def import_version(version, activate=False):
    directory = artifact_directory(settings.artifact_dir, version)
    _, manifest = load_bundle(directory)
    frames = load_data(settings.data_dir)
    report = audit(frames, settings.data_dir)
    if report["errors"]:
        raise ValueError(report["errors"])
    artifact_audit = json.loads((directory / "audit.json").read_text())
    if (
        manifest["source_hashes"] != report["source_hashes"]
        or artifact_audit["counts"] != report["counts"]
    ):
        raise ValueError("Training artifacts do not match the source dataset")
    metrics = json.loads((directory / "metrics.json").read_text())
    if metrics["version"] != version:
        raise ValueError("Metrics version does not match candidate")
    with engine.begin() as conn:
        # Serialize source-revision checks even on an initially empty database.
        if conn.dialect.name == "postgresql":
            conn.execute(text("LOCK TABLE model_versions IN SHARE ROW EXCLUSIVE MODE"))
        else:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        prior_manifests = conn.execute(select(ModelVersion.manifest)).scalars().all()
        if any(m["source_hashes"] != report["source_hashes"] for m in prior_manifests):
            raise ValueError(
                "Database contains another source revision. Use a new database or an explicit source migration; observations will not be silently overwritten."
            )
        existing = conn.scalar(select(ModelVersion.manifest).where(ModelVersion.id == version))
        if existing is not None and existing != manifest:
            raise ValueError("An imported version already has a different artifact manifest")
        if existing is None or verified_import_counts(conn, version, report["counts"]) is None:
            if existing is not None:
                # The records may be complete with only per-player summaries missing or stale.
                rebuild_player_summaries(conn, version)
            if verified_import_counts(conn, version, report["counts"]) is None:
                import_rows(conn, directory, version, frames, report, manifest, metrics)
                rebuild_player_summaries(conn, version)
                if verified_import_counts(conn, version, report["counts"]) is None:
                    raise ValueError("Candidate import is incomplete")
        refresh_query_statistics(conn)
    # A failed commit must leave the serving version untouched. A failure here is safe to retry.
    if activate:
        activate_version(settings.artifact_dir / "current.json", version)
        print(f"Activated {version}. Restart API processes to load this release.")
    else:
        print(f"Verified import: {version}")


def import_rows(conn, directory, version, frames, report, manifest, metrics):
    g, p, r = (frames[k] for k in ["games", "players", "rounds"])
    unreliable = set(report["unreliable_outcome_game_ids"])
    games_by_id = g.set_index("GameID")
    upsert(
        conn,
        Match,
        [
            {
                "id": int(row.MatchID),
                "date": row.Date.to_pydatetime(),
                "patch": None if pd.isna(row.Patch) else row.Patch,
                "event": row.EventName,
                "split": row.Split,
            }
            for row in g.drop_duplicates("MatchID").itertuples()
        ],
    )
    teams = {}
    for row in g.sort_values("Date").itertuples():
        teams[int(row.Team1ID)] = {"id": int(row.Team1ID), "name": row.Team1}
        teams[int(row.Team2ID)] = {"id": int(row.Team2ID), "name": row.Team2}
    upsert(conn, Team, list(teams.values()))
    upsert(
        conn,
        Player,
        [
            {"id": int(row.PlayerID), "name": row.PlayerName}
            for row in p.sort_values("Date").drop_duplicates("PlayerID", keep="last").itertuples()
        ],
    )
    upsert(
        conn,
        Game,
        [
            {
                "id": row["GameID"],
                "match_id": row["MatchID"],
                "map": row["Map"],
                "team1_id": row["Team1ID"],
                "team2_id": row["Team2ID"],
                "team1_name": row["Team1"],
                "team2_name": row["Team2"],
                "team1_score": row["Team1_Rounds"],
                "team2_score": row["Team2_Rounds"],
                "num_rounds": row["NumRounds"],
                "winner_side": None if row["GameID"] in unreliable else row["GameWinnerSide"],
                "outcome_reliable": row["GameID"] not in unreliable,
                "raw": row,
            }
            for row in clean_records(g)
        ],
    )
    player_rows = []
    for row in clean_records(p):
        player_rows.append(
            {
                "game_id": row["GameID"],
                "player_id": row["PlayerID"],
                "team_id": int(games_by_id.loc[row["GameID"], f"Team{row['TeamSide']}ID"]),
                "team_side": row["TeamSide"],
                "agent": row["Agent"],
                "team_won": None if row["GameID"] in unreliable else bool(row["TeamWon"]),
                **{
                    a: row[b]
                    for a, b in {
                        "kills": "Kills",
                        "deaths": "Deaths",
                        "assists": "Assists",
                        "acs": "ACS",
                        "adr": "ADR",
                        "first_kills": "FirstKills",
                        "first_deaths": "FirstDeaths",
                    }.items()
                },
                "stats": row,
            }
        )
    upsert(conn, GamePlayer, player_rows)
    print("Imported games and players", flush=True)
    upsert(
        conn,
        Round,
        [
            {
                "game_id": row["GameID"],
                "number": row["RoundNumber"],
                "team1_pre_score": row["Team1_PreScore"],
                "team2_pre_score": row["Team2_PreScore"],
                "team1_side": row["Team1_Side"],
                "team1_won": bool(row["Team1_RoundWon"]),
                "win_type": row["WinType_POST_ROUND"],
                "raw": row,
            }
            for row in clean_records(r)
        ],
    )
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="Import this candidate; defaults to the active version.")
    parser.add_argument(
        "--activate", action="store_true", help="Switch to --version after verified import."
    )
    args = parser.parse_args()
    if args.activate and not args.version:
        parser.error("--activate requires an explicit --version")
    version = args.version
    if version is None:
        pointer = settings.artifact_dir / "current.json"
        if not pointer.exists():
            parser.error("No active version. Use --version VERSION --activate after training.")
        version = json.loads(pointer.read_text())["version"]
    import_version(version, args.activate)


if __name__ == "__main__":
    main()
