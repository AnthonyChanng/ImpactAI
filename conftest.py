"""Keep private-data integration checks explicit and clean-clone tests reproducible."""

from pathlib import Path

import pytest

TABLES = (
    "tournaments",
    "stages",
    "matches",
    "teams",
    "players",
    "games",
    "game_players",
    "rounds",
)

# One session-scoped `trained` fixture for every test directory.
pytest_plugins = ("ml.tests.trained_version",)


def pytest_addoption(parser):
    parser.addoption(
        "--require-dataset",
        action="store_true",
        help="Fail instead of skipping dataset tests when local data/artifacts are absent.",
    )


def pytest_runtest_setup(item):
    if item.get_closest_marker("dataset") is None:
        return
    # The build made from the VCT dataset. The tests find the model version trained on it
    # themselves (ml/tests/real_build.py); no database file is needed.
    required = [f"data/normalized/{name}.csv" for name in TABLES]
    required.append("data/normalized/quality_report.json")
    missing = [name for name in required if not Path(name).is_file()]
    if missing:
        message = (
            "Dataset tests need the VCT build; see docs/development.md. Missing: "
            + ", ".join(missing)
        )
        if item.config.getoption("--require-dataset"):
            pytest.fail(message)
        pytest.skip(message)
