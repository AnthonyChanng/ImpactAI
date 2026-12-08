"""The build keeps a map only if every check passes, and never fills in what is missing."""

import pandas as pd
import pytest

from ml.preprocessing import vct_build
from ml.preprocessing.vct_build import (
    EXCLUSIONS,
    GENERATED_ID_BASE,
    build,
    buy_class,
    finished,
    fraction,
    generated_id,
    load,
    split_of,
    whole,
    whole_credits,
    write,
)
from ml.tests.vct_dataset import Dataset, regulation

OVERTIME = "AB" * 12 + "AA"  # 12-12 after regulation, then Team A wins rounds 25 and 26


def values(series):
    return [None if pd.isna(value) else value for value in series]


def rows_of(data, season, table, key):
    """The rows of one map in one file, for a test to damage."""
    return [row for row in data.table(season, table) if all(row[k] == key[k] for k in key)]


def test_text_becomes_a_number_only_when_it_is_one():
    assert values(whole(["13", " 7 ", "1.0", "", "1.5", "n/a"])) == [13, 7, 1, None, None, None]
    assert values(fraction(["78%", "100%", "", "78", "x%"])) == [0.78, 1.0, None, None, None]
    assert values(whole_credits(["3.9k", "3900.0", "0", "", "-1", "0.0005k"])) == [
        3900,
        3900,
        0,
        None,
        None,
        None,
    ]


def test_buy_class_uses_the_same_bands_in_every_season():
    loadouts = [0, 4900, 5000, 9900, 10000, 19900, 20000, 36200, None]
    assert values(buy_class(loadouts)) == [
        "eco",
        "eco",
        "semi-eco",
        "semi-eco",
        "semi-buy",
        "semi-buy",
        "full-buy",
        "full-buy",
        None,
    ]


def test_finished_accepts_13_or_an_overtime_win_by_two():
    scores = [(13, 7), (11, 13), (14, 12), (17, 19), (13, 12), (12, 12), (7, 3), (14, 13), (0, 0)]
    a, b = (pd.Series(side, dtype="float64") for side in zip(*scores))
    assert finished(a, b).to_list() == [True, True, True, True, False, False, False, False, False]
    assert not finished(pd.Series([float("nan")]), pd.Series([13.0])).any()


def test_generated_ids_are_stable_and_clear_of_source_ids():
    first = generated_id("player", "nobody")
    assert first == generated_id("player", "nobody")
    assert GENERATED_ID_BASE <= first < 2**31
    assert first != generated_id("team", "nobody") != generated_id("team", "somebody")


def test_seasons_after_training_are_held_out():
    assert [split_of(season) for season in (2021, 2024, 2025, 2026, 2027)] == [
        "train",
        "train",
        "validation",
        "test",
        "test",
    ]


@pytest.fixture
def league(tmp_path):
    """Four seasons: a two-map series, a bracket created out of order, and two held-out maps."""
    data = Dataset(tmp_path / "vct")
    data.add_map(2022, 50, 502, OVERTIME, map_name="Haven", first_side="defend")
    data.add_map(2022, 50, 501, regulation(13, 7), map_name="Bind")
    # The final's page was created before the semifinal's: lower Match ID, played later.
    data.add_map(2024, 70, 701, regulation(13, 5), match_type="Grand Final", team_b="Gamma")
    data.add_map(2024, 71, 711, OVERTIME, economy="regulation", loadouts=(7000, 12000))
    data.add_map(2025, 80, 801, regulation(13, 9), economy=None, kills_stats=False)
    data.add_map(2026, 90, 901, regulation(13, 0))
    return data


def test_series_and_maps_get_a_sequence_in_order_of_play(league):
    tables, report = build(league.write())
    matches = tables["matches"].set_index("MatchID")
    assert matches.Sequence.to_dict() == {50: 1, 71: 2, 70: 3, 80: 4, 90: 5}
    assert matches.Split.to_dict() == {
        50: "train",
        71: "train",
        70: "train",
        80: "validation",
        90: "test",
    }
    games = tables["games"]
    assert games.GameID.to_list() == [501, 502, 711, 701, 801, 901]
    assert games.Sequence.to_list() == [1, 2, 3, 4, 5, 6]
    assert games.MapNumber.to_list() == [1, 2, 1, 1, 1, 1]
    assert report["rows"] == {
        "tournaments": 4,
        "stages": 4,
        "matches": 5,
        "teams": 3,
        "players": 15,
        "games": 6,
        "game_players": 60,
        "rounds": 20 + 26 + 18 + 26 + 22 + 13,
    }
    assert report["order"]["2024"]["series_whose_place_differs_from_match_id_order"] == 2
    assert report["splits"]["validation"] == {"seasons": [2025], "matches": 1, "games": 1}
    # Rows follow the order of play, so a reader of the files needs no sort.
    assert tables["rounds"].GameID.drop_duplicates().to_list() == games.GameID.to_list()
    assert tables["game_players"].GameID.drop_duplicates().to_list() == games.GameID.to_list()


def test_sides_follow_the_swap_rule_through_overtime(league):
    tables, _ = build(league.write())
    game = tables["games"].set_index("GameID").loc[502]
    assert (game.Team1_FirstSide, game.Team2_FirstSide) == ("defend", "attack")
    assert (game.Team1_Rounds, game.Team2_Rounds, game.NumRounds, game.GameWinnerSide) == (
        14,
        12,
        26,
        1,
    )
    rounds = tables["rounds"][tables["rounds"].GameID == 502].set_index("RoundNumber")
    assert set(rounds.Team1_Side[:12]) == {"defend"}
    assert set(rounds.Team1_Side[12:24]) == {"attack"}
    assert rounds.Team1_Side[24:].to_list() == ["defend", "attack"]
    assert rounds.loc[[1, 2, 25, 26], ["Team1_PreScore", "Team2_PreScore"]].to_numpy().tolist() == [
        [0, 0],
        [1, 0],
        [12, 12],
        [13, 12],
    ]
    assert rounds.Team1_RoundWon.to_list() == [1, 0] * 12 + [1, 1]
    # Team A defends first and wins round 1 by a defuse; Team B then wins by a detonation.
    assert rounds.WinType_POST_ROUND[:2].to_list() == ["defuse", "boom"]


def test_win_methods_become_the_apps_codes(tmp_path):
    data = Dataset(tmp_path / "vct")
    methods = ["Detonated", "Elimination", "Time Expiry (No Plant)", "Defused"]
    # Team A attacks first: it wins rounds 1 and 2; Team B's wins in rounds 3 and 4 are defences.
    data.add_map(2021, 1, 10, "AABB" + "A" * 11, methods=methods + ["Elimination"] * 11)
    tables, _ = build(data.write())
    assert tables["rounds"].WinType_POST_ROUND[:5].to_list() == [
        "boom",
        "elim",
        "time",
        "defuse",
        "elim",
    ]


def test_economy_is_read_in_both_notations_and_the_buy_class_is_recomputed(league):
    tables, report = build(league.write())
    rounds = tables["rounds"].set_index(["GameID", "RoundNumber"])
    # 2022 writes "21k"; Team A wins round 1 with the winner's loadout.
    first = rounds.loc[(501, 1)]
    assert (first.Team1_LoadoutValue, first.Team2_LoadoutValue) == (21000, 4000)
    assert (first.Team1_RemainingCredits, first.Team2_RemainingCredits) == (2100, 400)
    assert (first.Team1_BuyClass, first.Team2_BuyClass) == ("full-buy", "eco")
    # 2024 writes "7000.0" and calls every row "Full Buy"; the class comes from the value.
    second = rounds.loc[(711, 2)]
    assert (second.Team1_LoadoutValue, second.Team2_LoadoutValue) == (12000, 7000)
    assert (second.Team1_BuyClass, second.Team2_BuyClass) == ("semi-buy", "semi-eco")
    economy = report["seasons"]["2024"]["economy"]
    assert economy["file_type_by_buy_class"] == {
        "Full Buy": {"eco": 18, "full-buy": 18, "semi-buy": 24, "semi-eco": 24}
    }
    old = report["seasons"]["2022"]["economy"]
    assert old["team_rounds_whose_file_type_uses_these_bands"] == 2 * (20 + 26)
    # The fixture labels every row "Full buy: 20k+", which is right for the winner only.
    assert old["of_those_with_the_same_class"] == 20 + 26
    assert old["of_the_rest_exactly_on_a_band_edge"] == 0


def test_missing_economy_stays_empty_and_is_counted(league):
    tables, report = build(league.write())
    rounds = tables["rounds"].set_index(["GameID", "RoundNumber"])
    economy = ["Team1_LoadoutValue", "Team2_LoadoutValue", "Team1_RemainingCredits"]
    economy += ["Team2_RemainingCredits", "Team1_BuyClass", "Team2_BuyClass"]
    # From 2023 the file stops at round 24: the two overtime rounds have nothing.
    assert rounds.loc[711, economy].notna().all(axis=1).to_list() == [True] * 24 + [False] * 2
    assert rounds.loc[711, economy].isna().all(axis=1).to_list() == [False] * 24 + [True] * 2
    assert rounds.loc[801, economy].isna().all().all()
    assert not (rounds[economy[:4]] == 0).any().any()  # nothing missing was written as 0
    assert report["seasons"]["2024"]["economy"] | {"file_type_by_buy_class": None} == {
        "maps_with_economy": 2,
        "maps_with_economy_for_regulation_only": 1,
        "maps_without_economy_rows": 0,
        "maps_with_partial_economy_left_out": 0,
        "maps_whose_economy_disagrees_on_winners_left_out": 0,
        "file_type_by_buy_class": None,
        "team_rounds_whose_file_type_uses_these_bands": 0,
        "of_those_with_the_same_class": 0,
        "of_the_rest_exactly_on_a_band_edge": 0,
        "rounds_with_economy": 18 + 24,
        "rounds_without_economy": 2,
        "rounds_without_economy_by_cause": {
            "map_has_no_usable_economy": 0,
            "overtime_round_the_file_stops_before": 2,
            "file_has_zero_for_both_loadout_and_credits": 0,
            "a_value_is_missing_or_unreadable": 0,
        },
    }
    assert report["seasons"]["2025"]["economy"]["maps_without_economy_rows"] == 1
    assert report["seasons"]["2025"]["economy"]["rounds_without_economy_by_cause"] == {
        "map_has_no_usable_economy": 22,
        "overtime_round_the_file_stops_before": 0,
        "file_has_zero_for_both_loadout_and_credits": 0,
        "a_value_is_missing_or_unreadable": 0,
    }


def test_economy_that_cannot_be_trusted_is_left_out(tmp_path):
    data = Dataset(tmp_path / "vct")
    disputed = data.add_map(2021, 1, 10, regulation(), team_b="Beta1")
    for row in rows_of(data, 2021, "eco_rounds", {**disputed, "Round Number": 3}):
        row["Outcome"] = "Loss" if row["Outcome"] == "Win" else "Win"
    partial = data.add_map(2021, 2, 20, regulation(), team_b="Beta2")
    eco = data.table(2021, "eco_rounds")
    eco[:] = [
        row for row in eco if row["Match Name"] != partial["Match Name"] or row["Round Number"] < 9
    ]
    unreadable = data.add_map(2021, 3, 30, regulation(), team_b="Beta3")
    rows_of(data, 2021, "eco_rounds", {**unreadable, "Round Number": 5})[0]["Loadout Value"] = ""
    # The file writes 0 and 0 where it has nothing: no team has neither equipment nor credits.
    for row in rows_of(data, 2021, "eco_rounds", {**unreadable, "Round Number": 7}):
        row.update({"Loadout Value": "0.0k", "Remaining Credits": "0.0k"})
    # A team that saves everything has a loadout worth 0 and credits left: that is a value.
    saved = rows_of(data, 2021, "eco_rounds", {**unreadable, "Round Number": 9})[1]
    saved["Loadout Value"] = "0.0k"
    tables, report = build(data.write())
    rounds = tables["rounds"].set_index(["GameID", "RoundNumber"])
    assert rounds.loc[10].Team1_LoadoutValue.isna().all()
    assert rounds.loc[20].Team1_LoadoutValue.isna().all()
    readable = rounds.loc[30].Team1_LoadoutValue.notna()
    assert readable.to_list() == [number not in (5, 7) for number in range(1, 21)]
    # The other team's value in round 5 is not kept on its own.
    assert rounds.loc[(30, 5)].isna()[["Team2_LoadoutValue", "Team2_BuyClass"]].all()
    assert rounds.loc[(30, 7)].isna()[["Team1_RemainingCredits", "Team2_BuyClass"]].all()
    full_save = rounds.loc[(30, 9)]
    assert (full_save.Team2_LoadoutValue, full_save.Team2_RemainingCredits) == (0, 400)
    assert full_save.Team2_BuyClass == "eco"
    economy = report["seasons"]["2021"]["economy"]
    assert economy["maps_with_economy"] == 1
    assert economy["maps_whose_economy_disagrees_on_winners_left_out"] == 1
    assert economy["maps_with_partial_economy_left_out"] == 1
    assert economy["rounds_without_economy_by_cause"] == {
        "map_has_no_usable_economy": 40,
        "overtime_round_the_file_stops_before": 0,
        "file_has_zero_for_both_loadout_and_credits": 1,
        "a_value_is_missing_or_unreadable": 1,
    }


def test_scoreboard_values_are_copied_and_missing_ones_stay_missing(league):
    tables, report = build(league.write())
    board = tables["game_players"]
    row = board[board.GameID == 501].iloc[0]
    assert row.to_dict() == {
        "GameID": 501,
        "PlayerID": row.PlayerID,
        "PlayerName": "Alpha 1",
        "TeamSide": 1,
        "Agent": "jett",
        "TeamWon": 1,
        "ACS": 210,
        "Kills": 15,
        "Deaths": 12,
        "Assists": 4,
        "PlusMinus": 3,
        "KAST_Percent": 0.78,
        "ADR": 140,
        "HS_Percent": 0.25,
        "FirstKills": 2,
        "FirstDeaths": 1,
        "FKFD_PlusMinus": 1,
        "Rating": 1.05,
        "Num_2Ks": 3,
        "Num_3Ks": 0,  # an empty multi-kill cell on an existing row means none
        "Num_4Ks": 0,
        "Num_5Ks": 0,
        "OnevOne": 1,
        "OnevTwo": 0,
        "OnevThree": 0,
        "OnevFour": 0,
        "OnevFive": 0,
        "Econ": 45,
        "Plants": 2,
        "Defuses": 0,
    }
    assert board[board.GameID == 501].TeamWon.to_list() == [1] * 5 + [0] * 5
    # No kills_stats row at all: nothing is known, so nothing is zero.
    without = board[board.GameID == 801]
    assert (
        without[["Num_2Ks", "Num_3Ks", "OnevOne", "Econ", "Plants", "Defuses"]].isna().all().all()
    )
    assert report["seasons"]["2025"]["scoreboard"]["player_rows_without_one"] == 10
    assert report["seasons"]["2025"]["scoreboard"]["games_where_all_ten_have_one"] == 0


def test_a_map_without_damage_or_first_kills_is_kept_with_those_cells_empty(tmp_path):
    data = Dataset(tmp_path / "vct")
    key = data.add_map(2024, 1, 10, regulation())
    for row in rows_of(data, 2024, "overview", {"Match Name": key["Match Name"]}):
        row.update({"Average Damage Per Round": "", "First Kills": "", "First Deaths": ""})
    tables, report = build(data.write())
    board = tables["game_players"]
    assert len(board) == 10
    assert board[["ADR", "FirstKills", "FirstDeaths"]].isna().all().all()
    assert board.ACS.eq(210).all()
    scoreboard = report["seasons"]["2024"]["scoreboard"]
    assert scoreboard["games_where_all_ten_have_score_damage_and_first_kills"] == 0
    assert scoreboard["player_rows_missing"]["ADR"] == 10


def add(data, number, winners=None, **changes):
    """A map of its own series against a team of its own, so no two maps share a key."""
    winners = winners or regulation()
    return data.add_map(2021, number, number * 10, winners, team_b=f"Beta{number}", **changes)


def test_every_exclusion_is_counted_under_the_first_check_that_fails(tmp_path):
    data = Dataset(tmp_path / "vct")
    add(data, 1)  # the one map that passes
    add(data, 2, map_name="")
    # A showmatch that also has no scoreboard: only the first failure is counted.
    add(data, 3, stage="Showmatch", scoreboard=False)
    twice = add(data, 4)
    scores = data.table(2021, "maps_scores")
    scores.append({**rows_of(data, 2021, "maps_scores", twice)[0], "Duration": "41:00"})
    add(data, 5, in_id_file=False)
    two_ids = add(data, 6)
    data.table(2021, "ids").append({**rows_of(data, 2021, "ids", two_ids)[0], "Game ID": 61})
    add(data, 7, "AB" * 5)
    no_rounds = add(data, 8)
    gap = add(data, 9)
    rounds = data.table(2021, "win_loss_rounds")
    rounds[:] = [
        row
        for row in rounds
        if row["Match Name"] != no_rounds["Match Name"]
        and (row["Match Name"] != gap["Match Name"] or row["Round Number"] != 3)
    ]
    add(data, 10, methods=["Forfeit"] + ["Detonated"] * 19)
    add(data, 11, methods=["Elimination"] * 20)
    # Round 1 says Team A attacks first; round 2, a defuse by Team A, says it defends.
    add(data, 12, "AA" + "B" * 13, methods=["Detonated", "Defused"] + ["Elimination"] * 13)
    # Regulation agrees that Team A attacks first. Round 25 is played on the first-half sides,
    # so Team A cannot win it by a defuse.
    add(
        data,
        13,
        OVERTIME,
        methods=["Detonated"] + ["Elimination"] * 23 + ["Defused", "Elimination"],
    )
    add(data, 14, scoreboard=False)
    nine = add(data, 15)
    board = data.table(2021, "overview")
    board[:] = [row for row in board if row["Player"] != "Beta15 5"]
    stranger = add(data, 16)
    for row in rows_of(data, 2021, "overview", {**stranger, "Player": "Beta16 5"}):
        row["Team"] = "Gamma"
    two_agents = add(data, 17)
    rows_of(data, 2021, "overview", {**two_agents, "Player": "Beta17 1"})[0]["Agents"] = (
        "jett, sova"
    )
    no_agent = add(data, 18)
    rows_of(data, 2021, "overview", {**no_agent, "Player": "Beta18 1"})[0]["Agents"] = ""
    no_kills = add(data, 19)
    rows_of(data, 2021, "overview", {**no_kills, "Player": "Beta19 1"})[0]["Kills"] = ""
    add(data, 20, title="Alpha versus Beta20")
    add(data, 21, title="Gamma vs Delta")
    add(data, 22)
    data.player_ids[(2021, "Beta22 2")] = data.player_ids[(2021, "Beta22 1")]
    data.table(2021, "maps_scores").append(dict(rows_of(data, 2021, "maps_scores", nine)[0]))

    tables, report = build(data.write())
    season = report["seasons"]["2021"]
    assert tables["games"].GameID.to_list() == [10]
    assert season["map_rows_in_file"] == 24
    assert season["exact_duplicate_rows_dropped"] == 1
    assert (season["maps"], season["maps_kept"], season["maps_excluded"]) == (23, 1, 22)
    assert season["excluded_by_first_failed_check"] == {
        "no_map_name": 1,
        "showmatch": 1,
        "key_occurs_more_than_once": 2,
        "no_single_game_id": 2,
        "score_is_not_a_finished_map": 1,
        "no_round_rows": 1,
        "rounds_do_not_rebuild_the_score": 1,
        "unknown_win_method": 1,
        "no_round_tells_the_sides": 1,
        "rounds_disagree_about_the_sides": 2,
        "no_scoreboard": 1,
        "scoreboard_is_not_ten_players_five_a_side": 2,
        "player_without_one_agent": 2,
        "player_without_kills_deaths_or_assists": 1,
        "title_does_not_name_the_two_teams": 2,
        "two_names_share_a_player_id": 1,
    }
    assert list(season["excluded_by_first_failed_check"]) == list(EXCLUSIONS)
    assert sum(season["excluded_by_first_failed_check"].values()) == season["maps_excluded"]
    # Rows of excluded maps reach no table.
    assert len(tables["rounds"]) == 20 and len(tables["game_players"]) == 10
    assert tables["teams"].Team.to_list() == ["Alpha", "Beta1"]


def test_a_series_that_loses_a_map_keeps_the_numbers_of_the_others(tmp_path):
    data = Dataset(tmp_path / "vct")
    data.add_map(2021, 1, 10, regulation(), map_name="Bind", scoreboard=False)
    data.add_map(2021, 1, 11, regulation(), map_name="Haven")
    data.add_map(2021, 2, 20, regulation(), team_b="Gamma", scoreboard=False)
    tables, report = build(data.write())
    assert tables["games"][["GameID", "MapNumber", "Sequence"]].to_numpy().tolist() == [[11, 2, 1]]
    assert report["seasons"]["2021"]["series"] == {
        "in_id_file": 2,
        "kept": 1,
        "kept_with_every_map_played": 0,
        "kept_missing_a_map_played": 1,
    }


def test_team_names_come_from_the_title_not_the_team_columns(tmp_path):
    data = Dataset(tmp_path / "vct")
    # From 2023 the team columns call NRG "Mega Minors"; the title has the real name.
    data.add_map(2023, 1, 10, regulation(), team_a="Mega Minors", title="NRG vs Beta")
    tables, report = build(data.write())
    game = tables["games"].iloc[0]
    assert (game.Team1, game.Team2) == ("NRG", "Beta")
    assert tables["teams"].Team.to_list() == ["NRG", "Beta"]
    assert game.Team1ID == data.team_ids[(2023, "NRG")]
    assert tables["game_players"].TeamSide.to_list() == [1] * 5 + [2] * 5
    assert tables["rounds"].Team1_RoundWon.sum() == 13
    identity = report["seasons"]["2023"]["identity"]
    assert identity["games_where_a_team_column_differs_from_the_title"] == 1


def test_ids_come_from_the_seasons_list_and_are_generated_for_names_no_list_knows(tmp_path):
    data = Dataset(tmp_path / "vct")
    data.add_map(2021, 1, 10, regulation())
    data.add_map(2022, 2, 20, regulation())
    data.add_map(2023, 3, 30, regulation())
    for season in (2021, 2022, 2023):
        data.player_ids[(season, "Alpha 1")] = None  # listed without an ID in every season
    data.team_ids[(2021, "Beta")] = None  # 2022 and 2023 agree on its ID
    data.player_ids[(2021, "Beta 1")] = None  # 2022 and 2023 give this name different IDs
    data.player_ids[(2023, "Beta 1")] = 999
    # The same VLR player under a new name in 2022.
    renamed = data.player_ids[(2021, "Alpha 2")]
    for season in (2022, 2023):
        for table in ("overview", "kills_stats"):
            for row in data.table(season, table):
                if row["Player"] == "Alpha 2":
                    row["Player"] = "Alfa 2"
        data.player_ids[(season, "Alfa 2")] = renamed
    tables, report = build(data.write())

    made = generated_id("player", "Alpha 1")
    board = tables["game_players"]
    assert board[board.PlayerName == "Alpha 1"].PlayerID.to_list() == [made] * 3
    people = tables["players"].set_index("PlayerID")
    assert pd.isna(people.SourcePlayerID[made])
    # Two candidate IDs are no better than none: 2021 does not pick one of them.
    unsure = generated_id("player", "Beta 1")
    assert board[board.PlayerName == "Beta 1"].PlayerID.to_list() == [
        unsure,
        data.player_ids[(2022, "Beta 1")],
        999,
    ]
    rest = people.drop([made, unsure])
    assert rest.SourcePlayerID.to_list() == rest.index.to_list()
    # One ID, two names: the table keeps the latest, each scoreboard row the name it was given.
    assert people.PlayerName[renamed] == "Alfa 2"
    assert board[board.PlayerID == renamed].PlayerName.to_list() == ["Alpha 2", "Alfa 2", "Alfa 2"]
    # The team's 2021 list has no ID for it; the other seasons agree on one, so 2021 uses it.
    assert tables["teams"].Team.to_list() == ["Alpha", "Beta"]
    assert set(tables["games"].Team2ID) == {data.team_ids[(2022, "Beta")]}
    assert report["seasons"]["2021"]["identity"] == {
        "player_names": 10,
        "player_names_with_this_seasons_id": 8,
        "player_names_with_an_id_from_another_season": 0,
        "player_names_with_a_generated_id": 2,
        "team_names": 2,
        "team_names_with_this_seasons_id": 1,
        "team_names_with_an_id_from_another_season": 1,
        "team_names_with_a_generated_id": 0,
        "games_where_a_team_column_differs_from_the_title": 0,
    }


def test_the_same_dataset_builds_the_same_files(league, tmp_path):
    root = league.write()
    first = write(*build(root), tmp_path / "first")
    second = write(*build(root), tmp_path / "second")
    assert first == second
    assert first["revision"] == second["revision"] and len(first["revision"]) == 64
    for name in vct_build.COLUMNS:
        assert (tmp_path / "first" / f"{name}.csv").read_bytes() == (
            tmp_path / "second" / f"{name}.csv"
        ).read_bytes()
    assert set(first["source_files"]) == {
        f"vct_{season}/{vct_build.TABLES[name]}"
        for season in (2022, 2024, 2025, 2026)
        for name in vct_build.SOURCE_TABLES
    }


def test_load_returns_what_was_written_and_refuses_changed_files(tmp_path):
    data = Dataset(tmp_path / "vct")
    # Names pandas would read as a missing value unless told otherwise.
    data.add_map(2021, 1, 10, regulation(), team_a="NA", team_b="null")
    tables, report = build(data.write())
    output = tmp_path / "normalized"
    written = write(tables, report, output)
    loaded, loaded_report = load(output)
    assert loaded_report == written
    for name, frame in tables.items():
        pd.testing.assert_frame_equal(loaded[name], frame, check_dtype=False)
    assert loaded["teams"].Team.to_list() == ["NA", "null"]
    assert loaded["game_players"].PlayerName[0] == "NA 1"

    with (output / "rounds.csv").open("a") as handle:
        handle.write("10,99,0,0,attack,1,elim,,,,,,\n")
    with pytest.raises(ValueError, match="rounds.csv does not match"):
        load(output)


def test_a_missing_source_file_stops_the_build(league):
    root = league.write()
    (root / "vct_2024" / "matches" / "eco_rounds.csv").unlink()
    with pytest.raises(ValueError, match="vct_2024: missing"):
        build(root)
