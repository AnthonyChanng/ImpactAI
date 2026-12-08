"""Plan captures explain exactly the statements GET /api/players executes."""

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.models import Base, GamePlayer, PlayerSeasonSummary, PlayerSummary
from backend.tests.league import VERSION, game, played, seed
from scripts.explain_players import compare_listing, endpoint_statements, main


def test_statements_follow_endpoint_pagination():
    [(count_name, _), (page_name, page)] = endpoint_statements("v1-test", page=3, page_size=7)
    assert (count_name, page_name) == ("count", "page")
    compiled = page.compile(compile_kwargs={"literal_binds": True})
    assert "LIMIT 7 OFFSET 14" in str(compiled)


def test_report_records_provenance_and_both_plans(tmp_path):
    url = f"sqlite:///{tmp_path / 'plans.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    output = tmp_path / "plans.txt"
    main(["--database-url", url, "--version", "v1-test", "--q", "Reduxx", "--output", str(output)])
    report = output.read_text()
    assert "Database: SQLite " in report
    assert "Model version: v1-test" in report
    assert '"q": "Reduxx"' in report
    assert report.count("Wall-clock execution:") == 2
    assert "== count query ==" in report and "== page query ==" in report
    assert "'v1-test'" in report  # literal SQL, so the plan can be re-run by hand


def test_compare_live_reports_row_order_and_differences(tmp_path):
    url = f"sqlite:///{tmp_path / 'plans.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    output = tmp_path / "plans.txt"
    main(["--database-url", url, "--version", "v1-test", "--compare-live", "--output", str(output)])
    report = output.read_text()
    assert "== served listing vs live aggregation" in report
    assert "Rows: served 0, live 0; totals: served 0, live 0" in report
    assert "Same player order: True" in report


def test_season_statements_read_the_season_listing():
    [(_, count), (_, page)] = endpoint_statements("v1-test", season=2024)
    for statement in (count, page):
        sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
        assert "player_season_summaries" in sql and "season = 2024" in sql
        assert "game_players" not in sql


def league_database(tmp_path):
    """Two seasons. Player 2's only map has no combat score or damage, so those averages are
    NULL all time; player 1's are NULL in 2022 only."""
    url = f"sqlite:///{tmp_path / 'league.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    bare = dict(acs=None, adr=None)
    games = [
        game(1, 1, tournament=1),
        game(2, 2, tournament=1, rows=[played(1), played(3, side=2)]),
        game(3, 3, tournament=2, rows=[played(1, **bare), played(2, side=2, **bare)]),
    ]
    with Session(engine) as db:
        seed(db, games, ((1, 2021, "First"), (2, 2022, "Second")))
    return url, engine


def test_compare_live_accepts_null_averages_and_checks_every_season(tmp_path):
    url, engine = league_database(tmp_path)
    engine.dispose()
    output = tmp_path / "plans.txt"
    main(["--database-url", url, "--version", VERSION, "--compare-live", "--output", str(output)])
    report = output.read_text()
    all_time, season_2021, season_2022 = report.split("served listing vs live aggregation")[1:]
    assert "Rows: served 3, live 3; totals: served 3, live 3" in all_time
    assert "NULL in both served and live: acs 1, adr 1" in all_time
    assert "Rows: served 2, live 2" in season_2021
    assert "NULL in both served and live: none" in season_2021
    assert "Rows: served 2, live 2" in season_2022
    assert "NULL in both served and live: acs 2, adr 2" in season_2022
    assert report.count("Same player order: True") == 3
    assert report.count("NULL on one side only: 0") == 3
    assert "== season 2021: " in report and "== season 2022: " in report


def test_compare_live_reports_a_null_that_only_one_side_has(tmp_path):
    _, engine = league_database(tmp_path)
    with engine.begin() as connection:
        # A stale summary: the record gained a value after the listing was built.
        connection.execute(
            GamePlayer.__table__.update().where(GamePlayer.player_id == 2).values(acs=150.0)
        )
        result = compare_listing(connection, VERSION)
        assert result["null_one_side"] == 1 and result["null_both"] == {
            "games": 0,
            "acs": 0,
            "adr": 1,
            "kills": 0,
            "deaths": 0,
            "score": 0,
        }
        assert compare_listing(connection, VERSION, 2021)["null_one_side"] == 0
        assert compare_listing(connection, VERSION, 2022)["null_one_side"] == 1
        # A summary that is a number where the records have none.
        for summary in (PlayerSummary, PlayerSeasonSummary):
            connection.execute(summary.__table__.update().values(adr=0.0))
        assert compare_listing(connection, VERSION)["null_one_side"] == 2
        assert compare_listing(connection, VERSION)["worst"]["adr"] == 130
    engine.dispose()
