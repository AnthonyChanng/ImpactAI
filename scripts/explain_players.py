"""Capture the query plans behind GET /api/players with the statements the endpoint executes.

On PostgreSQL each statement runs once to warm caches, then under EXPLAIN (ANALYZE, BUFFERS,
SETTINGS). On SQLite the script records EXPLAIN QUERY PLAN and a wall-clock time instead.

    python -m scripts.explain_players --output docs/perf/players_before.txt
    python -m scripts.explain_players --season 2024 --compare-live

`--compare-live` checks the precomputed listings against a fresh aggregation of every player
record: all time, then each season in the database.

`make explain-players OUT=...` runs it against the Docker Compose PostgreSQL database.
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, select, text

from backend.app.core.config import settings
from backend.app.models import Match
from backend.app.repositories.analytics import live_player_list_queries, player_list_queries
from scripts.bench_api import git_state


def active_version():
    return json.loads((settings.artifact_dir / "current.json").read_text())["version"]


def literal_sql(statement, dialect):
    return str(statement.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


def endpoint_statements(
    version, q=None, agent=None, map_name=None, page=1, page_size=20, season=None
):
    """The two statements GET /api/players runs for one request, in execution order."""
    total, rows = player_list_queries(version, q, agent, map_name, season)
    return [("count", total), ("page", rows.offset((page - 1) * page_size).limit(page_size))]


def plan(connection, sql):
    if connection.dialect.name == "postgresql":
        connection.execute(text(sql)).all()
        lines = connection.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, SETTINGS) {sql}")).scalars()
        return "\n".join(lines)
    start = time.perf_counter()
    connection.execute(text(sql)).all()
    elapsed = (time.perf_counter() - start) * 1000
    rows = connection.execute(text(f"EXPLAIN QUERY PLAN {sql}")).all()
    return "\n".join(row[-1] for row in rows) + f"\nWall-clock execution: {elapsed:.3f} ms"


FIELDS = ["games", "acs", "adr", "kills", "deaths", "score"]


def compare_listing(connection, version, season=None):
    """One served listing against a fresh aggregation of every player record it covers.

    An average is NULL when none of a player's maps has the value, so NULL must meet NULL.
    Differences are taken where both sides have a number; a NULL on one side only is counted
    as a mismatch.
    """
    served_total, served_rows = player_list_queries(version, season=season)
    live_total, live_rows = live_player_list_queries(version, season=season)
    served = connection.execute(served_rows).mappings().all()
    live = connection.execute(live_rows).mappings().all()
    pairs = {field: [(a[field], b[field]) for a, b in zip(served, live)] for field in FIELDS}
    return {
        "rows": (len(served), len(live)),
        "totals": (connection.scalar(served_total), connection.scalar(live_total)),
        "same_order": [row["id"] for row in served] == [row["id"] for row in live],
        "worst": {
            field: max((abs(a - b) for a, b in values if None not in (a, b)), default=0.0)
            for field, values in pairs.items()
        },
        "null_both": {
            field: sum(a is None and b is None for a, b in values)
            for field, values in pairs.items()
        },
        "null_one_side": sum((a is None) != (b is None) for v in pairs.values() for a, b in v),
    }


def comparison_lines(result):
    rows, totals = result["rows"], result["totals"]
    nulls = {field: count for field, count in result["null_both"].items() if count}
    return [
        f"Rows: served {rows[0]}, live {rows[1]}; totals: served {totals[0]}, live {totals[1]}",
        f"Same player order: {result['same_order']}",
        "Largest absolute difference: "
        + ", ".join(f"{field} {float(value):.3g}" for field, value in result["worst"].items()),
        "NULL in both served and live: "
        + (", ".join(f"{field} {count}" for field, count in nulls.items()) or "none"),
        f"NULL on one side only: {result['null_one_side']}",
    ]


def compare_with_live(connection, version):
    """Check every precomputed listing: all time, then each season in the database."""
    lines = ["== served listing vs live aggregation (all players, listing order) =="]
    lines += comparison_lines(compare_listing(connection, version))
    for season in connection.scalars(select(Match.season).distinct().order_by(Match.season)):
        lines += ["", f"== season {season}: served listing vs live aggregation =="]
        lines += comparison_lines(compare_listing(connection, version, season))
    return lines


def server_version(connection):
    if connection.dialect.name == "postgresql":
        return "PostgreSQL " + connection.scalar(text("SHOW server_version"))
    return "SQLite " + connection.scalar(text("SELECT sqlite_version()"))


def report(engine, version, compare=False, **request):
    git = git_state()
    with engine.connect() as connection:
        lines = [
            "GET /api/players query plans",
            f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
            f"Command: {' '.join(['python -m scripts.explain_players', *sys.argv[1:]])}",
            f"Git SHA: {git['sha']}{' (uncommitted changes)' if git['dirty'] else ''}",
            f"Database: {server_version(connection)} at "
            f"{engine.url.render_as_string(hide_password=True)}",
            f"Model version: {version}",
            f"Request: {json.dumps(request, sort_keys=True)}",
        ]
        for name, statement in endpoint_statements(version, **request):
            sql = literal_sql(statement, connection.dialect)
            lines += ["", f"== {name} query ==", sql, "", plan(connection, sql)]
        if compare:
            lines += [""] + compare_with_live(connection, version)
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", default=settings.database_url)
    parser.add_argument("--version", help="Model version; defaults to the active version")
    parser.add_argument("--q")
    parser.add_argument("--agent")
    parser.add_argument("--map", dest="map_name")
    parser.add_argument("--season", type=int, help="Plans for the listing of one season")
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--page-size", type=int, default=20)
    parser.add_argument("--output", type=Path, help="Write here instead of standard output")
    parser.add_argument(
        "--compare-live",
        action="store_true",
        help="Also check every served row against a fresh aggregation of all player records",
    )
    args = parser.parse_args(argv)
    engine = create_engine(args.database_url)
    try:
        text_report = report(
            engine,
            args.version or active_version(),
            compare=args.compare_live,
            q=args.q,
            agent=args.agent,
            map_name=args.map_name,
            season=args.season,
            page=args.page,
            page_size=args.page_size,
        )
    finally:
        engine.dispose()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text_report)
        print(f"Saved {args.output}")
    else:
        print(text_report, end="")


if __name__ == "__main__":
    main()
