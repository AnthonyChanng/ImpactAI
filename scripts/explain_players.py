"""Capture the query plans behind GET /api/players with the statements the endpoint executes.

On PostgreSQL each statement runs once to warm caches, then under EXPLAIN (ANALYZE, BUFFERS,
SETTINGS). On SQLite the script records EXPLAIN QUERY PLAN and a wall-clock time instead.

    python -m scripts.explain_players --output docs/perf/players_before.txt

`make explain-players OUT=...` runs it against the Docker Compose PostgreSQL database.
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from backend.app.core.config import settings
from backend.app.repositories.analytics import live_player_list_queries, player_list_queries
from scripts.bench_api import git_state


def active_version():
    return json.loads((settings.artifact_dir / "current.json").read_text())["version"]


def literal_sql(statement, dialect):
    return str(statement.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))


def endpoint_statements(version, q=None, agent=None, map_name=None, page=1, page_size=20):
    """The two statements GET /api/players runs for one request, in execution order."""
    total, rows = player_list_queries(version, q, agent, map_name)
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


def compare_with_live(connection, version):
    """Check the served listing against a fresh aggregation of every player record."""
    served_total, served_rows = player_list_queries(version)
    live_total, live_rows = live_player_list_queries(version)
    served = connection.execute(served_rows).mappings().all()
    live = connection.execute(live_rows).mappings().all()
    fields = ["games", "acs", "adr", "kills", "deaths", "score"]
    worst = {
        field: max((abs(a[field] - b[field]) for a, b in zip(served, live)), default=0.0)
        for field in fields
    }
    same_order = [row["id"] for row in served] == [row["id"] for row in live]
    totals = (connection.scalar(served_total), connection.scalar(live_total))
    return [
        "== served listing vs live aggregation (all players, listing order) ==",
        f"Rows: served {len(served)}, live {len(live)}; totals: served {totals[0]}, live {totals[1]}",
        f"Same player order: {same_order}",
        "Largest absolute difference: "
        + ", ".join(f"{field} {float(value):.3g}" for field, value in worst.items()),
    ]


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
