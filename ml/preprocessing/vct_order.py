"""Order of play for VCT series, built without dates.

The dataset has no dates. Its only ordering column is VLR's Match ID, which behaves like the
order in which match pages were created: exact between seasons, noisy inside a tournament
(docs/data-audit-vct.md, question 3). Names carry the rest of the order:

- a bracket round name ("Upper Semifinals", "Week 3") places a series inside its stage;
- a stage name ("Open Qualifier", "Group Stage", "Playoffs") places a stage in its tournament;
- a tournament name ("... Stage 1: Challengers 2", "... Pacific Stage 2") places a tournament
  among the tournaments of its region.

Each name rule becomes a constraint "every series of group A is played before every series of
group B". The order is the one that satisfies every constraint and otherwise follows Match
ID, so Match ID decides only what the names leave open.
"""

import heapq
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from ml.preprocessing.vct import LAST, bracket_positions

# The rule families, and the kinds of constraint they produce.
RULES = ("tournament", "stage", "bracket")
KINDS = ("tournament_pairs", "stage_pairs", "bracket_steps", "bracket_links")

# 2024 onward: "VCT 2025: Pacific Stage 1". One league per region, in three phases a season.
LEAGUE = re.compile(
    r"^(?:Champions Tour|VCT) \d{4}: (?P<region>Americas|EMEA|Pacific|China) "
    r"(?P<phase>Kickoff|Stage 1|Stage 2)$"
)
LEAGUE_RANK = {"Kickoff": 0, "Stage 1": 1, "Stage 2": 2}
# 2021-2022: "Champions Tour North America Stage 1: Challengers 2".
CIRCUIT = re.compile(
    r"^(?:Valorant )?Champions Tour (?:(?P<region>.+?) )?Stage (?P<stage>\d): (?P<rest>.+)$"
)
CHALLENGERS = re.compile(r"^(?:(?P<region>\S+) )?Challengers(?: (?:Week )?(?P<number>\d+))?$")
CHALLENGERS_FINALS = re.compile(r"^(?:(?P<region>\S+) )?(?:Challengers )?(?:Finals|Playoffs)$")
CHAMPIONS = re.compile(r"^Valorant Champions \d{4}$")

# Stage families, earliest first. Only the pairs in STAGE_FAMILY_ORDER are ever asserted.
QUALIFIER, PRELIMINARY, PLAY_IN, MAIN, PLAYOFF, FINAL = range(6)
STAGE_FAMILY_ORDER = {
    (QUALIFIER, PLAY_IN),
    (QUALIFIER, MAIN),
    (QUALIFIER, PLAYOFF),
    (QUALIFIER, FINAL),
    (PRELIMINARY, MAIN),
    (PRELIMINARY, PLAYOFF),
    (PRELIMINARY, FINAL),
    (PLAY_IN, PLAYOFF),
    (PLAY_IN, FINAL),
    (MAIN, PLAYOFF),
    (MAIN, FINAL),
    (PLAYOFF, FINAL),
}
MAIN_STAGES = {
    "main event",
    "group stage",
    "regular season",
    "league play",
    "swiss stage",
    "bracket stage",
}
PLAYOFF_STAGES = {"playoffs", "knockout", "knockouts", "regional playoffs"}
FINAL_STAGES = {"finals", "grand finals", "regional finals"}
PLAY_IN_STAGES = {"play-in", "play-ins", "play-in stage"}
PRELIMINARY_STAGES = {"preliminary round", "preliminary stage"}
# Within the qualifier family: open rounds, the playoffs that end them, closed rounds, then one
# last chance. In 2021 "Qualifier Playoffs" are the last rounds of the open qualifier and are
# played before the "Qualifier Play-In".
OPEN, OPEN_PLAYOFFS, CLOSED, LATE = 1, 2, 3, 4
LATE_QUALIFIERS = {
    "wildcard qualifier",
    "last chance qualifier",
    "last chance qualifiers",
    "final qualifier",
}


@dataclass(frozen=True)
class Stage:
    """What a stage name says about when the stage is played.

    `family` is None for a name no rule reads. `base` is the name without its number, so
    "Open Qualifier #1" and "Open Qualifier #2" share a base. `number` orders stages that
    share a base. `cycle` is the number of an "Open Qualifier #n" or "Closed Qualifier #n":
    such rounds run open #1, closed #1, open #2, closed #2.
    """

    family: int | None
    base: str
    number: int | None = None
    rank: int = 0
    cycle: int | None = None


@lru_cache(maxsize=None)
def read_stage(name):
    """Parse one stage name. See Stage."""
    text = re.sub(r"\s+", " ", name.strip()).casefold()
    number = cycle = None
    base = text
    if found := re.fullmatch(r"(.*?):? round of (\d+)", text):
        # A bracket shrinks as it goes: the round of 24 is played before the round of 12.
        base, number = found.group(1) + " round of", -int(found.group(2))
    elif found := re.fullmatch(r"(.*?) #(\d+)", text):
        base, number = found.group(1), int(found.group(2))
        cycle = number if base in ("open qualifier", "closed qualifier") else None
    elif found := re.fullmatch(r"(.*? (?:day|week)) (\d+)", text):
        base, number = found.group(1), int(found.group(2))
    elif found := re.fullmatch(r"(qualifier|round) (\d+)", text):
        base, number = found.group(1), int(found.group(2))
    if text == "group stage (seeding)":
        return Stage(MAIN, "group stage", 1)
    if text == "group stage (main)":
        return Stage(MAIN, "group stage", 2)
    plain = base.split(":")[0].split(" (")[0].removesuffix(" round of").strip()
    if plain in LATE_QUALIFIERS:
        return Stage(QUALIFIER, base, number, LATE)
    if plain == "qualifier playoffs":
        return Stage(QUALIFIER, base, number, OPEN_PLAYOFFS)
    if plain == "qualifier play-in" or plain.startswith("closed qualifier"):
        return Stage(QUALIFIER, base, number, CLOSED, cycle)
    if "qualifier" in plain:
        return Stage(QUALIFIER, base, number, OPEN, cycle)
    for family, names in (
        (MAIN, MAIN_STAGES),
        (PLAYOFF, PLAYOFF_STAGES),
        (FINAL, FINAL_STAGES),
        (PLAY_IN, PLAY_IN_STAGES),
        (PRELIMINARY, PRELIMINARY_STAGES),
    ):
        if plain in names:
            return Stage(family, base, number)
    return Stage(None, base, number)


def stage_before(first, second):
    """True when the names say every series of stage `first` precedes stage `second`."""
    a, b = read_stage(first), read_stage(second)
    if a.base == b.base and a.number is not None and b.number is not None:
        return a.number < b.number
    if a.family is None or b.family is None:
        return False
    if a.family != b.family:
        return (a.family, b.family) in STAGE_FAMILY_ORDER
    if a.family != QUALIFIER:
        return False
    if a.rank == LATE or b.rank == LATE:
        return a.rank < b.rank
    if a.cycle is not None and b.cycle is not None:
        return (a.cycle, a.rank) < (b.cycle, b.rank)
    if a.cycle is None and b.cycle is None:
        return a.rank < b.rank
    return False


@dataclass(frozen=True)
class Tournament:
    """What a tournament name says about when it is played. `kind` is None if nothing."""

    kind: str | None
    region: str = ""
    stage: int = 0
    step: int = 0
    number: int | None = None


@lru_cache(maxsize=None)
def read_tournament(name):
    """Parse one tournament name. See Tournament."""
    if CHAMPIONS.match(name):
        return Tournament("champions")
    if league := LEAGUE.match(name):
        return Tournament("league", league.group("region"), LEAGUE_RANK[league.group("phase")])
    circuit = CIRCUIT.match(name)
    if not circuit:
        return Tournament(None)
    region = (circuit.group("region") or "").replace(" and ", " & ")
    stage, rest = int(circuit.group("stage")), circuit.group("rest")
    if found := CHALLENGERS.match(rest):
        number = int(found.group("number")) if found.group("number") else None
        return Tournament("circuit", region or found.group("region") or "", stage, 0, number)
    if found := CHALLENGERS_FINALS.match(rest):
        return Tournament("circuit", region or found.group("region") or "", stage, 1)
    if rest == "Masters" and region:
        return Tournament("circuit", region, stage, 2)
    # An international Masters or a one-off event: only its region's stage number is used.
    return Tournament("circuit", region, stage, -1) if region else Tournament(None)


def tournament_before(first, second):
    """True when the names say tournament `first` ends before `second` begins."""
    a, b = read_tournament(first), read_tournament(second)
    if b.kind == "champions":
        return a.kind != "champions"
    if a.kind != b.kind or a.kind is None or a.kind == "champions":
        return False
    if a.region != b.region or not a.region:
        return False
    if a.stage != b.stage:
        return a.stage < b.stage
    if a.kind == "league" or a.step < 0 or b.step < 0:
        return False
    if a.step != b.step:
        return a.step < b.step
    return a.number is not None and b.number is not None and a.number < b.number


def league_floors(series):
    """Lowest position a league phase may take, per tournament of that phase.

    Leagues of one phase run at the same time in every region, but one region's pages can
    be created months early (2024: the Pacific Stage 2 pages carry Stage 1 IDs). The floor
    is the median, over the regions, of each league's lowest Match ID, so one early region
    cannot pull its phase in front of an event the other regions played first.
    """
    lows = series.groupby("tournament").match_id.min()
    phases = {}
    for name, low in lows.items():
        parsed = read_tournament(name)
        if parsed.kind == "league":
            phases.setdefault(parsed.stage, {})[name] = low
    floors = {}
    for members in phases.values():
        floor = int(np.median(list(members.values())))
        floors.update(dict.fromkeys(members, floor))
    return floors


def double_elimination_steps(tracks):
    """Pairs (earlier, later) that tie the lower half of a double-elimination bracket to the upper.

    `tracks` maps (track, group) to {rank: positions}, as bracket_positions ranks them. Every
    team starts in the upper half, so the first lower round is played by teams that lost the
    first upper round, and the lower final by the team that lost the upper final. The first
    step is skipped when the stage also has plain knockout rounds ("Quarterfinals"), because
    those could be the real first round.
    """
    steps = []
    for (track, group), levels in tracks.items():
        if track != "lower numbered":
            continue
        # The grand final closes every track; it is not a round of either half.
        lower = {rank: found for rank, found in levels.items() if rank != LAST}
        if not lower:
            continue
        numbered = tracks.get(("upper numbered", group), {})
        numbered = {rank: found for rank, found in numbered.items() if rank != LAST}
        knockout = tracks.get(("upper knockout", group), {})
        knockout = {rank: found for rank, found in knockout.items() if rank != -1}
        plain = [rank for rank in tracks.get(("knockout", group), {}) if rank != -2]
        first = numbered or knockout
        if first and not plain:
            steps.append((first[min(first)], lower[min(lower)]))
        if -2 in knockout and LAST - 1 in lower:
            steps.append((knockout[-2], lower[LAST - 1]))
    return steps


def constraints(series, rules=RULES):
    """(kind, earlier, later) for every name rule that applies to one season's series.

    `series` has columns tournament, stage, match_type and match_id, indexed 0..n-1. `earlier`
    and `later` are lists of index values: every series of the first list is played before
    every series of the second. `kind` is one of KINDS. `rules` switches rule families off.
    """
    found = []
    if "tournament" in rules:
        by_tournament = {name: part.index.to_list() for name, part in series.groupby("tournament")}
        for first in sorted(by_tournament):
            for second in sorted(by_tournament):
                if first != second and tournament_before(first, second):
                    found.append(("tournament_pairs", by_tournament[first], by_tournament[second]))
    for _, tournament in series.groupby("tournament"):
        by_stage = {name: part.index.to_list() for name, part in tournament.groupby("stage")}
        for first in sorted(by_stage) if "stage" in rules else ():
            for second in sorted(by_stage):
                if first != second and stage_before(first, second):
                    found.append(("stage_pairs", by_stage[first], by_stage[second]))
        for _, stage in tournament.groupby("stage") if "bracket" in rules else ():
            tracks = {}
            for position, match_type in zip(stage.index, stage.match_type):
                for track, group, rank in bracket_positions(match_type):
                    tracks.setdefault((track, group), {}).setdefault(rank, []).append(position)
            for levels in tracks.values():
                ranks = sorted(levels)
                for lower, higher in zip(ranks, ranks[1:]):
                    found.append(("bracket_steps", levels[lower], levels[higher]))
            for earlier, later in double_elimination_steps(tracks):
                found.append(("bracket_links", earlier, later))
    return found


def constrained_order(priority, pairs):
    """Positions 0..n-1 ordered by `priority`, except where a pair says otherwise.

    Each pair (earlier, later) requires every position in `earlier` to come before every
    position in `later`. Among the positions free to go next, the lowest priority goes first.
    Raises ValueError if the pairs contradict each other.
    """
    count = len(priority)
    # One extra node per pair stands between its two groups, so a pair costs
    # len(earlier) + len(later) edges instead of their product.
    after = [[] for _ in range(count + len(pairs))]
    waiting = [0] * (count + len(pairs))
    for offset, (earlier, later) in enumerate(pairs):
        if not earlier or not later:
            continue
        gate = count + offset
        for position in earlier:
            after[position].append(gate)
        waiting[gate] = len(earlier)
        for position in later:
            after[gate].append(position)
            waiting[position] += 1
    ready = [(priority[position], position) for position in range(count) if not waiting[position]]
    heapq.heapify(ready)
    order = []
    while ready:
        _, position = heapq.heappop(ready)
        order.append(position)
        released = [position]
        while released:
            for following in after[released.pop()]:
                waiting[following] -= 1
                if waiting[following]:
                    continue
                if following >= count:
                    released.append(following)
                else:
                    heapq.heappush(ready, (priority[following], following))
    if len(order) != count:
        raise ValueError("Name rules contradict each other: no order satisfies all of them")
    return order


def order_series(series, rules=RULES):
    """Add `position` (0..n-1, order of play) to a frame of series from any seasons.

    Needs columns season, tournament, stage, match_type and match_id (unique). Also adds
    `bracket_placed`: whether the round name gave the series a place in its bracket. Returns
    the frame sorted by position, and the number of name rules used in each season. `rules`
    names the rule families to use; with none, the order is season, then Match ID.
    """
    if series.match_id.duplicated().any():
        raise ValueError("Match IDs must be unique")
    ordered, used = [], {}
    for season, part in series.groupby("season", sort=True):
        part = part.sort_values("match_id").reset_index(drop=True)
        floors = league_floors(part) if "tournament" in rules else {}
        lifted = np.maximum(part.match_id, part.tournament.map(floors).fillna(0).astype("int64"))
        priority = list(zip(lifted.tolist(), part.match_id.tolist()))
        found = constraints(part, rules)
        kinds = [kind for kind, _, _ in found]
        used[int(season)] = {kind: kinds.count(kind) for kind in KINDS}
        used[int(season)]["series_lifted_to_a_league_floor"] = int((lifted > part.match_id).sum())
        pairs = [(earlier, later) for _, earlier, later in found]
        ordered.append(part.iloc[constrained_order(priority, pairs)])
    result = pd.concat(ordered, ignore_index=True)
    result["position"] = np.arange(len(result))
    result["bracket_placed"] = [bool(bracket_positions(name)) for name in result.match_type]
    return result, used
