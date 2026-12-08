"""The listing-order summary on the artificial dataset."""

import json

from ml.preprocessing.vct_build import build, write
from ml.tests.vct_dataset import model_dataset
from scripts import first_listed_team


def test_team_one_shares_add_up_by_season_and_stage_kind(tmp_path, capsys):
    report = write(*build(model_dataset(tmp_path / "vct").write()), tmp_path / "normalized")
    first_listed_team.main([str(tmp_path / "normalized")])
    result = json.loads(capsys.readouterr().out)
    assert result["source_revision"] == report["revision"]
    seasons = result["by_season"]
    assert [row["Season"] for row in seasons] == [2022, 2023, 2024, 2025, 2026]
    assert sum(row["maps"] for row in seasons) == report["rows"]["games"]
    assert sum(row["rounds"] for row in seasons) == report["rows"]["rounds"]
    for table in result.values():
        if isinstance(table, list):
            for row in table:
                assert 0 <= row["team1_map_share"] <= 1 and 0 <= row["team1_round_share"] <= 1
    # No stage of the fixture is a qualifier, and every map falls in one era.
    kinds = result["by_era_and_stage_kind"]
    assert {row["Qualifier"] for row in kinds} == {"other"}
    assert sum(row["maps"] for row in kinds) == report["rows"]["games"]
    tables, _ = first_listed_team.load(tmp_path / "normalized")
    games, rounds = first_listed_team.labelled(tables)
    # A map is Team 1's when Team 1 has more rounds; the round share counts single rounds.
    assert games.Team1Won.mean() == (games.Team1_Rounds > games.Team2_Rounds).mean()
    assert rounds.Team1_RoundWon.sum() == games.Team1_Rounds.sum()
