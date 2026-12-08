"""Writes a small artificial dataset in the layout of the VCT 2021-2026 CSVs. Not match data."""

from pathlib import Path

import pandas as pd

from ml.preprocessing.vct import KEY, OTHER_SIDE, TABLES

WIN_METHOD = {"attack": "Detonated", "defend": "Defused"}
LOSS_METHOD = {"Detonated": "Detonated Denied", "Defused": "Failed Defused"}
COLUMNS = {
    "maps_scores": KEY
    + [
        "Team A",
        "Team A Score",
        "Team A Attacker Score",
        "Team A Defender Score",
        "Team A Overtime Score",
        "Team B",
        "Team B Score",
        "Team B Attacker Score",
        "Team B Defender Score",
        "Team B Overtime Score",
        "Duration",
    ],
    "win_loss_rounds": KEY + ["Round Number", "Team", "Method", "Outcome"],
    "eco_rounds": KEY
    + ["Round Number", "Team", "Loadout Value", "Remaining Credits", "Type", "Outcome"],
    "overview": KEY
    + [
        "Player",
        "Team",
        "Agents",
        "Rating",
        "Average Combat Score",
        "Kills",
        "Deaths",
        "Assists",
        "Kills - Deaths (KD)",
        "Kill, Assist, Trade, Survive %",
        "Average Damage Per Round",
        "Headshot %",
        "First Kills",
        "First Deaths",
        "Kills - Deaths (FKD)",
        "Side",
    ],
    "kills_stats": KEY
    + ["Team", "Player", "Agents", "2k", "3k", "4k", "5k", "1v1", "1v2", "1v3", "1v4", "1v5"]
    + ["Econ", "Spike Plants", "Spike Defuses"],
    "ids": ["Tournament", "Tournament ID", "Stage", "Stage ID", "Match Type", "Match Name"]
    + ["Match ID", "Map", "Game ID"],
    "players_ids": ["Player", "Player ID"],
    "teams_ids": ["Team", "Team ID"],
}


def side_of_a(first_side, number):
    """Team A's side in a round: swap after round 12, then every round from round 25."""
    swapped = 12 < number <= 24 or (number > 24 and number % 2 == 0)
    return OTHER_SIDE[first_side] if swapped else first_side


def credits(value, season):
    """A credit value in the notation of its season: '3.9k' up to 2022, '3900.0' after."""
    return f"{value / 1000:g}k" if season <= 2022 else f"{float(value)}"


class Dataset:
    """Collects rows per season and file; write() saves them under `root`.

    add_map() writes a complete, consistent map by default. Tests then damage one thing at a
    time through its arguments or by editing `rows` before write().
    """

    def __init__(self, root):
        self.root = Path(root)
        self.rows = {}
        # (season, name) -> ID in that season's list; None lists the name without an ID.
        self.player_ids = {}
        self.team_ids = {}
        self.numbers = {}

    def number(self, kind, name):
        """One ID per name, the same in every season, as VLR keeps them."""
        return self.numbers.setdefault((kind, name), 100 + len(self.numbers))

    def table(self, season, name):
        return self.rows.setdefault((season, name), [])

    def add_map(
        self,
        season,
        match_id,
        game_id,
        winners,
        *,
        tournament="Cup",
        tournament_id=None,
        stage="Playoffs",
        stage_id=1,
        match_type="Semifinals",
        team_a="Alpha",
        team_b="Beta",
        title=None,
        map_name="Ascent",
        first_side="attack",
        methods=None,
        economy="all",
        loadouts=(21000, 4000),
        scoreboard=True,
        kills_stats=True,
        in_id_file=True,
    ):
        """One map. `winners` is a string of 'A' and 'B', one letter per round.

        Every round is won by a detonation or a defuse that fits `first_side`, unless `methods`
        names the winner's method per round. `economy` is 'all', 'regulation' or None.
        `loadouts` is the (winner, loser) loadout value of every round.
        """
        key = dict(
            zip(KEY, [tournament, stage, match_type, title or f"{team_a} vs {team_b}", map_name])
        )
        names = {"A": team_a, "B": team_b}
        wins = {team: winners.count(team) for team in "AB"}
        first = {team: winners[:12].count(team) for team in "AB"}
        second = {team: winners[12:24].count(team) for team in "AB"}
        extra = {team: winners[24:].count(team) for team in "AB"}
        self.table(season, "maps_scores").append(
            {
                **key,
                "Team A": team_a,
                "Team A Score": wins["A"],
                "Team A Attacker Score": first["A"],
                "Team A Defender Score": second["A"],
                "Team A Overtime Score": extra["A"] or "",
                "Team B": team_b,
                "Team B Score": wins["B"],
                "Team B Attacker Score": second["B"],
                "Team B Defender Score": first["B"],
                "Team B Overtime Score": extra["B"] or "",
                "Duration": "40:00",
            }
        )
        for number, winner in enumerate(winners, start=1):
            a_side = side_of_a(first_side, number)
            method = WIN_METHOD[a_side if winner == "A" else OTHER_SIDE[a_side]]
            if methods is not None:
                method = methods[number - 1]
            loser = "B" if winner == "A" else "A"
            round_key = {**key, "Round Number": number}
            self.table(season, "win_loss_rounds").extend(
                [
                    {**round_key, "Team": names[winner], "Method": method, "Outcome": "Win"},
                    {
                        **round_key,
                        "Team": names[loser],
                        "Method": LOSS_METHOD.get(method, "Eliminated"),
                        "Outcome": "Loss",
                    },
                ]
            )
            if economy == "all" or (economy == "regulation" and number <= 24):
                for team, outcome, value in (
                    (winner, "Win", loadouts[0]),
                    (loser, "Loss", loadouts[1]),
                ):
                    self.table(season, "eco_rounds").append(
                        {
                            **round_key,
                            "Team": names[team],
                            "Loadout Value": credits(value, season),
                            "Remaining Credits": credits(value // 10, season),
                            "Type": "Full buy: 20k+" if season <= 2022 else "Full Buy",
                            "Outcome": outcome,
                        }
                    )
        if scoreboard:
            for team in "AB":
                for number in range(1, 6):
                    self.add_player(
                        season, key, names[team], f"{names[team]} {number}", kills_stats
                    )
        if in_id_file:
            self.table(season, "ids").append(
                {
                    **key,
                    "Tournament ID": tournament_id or season,
                    "Stage ID": stage_id,
                    "Match ID": match_id,
                    "Game ID": game_id,
                }
            )
        for team in (title or f"{team_a} vs {team_b}").split(" vs "):
            self.team_ids.setdefault((season, team), self.number("team", team))
        return key

    def add_player(self, season, key, team, player, kills_stats=True, **changes):
        row = {
            **key,
            "Player": player,
            "Team": team,
            "Agents": "jett",
            "Rating": "1.05",
            "Average Combat Score": "210",
            "Kills": "15",
            "Deaths": "12",
            "Assists": "4",
            "Kills - Deaths (KD)": "3",
            "Kill, Assist, Trade, Survive %": "78%",
            "Average Damage Per Round": "140",
            "Headshot %": "25%",
            "First Kills": "2",
            "First Deaths": "1",
            "Kills - Deaths (FKD)": "1",
            "Side": "both",
            **changes,
        }
        # The file also holds a row per side and a row for the whole series; neither is used.
        self.table(season, "overview").extend(
            [row, {**row, "Side": "attack"}, {**row, "Map": "All Maps"}]
        )
        if kills_stats:
            self.table(season, "kills_stats").append(
                {
                    **key,
                    "Team": team,
                    "Player": player,
                    "Agents": row["Agents"],
                    "2k": "3",
                    "3k": "",
                    "4k": "",
                    "5k": "",
                    "1v1": "1",
                    "1v2": "",
                    "1v3": "",
                    "1v4": "",
                    "1v5": "",
                    "Econ": "45",
                    "Spike Plants": "2",
                    "Spike Defuses": "0",
                }
            )
        self.player_ids.setdefault((season, player), self.number("player", player))

    def write(self):
        seasons = {season for season, _ in self.rows}
        for season in seasons:
            lists = {
                "players_ids": [
                    {"Player": name, "Player ID": "" if number is None else number}
                    for (year, name), number in self.player_ids.items()
                    if year == season
                ],
                "teams_ids": [
                    {"Team": name, "Team ID": "" if number is None else number}
                    for (year, name), number in self.team_ids.items()
                    if year == season
                ],
            }
            for name, columns in COLUMNS.items():
                rows = lists.get(name, self.rows.get((season, name), []))
                path = self.root / f"vct_{season}" / TABLES[name]
                path.parent.mkdir(parents=True, exist_ok=True)
                pd.DataFrame(rows, columns=columns).to_csv(path, index=False)
        return self.root


def regulation(a_wins=13, b_wins=7):
    """Winners of a map without overtime, Team A winning: 'ABAB...' then A's remaining wins."""
    return "AB" * b_wins + "A" * (a_wins - b_wins)


def flipped(winners):
    """The same rounds with the other team winning each."""
    return winners.translate(str.maketrans("AB", "BA"))


def model_dataset(root, test_season_differs=False):
    """Seasons 2022 to 2026 with enough variety to train and serve both models.

    Winners out-kill losers and out-buy them on every round that has economy. Some maps have no
    economy, one has it for regulation only, and some players have no kills-stats row or no
    damage. The test season, 2026, also has an agent and a map no earlier season has.
    `test_season_differs` changes only 2026: who wins, and what the scoreboards say.
    """
    data = Dataset(root)
    maps = ("Ascent", "Bind", "Haven")
    overtime = "AB" * 12 + "AA"
    for season, series in ((2022, 4), (2023, 3), (2024, 3), (2025, 4), (2026, 4)):
        for n in range(series):
            a_wins = (n % 2 == 0) != (test_season_differs and season == 2026)
            winners = overtime if n == 3 else regulation(13, 4 + 2 * n)
            winners = winners if a_wins else flipped(winners)
            map_name = "Corrode" if (season, n) == (2026, 1) else maps[(season + n) % 3]
            economy = None if n == 1 else "regulation" if n == 3 and season >= 2023 else "all"
            key = data.add_map(
                season,
                season * 10 + n,
                season * 100 + n,
                winners,
                stage="Group Stage",
                match_type=f"Week {n + 1}",
                map_name=map_name,
                first_side="attack" if n % 2 else "defend",
                economy=economy,
                loadouts=(21000, 4000) if n % 2 else (12000, 7000),
                scoreboard=False,
            )
            for team, name in (("A", "Alpha"), ("B", "Beta")):
                won = (team == "A") == a_wins
                for number in range(1, 6):
                    kills = (
                        9 + number + 7 * won + (3 if test_season_differs and season == 2026 else 0)
                    )
                    changes = {
                        "Kills": str(kills),
                        "Deaths": str(15 - 4 * won + number % 2),
                        "Assists": str(3 + number),
                        "Average Combat Score": str(150 + 10 * number + 60 * won),
                        "Average Damage Per Round": str(110 + 6 * number + 40 * won),
                        "First Kills": str(1 + (number + won) % 3),
                        "First Deaths": str(1 + number % 2),
                        "Agents": ("sova", "jett", "omen", "sage", "viper")[number - 1],
                    }
                    if (season, n, team, number) == (2026, 0, "A", 1):
                        changes["Agents"] = "waylay"
                    if n == 2 and team == "B":
                        # This map has no damage for one team, as some source maps do.
                        changes["Average Damage Per Round"] = ""
                    data.add_player(
                        season,
                        key,
                        name,
                        f"{name} {number}",
                        kills_stats=not (n == 1 and number > 3),
                        **changes,
                    )
    return data
