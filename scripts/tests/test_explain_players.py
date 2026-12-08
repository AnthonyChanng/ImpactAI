"""Plan captures explain exactly the statements GET /api/players executes."""

from sqlalchemy import create_engine

from backend.app.models import Base
from scripts.explain_players import endpoint_statements, main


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
