# Data audit: moving ImpactAI to the VCT 2021–2026 dataset

[Back to the project](../README.md) · [Development guide](development.md)

**This audit was written before ImpactAI was rebuilt on this dataset, and it is kept as
written.** In it, "the current dataset" and "today" mean the previous dataset of 13,228 games,
and the plans and open decisions describe work that has since been done; the
[results log](results.md) records what was built. The findings about the VCT files still hold.

It is an audit of the data and a plan for mapping it onto the app. When it was written, no
import code, database schema, model or app code had changed.

| | |
|---|---|
| Dataset | "Valorant Champion Tour 2021-2026 Data" (Kaggle, uploader `ryanluong1`): 136 CSV files in six season folders, `vct_2021` to `vct_2026`, plus `all_ids/`. The archive holds no readme and no licence file |
| Local copy | `data/vct/`, ignored by git |
| Compared with | the current dataset in `data/source/`: 13,228 games played from 31 July 2020 to 8 January 2022 |
| Audit run | 2026-12-08, branch `improvements` |
| Command | `.venv/bin/python -I -m scripts.audit_vct data/vct --current data/source` (about 25 seconds) |
| Output | [`data-audit-vct.json`](data-audit-vct.json). The file is identical on every run |

Every number below comes from that JSON file or from the two short commands in the
[appendix](#appendix-other-commands). Each section names the part of the JSON it reads. Where the
data cannot answer a question, this document says NOT FOUND.

Words used here:

- A **map** is one game. A **series** is one match between two teams, made of one or more maps.
  A **season** is one of the six year folders.
- A **usable map** is a row of `maps_scores.csv` that has a map name, is not a showmatch, and whose
  key appears only once. 28,110 of the 28,186 rows are usable.
- A map is **rebuilt** when the round-by-round winners in the data add up to its final score.
- **VLR** is vlr.gg, the site the data was scraped from. `Game ID` and `Match ID` are VLR's
  numbers for a map and a series.

---

## Summary: can we switch, and what do we lose?

**Yes, we can switch.** The new dataset can fill every table the app has today: games, rounds
(winner, side, how the round was won), team economy and player scoreboards. It holds 28,110 usable
maps from six seasons, against 13,228 games today. On the 4,669 maps that both datasets hold, they
agree: the same final score in 4,667 maps, the same round winner in 99.98% of 96,001 rounds, the
same attacking side in all 94,144 rounds where the current data records one, and the same kills,
deaths and assists in every matched player row.

**What we lose:**

1. **Match dates and the game patch.** No file has a date, a time or a patch. The app sorts,
   filters and charts by date in several places, and both models take the patch as an input
   ([What breaks](#what-breaks)).
2. **The exact order of play inside a tournament.** The only ordering column is VLR's Match ID,
   which behaves like the order in which match pages were created. Seasons never overlap, but
   11.28% of pairs of series from the same tournament are in the wrong order by ID. Bracket round
   names repair most of this ([question 3](#3-time-order)).
3. **Most of today's games.** 8,547 of the 13,228 current games (64.61%) are not in the new data:
   all 3,040 games from 2020, 5,420 of the 10,101 from 2021, and all 87 from 2022. The new data
   has no Game Changers events; the current data has those and other events such as Valorant
   Elite Showdown and the Nerd Street Gamers Summer Championship.
4. **Economy for 23.35% of maps.** It is missing for almost every map played before April 2021,
   for every China league map from 2024 onward, for Masters Shanghai 2024, and for every overtime
   round from 2023 onward ([question 6](#6-coverage-and-shift-between-seasons)).
5. **Player IDs on the scoreboard.** Scoreboards name players; IDs come from a separate list of
   names for each season ([question 5](#5-identity)).

**What we gain:** five more seasons (2022 to 2026); a side for overtime rounds, which the current
data leaves empty on the shared games; the value of each team's loadout next to its bank; evidence
that the economy values are known before the round starts, so the round model may use them
([question 4](#4-economy-timing)); and new fields the app does not use yet (VLR rating, per-side
scoreboards, map picks and bans, series scores).

**The main reason to think again about using all years:** 92.34% of the proposed training maps come
from 2021 and 2022, which are mostly open qualifiers (2,737 and 1,572 team names), while the
validation and test seasons, 2025 and 2026, are leagues with 48 and 63 team names. Play in
2021–2022 also differs from play in 2023–2024
([question 6](#6-coverage-and-shift-between-seasons)). This does not block the switch.
It means the next stage should compare training on all years with training on 2023–2024 only, on
the 2025 season, before 2026 is touched.

Five choices need a decision before the import is written. They are listed under
[Decisions needed](#decisions-needed).

**A correction to an earlier statement.** The new data was described as having per-round kills
("who killed whom"). It does not. `rounds_kills.csv` lists only kills that were part of a
multi-kill (2 to 5 kills by one player in a round) or of a clutch (1v1 to 1v5). Its multi-kill
rows cover 56.92% to 58.19% of the kills on the scoreboards of the same maps, depending on the
season. There is no full kill feed.

---

## Findings

### 1. Keys and joins

*Source: `q1_keys_and_joins`.*

**The files join cleanly on five text columns.** The match files have no numeric key. A map is
identified by `Tournament`, `Stage`, `Match Type`, `Match Name` and `Map`. The numeric IDs sit in a
separate file, `ids/tournaments_stages_matches_games_ids.csv`, keyed by the same five columns.

| Season | Rows in `maps_scores` | Exact duplicate rows | Rows sharing a key | Rows with no map name | Showmatch rows | Usable maps | With exactly one Game ID |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 14,503 | 16 | 13 | 20 | 0 | 14,456 | 14,442 (99.9%) |
| 2022 | 8,884 | 4 | 0 | 20 | 0 | 8,860 | 8,856 (99.95%) |
| 2023 | 830 | 0 | 0 | 0 | 0 | 830 | 830 (100%) |
| 2024 | 1,104 | 0 | 0 | 0 | 0 | 1,104 | 1,104 (100%) |
| 2025 | 1,277 | 0 | 0 | 0 | 5 | 1,272 | 1,271 (99.92%) |
| 2026 | 1,588 | 0 | 0 | 0 | 0 | 1,588 | 1,588 (100%) |
| All | 28,186 | 20 | 13 | 40 | 5 | 28,110 | 28,091 (99.93%) |

In 2021, six keys each name more than one map (13 rows), and two of those rows also have no map
name. No detail file contains a map key that is missing from `maps_scores` (0 in every file and
every season), so a join never produces rows without a parent map.

**How many usable maps have rows in each detail file:**

| Season | Usable maps | Scoreboard (`overview`) | Round winners (`win_loss_methods_round_number`) | Economy (`eco_rounds`) | `rounds_kills` | `kills_stats` | `player_loadouts` |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 14,456 | 14,427 (99.8%) | 14,407 (99.66%) | 9,008 (62.31%) | 9,003 (62.28%) | 9,003 (62.28%) | no file |
| 2022 | 8,860 | 8,846 (99.84%) | 8,835 (99.72%) | 8,822 (99.57%) | 8,822 (99.57%) | 8,822 (99.57%) | no file |
| 2023 | 830 | 830 (100%) | 830 (100%) | 771 (92.89%) | 771 (92.89%) | 771 (92.89%) | 312 (37.59%) |
| 2024 | 1,104 | 1,104 (100%) | 1,104 (100%) | 815 (73.82%) | 815 (73.82%) | 815 (73.82%) | 320 (28.99%) |
| 2025 | 1,272 | 1,272 (100%) | 1,271 (99.92%) | 999 (78.54%) | 999 (78.54%) | 999 (78.54%) | 390 (30.66%) |
| 2026 | 1,588 | 1,588 (100%) | 1,588 (100%) | 1,216 (76.57%) | 1,214 (76.45%) | 1,214 (76.45%) | 478 (30.1%) |

`player_loadouts` (each player's weapon, armour and credits per round) exists from 2023 only, and
only for one map of each series.

**Scoreboards.** A complete scoreboard has ten players, five on each of the map's two teams.

| Season | Usable maps | Ten players, five a side | Also kills, deaths, assists and agent for all ten | Also every other input the player model uses |
|---|---:|---:|---:|---:|
| 2021 | 14,456 | 14,189 | 14,188 | 8,788 |
| 2022 | 8,860 | 8,787 | 8,785 | 8,766 |
| 2023 | 830 | 830 | 830 | 771 |
| 2024 | 1,104 | 1,104 | 1,104 | 815 |
| 2025 | 1,272 | 1,272 | 1,272 | 999 |
| 2026 | 1,588 | 1,588 | 1,588 | 1,214 |
| All | 28,110 | 27,770 | 27,767 (98.78%) | 21,353 (75.96%) |

The last column also needs damage, headshot rate, first kills and first deaths for all ten players,
and a `kills_stats` row for each of them (clutches, plants, defuses). `kills_stats` is missing for
the same maps that lack economy, which is why the two columns track each other.

**Why the two ID files disagree for 2026.** There are two ID files: one in each season folder and
one combined file, `all_ids/all_matches_games_ids.csv`. For 2026 the season file has 1,934 rows and
the combined file has 886. Two things explain the gap:

- The combined file is out of date. It has no rows for five 2026 tournaments: the Americas, China,
  EMEA and Pacific Stage 2 leagues and Valorant Champions 2026. The 886 rows it does have match
  886 Game IDs in the season file.
- From 2023 the season file lists every map chosen for a series, including maps that were never
  played. In 2026 that is 346 rows with no row in `maps_scores`; all 346 are listed in
  `maps_played.csv`. The same holds for 204, 250 and 281 rows in 2023, 2024 and 2025.

All 1,588 usable 2026 maps have exactly one Game ID in the season file. The import should use the
season files and ignore the combined one.

### 2. Round reconstruction and sides

*Source: `q2_rounds_and_sides`.*

**The winner of every round can be rebuilt for 99.33% of usable maps (27,923 of 28,110), including
overtime.** `win_loss_methods_round_number.csv` gives, for each round and team, whether the team
won and how. A map counts as rebuilt when its rounds run from 1 to the last round with no gap, each
round has one winner, both teams' wins equal the final score, and the overtime wins equal the
overtime score.

| Season | Usable maps | With round rows | Rebuilt | Overtime maps | Overtime maps rebuilt | Failed: rounds missing | Failed: wins differ from the score |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 14,456 | 14,407 | 14,331 (99.14%) | 1,243 | 1,230 | 15 | 61 |
| 2022 | 8,860 | 8,835 | 8,800 (99.32%) | 793 | 790 | 4 | 31 |
| 2023 | 830 | 830 | 830 (100%) | 103 | 103 | 0 | 0 |
| 2024 | 1,104 | 1,104 | 1,104 (100%) | 112 | 112 | 0 | 0 |
| 2025 | 1,272 | 1,271 | 1,270 (99.84%) | 145 | 145 | 0 | 1 |
| 2026 | 1,588 | 1,588 | 1,588 (100%) | 166 | 166 | 0 | 0 |
| All | 28,110 | 28,035 | 27,923 (99.33%) | 2,562 | 2,546 | 19 | 93 |

Of the 187 maps that fail, 75 have no round rows at all. The economy file also records who won
each round; where a round is in both files, the winner is the same every time (439,652 rounds).

**The "Attacker Score" and "Defender Score" columns do not give sides.** In `maps_scores.csv`,
`Team A Attacker Score` is Team A's wins in rounds 1 to 12 and `Team A Defender Score` its wins in
rounds 13 to 24, whichever side it played. For Team B the labels are the other way round. This
holds for all 27,923 rebuilt maps. The columns are half scores under the wrong names.

**Sides can be derived from how rounds were won, for 98.44% of usable maps (27,671).** A spike
detonation means the attackers won the round. A defuse, or time running out with no plant, means
the defenders won. An elimination says nothing. Each "telling" round in regulation therefore shows
which side Team A was on, and so which side it started on.

| Season | Rebuilt maps | No telling round | Two or more telling rounds | Of those, all agree | Maps with winner and side for every round | Rounds in those maps |
|---|---:|---:|---:|---:|---:|---:|
| 2021 | 14,331 | 152 | 13,624 | 13,620 | 14,175 (98.06%) | 285,754 |
| 2022 | 8,800 | 89 | 8,402 | 8,401 | 8,710 (98.31%) | 177,454 |
| 2023 | 830 | 0 | 821 | 821 | 830 (100%) | 17,757 |
| 2024 | 1,104 | 3 | 1,091 | 1,091 | 1,101 (99.73%) | 23,329 |
| 2025 | 1,270 | 1 | 1,253 | 1,252 | 1,268 (99.69%) | 26,804 |
| 2026 | 1,588 | 1 | 1,574 | 1,574 | 1,587 (99.94%) | 33,697 |
| All | 27,923 | 246 | 26,765 | 26,759 | 27,671 (98.44%) | 564,795 |

Percentages in the sixth column are of usable maps. Six maps have telling rounds that disagree and
are left without a side.

The side for each round follows one rule: teams swap after round 12, and in overtime they swap
every round, with round 25 played on the first-half sides. Three independent checks support the
derivation and the rule:

- **Overtime rounds in the win methods:** all 2,745 telling overtime rounds fit the rule.
- **`player_loadouts`, which states each player's side per round (2023 to 2026):** on the 1,499 maps
  that can be compared, the side from win methods matches in all 31,697 rounds, including all 638
  overtime rounds.
- **The current dataset:** on the maps both datasets hold, the derived side matches the recorded
  side in all 94,144 rounds ([question 7](#7-the-same-games-in-the-current-dataset)).

### 3. Time order

*Source: `q3_time_order`.*

**Match ID is not the order of play. It behaves like the order in which VLR created the match
pages.** It is exact between seasons, close between tournaments, and unreliable inside a
tournament.
Game ID gives the same answer as Match ID (rank correlation 1.0), so it adds nothing between
series, but it does order the maps inside a series. Dates for 2023 onward: NOT FOUND in the data.

**Between seasons the order is exact.** No series in any season has a Match ID above the lowest ID
of the next season.

| Boundary | Highest Match ID in the earlier season | Lowest Match ID in the later season |
|---|---:|---:|
| 2021 to 2022 | 51,296 | 60,938 |
| 2022 to 2023 | 130,691 | 167,348 |
| 2023 to 2024 | 248,283 | 295,605 |
| 2024 to 2025 | 378,836 | 427,991 |
| 2025 to 2026 | 542,279 | 594,740 |

**A test against real dates.** The current dataset has dates, and 4,681 of its maps (2,031 series)
link to the new data by Game ID and Match ID. They were played from 21 January to 28 December
2021. All but 9 of those maps sit in the 2021 folder, so this test describes 2021 only. Against
those dates:

| Measure | Result |
|---|---|
| Rank correlation of Match ID with date | 0.988 |
| Pairs of series where the lower ID was played later | 77,102 of 2,059,609 (3.74%) |
| The same, for two series in the same tournament | 2,733 of 24,228 (11.28%) |
| The same, for two series in different tournaments | 74,369 of 2,035,381 (3.65%) |
| The same, for two series that share a team | 480 of 28,617 (1.68%) |
| The same, for two series that share a team in the same tournament | 320 of 4,258 (7.52%) |
| A team's consecutive series by ID that were played in the other order | 155 of 3,243 (4.78%) |
| How far a series sits from its true place when sorted by ID | median 2.51 days, 90th percentile 8.17, 99th percentile 24.58, maximum 48.63 |
| Series more than 1 day out of place | 1,481 of 2,031 (72.92%) |
| Series more than 7 days out of place | 321 of 2,031 (15.81%) |

"Out of place" compares each series' real date with the date that would hold its position if the
list were in true date order.

**A split at a Match ID threshold inside a season is not clean.** Cutting the 2,031 dated series at
the first 70% by ID puts 42 series (2.07%) on the wrong side of the matching date; 21 of the
"early" ones were played after the boundary, the latest 18.8 days after it. Cutting at 85% puts 76
series (3.74%) on the wrong side, 38 of them played after the boundary, the latest 11.4 days after.

**Bracket round names give a better order, and they exist for every season.** `Match Type` names
the round ("Week 3", "Upper Semifinals", "Lower Round 2", "Grand Final"). The audit turns these
names into an order within each tournament stage. On the dated series, that order is wrong for
13 of 7,930 pairs (0.16%), while Match ID is wrong for 555 of the same pairs (7.0%). The names can
place 11,510 of the 12,947 series that have a Match ID (88.9%).

With bracket order as the reference, this is how often Match ID is wrong in each season:

| Season | Series | Placed in a bracket | Pairs | In the wrong ID order | Pairs sharing a team | In the wrong ID order |
|---|---:|---:|---:|---:|---:|---:|
| 2021 | 7,220 | 6,186 | 122,287 | 5,363 (4.39%) | 8,150 | 343 (4.21%) |
| 2022 | 3,842 | 3,551 | 64,972 | 1,284 (1.98%) | 5,888 | 103 (1.75%) |
| 2023 | 331 | 297 | 3,311 | 30 (0.91%) | 1,341 | 11 (0.82%) |
| 2024 | 434 | 406 | 2,656 | 35 (1.32%) | 1,095 | 19 (1.74%) |
| 2025 | 498 | 498 | 3,506 | 67 (1.91%) | 1,309 | 23 (1.76%) |
| 2026 | 622 | 572 | 3,456 | 66 (1.91%) | 1,279 | 28 (2.19%) |

From 2023 on, 81 of 5,024 same-team pairs are wrong by ID (1.61%). Lower-bracket rounds account
for 71 of them (71 of 451 lower-bracket pairs, 15.74%). League weeks are almost always in order
(4 of 3,670 pairs wrong, all four in 2024).

**Stages within a tournament.** From 2022 on, every tournament has all of its Group Stage, Regular
Season or League Play series below all of its Playoffs series by ID. The exception is the Swiss
Stage: one of two tournaments in 2024 (36 of 200 pairs wrong) and one of two in 2026 (140 of 280).
In 2021 the stages overlap more: Open Qualifier before Main Event is wrong for 2,250 of 27,956
pairs, Open before Closed Qualifier for 1,402 of 14,578, Group Stage before Playoffs for 42 of 883.

**Tournaments within a season.** On the dated 2021 data, of 8,958 pairs of tournaments where one
ended before the other began, the lowest Match IDs are in the right order for 8,837 (98.65%).
Where tournament names state an order, the ID ranges can be checked without dates:

- Every other tournament of a season has all its IDs below that season's Champions event, in all
  six seasons.
- Kickoff, then Stage 1, then Stage 2 in the same region: in order for all 12 pairs in 2025 and in
  2026, and for 11 of 12 in 2024. The exception is Pacific in 2024, where 25 of the 33 Stage 2
  series have an ID below Stage 1's highest ID.
- Challengers events of one region, taken in stage and number order: 335 of 342 pairs have ID
  ranges in order in 2021, and 13 of 14 in 2022.

**Maps within a series.** Game IDs rise in the order the maps were picked in 3,921 of 3,981 series
with at least two picked maps (98.49%).

**Answer.**

- A split by season is exact and defensible. Train on 2021–2024, validate on 2025, test on 2026.
- A split at a Match ID inside a season is not exact and should not be used.
- The safe granularity is the season. Inside a season, order of play can be approximated well
  enough for history features with this key, most reliable part first: season; tournament phase,
  taken from the tournament name where it states one and from the lowest Match ID otherwise; stage;
  bracket round; and Match ID only as the last tie-break. Maps inside a series follow Game ID.
- The split by season keeps 2025 and 2026 out of training whatever the order inside a season. The
  existing team-rating code also freezes its ratings at the end of training, so the order inside
  2025 and 2026 does not change their features. Order matters only inside the training seasons.
  The order key still has to be built and tested in the next stage; today the code sorts by
  `Date`.

### 4. Economy timing

*Source: `q4_economy`. Only 2021 to 2024 were read for this question, so that round outcomes in
2025 and 2026 stay unseen.*

**The economy values are buy-phase values: what each team bought for the round, and what it had
left after buying. They are known before the round is played.**

`eco_rounds.csv` has, for each round and team, a `Loadout Value`, `Remaining Credits`, a `Type`
(the buy class) and the round's `Outcome`.

**Pistol rounds are rounds 1 and 13.** In 2023 and 2024 every row on round 1 or 13 is typed
`Pistol`, and no other row is (3,084 rows in 2023, 3,260 in 2024). The 2021 and 2022 files have no
`Pistol` type; there every row on round 1 or 13 is typed `Eco: 0-5k` (35,830 and 35,148 rows).

**Round 1 shows the values are taken in the buy phase.** On round 1 a team has only its starting
money. Loadout value plus remaining credits should then be about the same for every team, and it
is:

| Season | Round 1 rows | Median loadout value | Median remaining credits | Loadout + remaining: 1st percentile | Median | 99th percentile |
|---|---:|---:|---:|---:|---:|---:|
| 2021 | 17,916 | 3,750 | 200 | 3,200 | 4,000 | 4,500 |
| 2022 | 17,574 | 3,700 | 300 | 3,200 | 4,000 | 4,500 |
| 2023 | 1,542 | 3,800 | 300 | 3,500 | 4,100 | 4,500 |
| 2024 | 1,630 | 3,800 | 200 | 3,429 | 4,000 | 4,500 |

Money earned during round 1 is not in these numbers.

**The buy follows the previous round, not the next one.** Take the difference in loadout value
between the two teams and ask how well it identifies the winner of the previous round, of the same
round, and of the next round. The score is AUC: 0.5 is a coin flip and 1.0 is perfect.

| Seasons | Rounds scored | Loadout difference: previous round | Same round | Next round | Remaining credits difference: previous round | Same round | Next round |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021–2024 | 353,488 | 0.8569 | 0.7245 | 0.5139 | 0.8384 | 0.546 | 0.6055 |
| 2021–2022 | 323,603 | 0.8553 | 0.7272 | 0.515 | 0.8377 | 0.5479 | 0.6081 |
| 2023–2024 | 29,885 | 0.8735 | 0.6943 | 0.5001 | 0.8464 | 0.5242 | 0.5754 |

The team that won the last round has the bigger loadout. On rounds 1 and 13, where no earlier
round has changed either team's money, the loadout difference says almost nothing about who wins
the round (AUC 0.5047 over 38,661 rounds). A value recorded after the round would carry the result.
This one does not.

This also settles a question about the current dataset, whose economy columns are named
`..._ObservedTimingUnknown` and are kept out of the round model for that reason (`ml/train.py`
excludes every round column with `Unknown` in its name). On the shared games the current "bank"
equals the new `Remaining Credits` in 61,913 of 62,137 team-rounds (99.64%). It is a buy-phase
value, so economy can be a model input on the new data.

**Two formats to handle in the import:**

- Values are written as `3.9k` in 2021 and 2022 and as `3900.0` from 2023. Every value parses, and
  every loadout value is a multiple of 100.
- `Type` uses different bands before and after 2023, so the label cannot be used across seasons.

  | Seasons | Bands by loadout value |
  |---|---|
  | 2021–2022 | Eco up to 5,000; Semi-eco 5,000 to 10,000; Semi-buy 10,000 to 20,000; Full buy from 20,000 |
  | 2023–2024 | Pistol on rounds 1 and 13; Eco up to 10,000; Half Buy 10,000 to 18,000; Full Buy from 18,000 |

  The import should compute one buy class from `Loadout Value` for all seasons.

**Overtime.** In 2021 and 2022 the file includes overtime rounds. From 2023 it stops at round 24,
so the 419 overtime maps with economy in 2023 to 2026 have none for their overtime rounds.

### 5. Identity

*Source: `q5_identity`.*

**Players and teams are identified by name in every match file. IDs exist only in a list of names
for each season.** That list has exactly one row per name, so within a season it cannot tell two
people with the same name apart.

| | Names | IDs | Names with more than one ID | IDs with more than one name | Names with no ID | Groups of names that differ only by case or spacing |
|---|---:|---:|---:|---:|---:|---:|
| Players, all seasons | 15,403 | 15,242 | 221 | 13 | 412 | 488 |
| Players, 2023 onward | 660 | 662 | 2 | 0 | 0 | 0 |
| Teams, all seasons | 4,000 | 4,030 | 37 | 6 | 1 | 33 |
| Teams, 2023 onward | 93 | 93 | 0 | 0 | 0 | 0 |

Identity is clean from 2023 and messy in 2021 and 2022. Of the 412 player names with no ID, 411 are
in 2021 and 1 in 2022. A player name appears on more than one team in a season for 3,480 of 11,176
names in 2021 and 1,102 of 7,565 in 2022, against 5, 8, 22 and 25 names in 2023 to 2026. These
may be transfers or different people with one name; the data cannot say which.

A check against the current dataset, which stores a player ID on each scoreboard row: of 46,690
current player rows in the shared maps, 45,874 (98.25%) find the same player ID through the new
data's name list. Of the 46,680 new rows, 41 have a name with no ID and 765 lead to a different
ID.

**Team names.** Match files always use full team names, never abbreviations (0 exceptions in every
file and season). `all_teams_mapping.csv` pairs abbreviations with full names: 3,524 rows, 3,314
abbreviations of which 208 stand for more than one full name, and an abbreviation for 3,432 of the
3,950 team names on the scoreboards. It is only good for display.

**One team is renamed in the files.** NRG appears as "Mega Minors" in the team columns of every
match file from 2023 to 2026 (261 maps: 66, 30, 66 and 99). `Match Name`, which reads "A vs B", and
`teams_ids.csv` have the right name. "Mega Minors" is also the name of a different team in an
earlier season (two maps in 2021), so keying teams on the team columns would merge two teams. The
fix is to take the two team names from `Match Name`; every usable map's `Match Name` splits into
exactly two names, and in 2021 and 2022 they always equal the team columns.

### 6. Coverage and shift between seasons

*Source: `q6_coverage`.*

| Season | Tournaments | Series | Maps | Rounds | Player names | Team names | Maps in stages named "Qualifier" |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 142 | 7,215 | 14,456 | 290,442 | 11,176 | 2,737 | 9,987 (69.09%) |
| 2022 | 58 | 3,842 | 8,860 | 179,795 | 7,565 | 1,572 | 5,606 (63.27%) |
| 2023 | 10 | 331 | 830 | 17,757 | 284 | 51 | 0 |
| 2024 | 15 | 434 | 1,104 | 23,377 | 260 | 44 | 0 |
| 2025 | 15 | 498 | 1,272 | 26,889 | 313 | 48 | 0 |
| 2026 | 15 | 622 | 1,588 | 33,714 | 385 | 63 | 0 |
| All | 255 | 12,942 | 28,110 | 571,974 | | | |

(Question 3 counts 12,947 series because it counts every series with a Match ID; this table counts
series with at least one usable map.)

**What each map has:**

| Season | Maps | Winner and side for every round | Economy | Every player-model input | Loadouts |
|---|---:|---:|---:|---:|---:|
| 2021 | 14,456 | 14,175 | 8,958 | 8,788 | none |
| 2022 | 8,860 | 8,710 | 8,787 | 8,766 | none |
| 2023 | 830 | 830 | 771 | 771 | 312 |
| 2024 | 1,104 | 1,101 | 815 | 815 | 320 |
| 2025 | 1,272 | 1,268 | 999 | 999 | 390 |
| 2026 | 1,588 | 1,587 | 1,216 | 1,214 | 478 |
| All | 28,110 | 27,671 (98.44%) | 21,546 (76.65%) | 21,353 (75.96%) | 1,500 |

**Where economy is missing.**

- **Early 2021.** By real date, on the shared maps, 7 of the 1,664 maps played from January to
  March 2021 have economy, against 3,004 of the 3,005 played from April 2021 on. In ID order, the
  first three tenths of 2021 have economy for 13 of 4,333 maps. In all, 41 tournaments of 2021
  (3,499 maps) have no economy at all.
- **China.** No map of the China leagues has economy from 2024 on, and Masters Shanghai 2024 has
  none either: 289 maps in 2024, 271 in 2025 and 372 in 2026, which is 23.51% of the maps of those
  three seasons. In 2023 the Champions China Qualifier has economy for 79 of 130 maps. The 932
  maps still have complete basic scoreboards, and 929 of them have a winner and a side for every
  round. None has every player-model input and none has loadouts.
- **Overtime from 2023**, as described under question 4.

**Scoreboard gaps.** Rows where a statistic is empty:

| Season | Scoreboard rows | Rating | KAST | ACS | ADR | Headshot % | First kills | First deaths | Kills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 143,656 | 54,209 | 54,199 | 220 | 428 | 449 | 222 | 418 | 10 |
| 2022 | 88,386 | 232 | 155 | 75 | 155 | 157 | 75 | 155 | 10 |
| 2023 | 8,300 | 590 | 590 | 90 | 590 | 590 | 580 | 590 | 0 |
| 2024 | 11,040 | 2,890 | 2,890 | 0 | 1,410 | 1,413 | 1,410 | 1,410 | 0 |
| 2025 | 12,720 | 990 | 920 | 30 | 970 | 920 | 960 | 959 | 0 |
| 2026 | 15,880 | 730 | 430 | 80 | 480 | 420 | 400 | 400 | 0 |

Rating is missing for 37.74% of 2021 rows and KAST for almost as many, so neither can be a required
model input.

**2021–2022 and 2023 onward are different competitions.** In 2021 and 2022 the data is mostly
open qualifiers: 69.09% and 63.27% of maps are in stages named "Qualifier", with 2,737 and 1,572
team names. From 2023 there are no qualifier stages and 44 to 63 team names a season. Play differs
too (2021 to 2024 only, to keep later outcomes unseen):

| Season | Rounds won by the attacking side | Maps won by 8 or more rounds | Mean winning margin | Maps that went to overtime | Rounds ended by detonation | Rounds ended by elimination | Maps per series |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | 49.23% | 35.31% | 6.19 | 8.67% | 6.54% | 71.22% | 2.0 |
| 2022 | 49.55% | 32.93% | 5.98 | 9.07% | 6.96% | 71.78% | 2.31 |
| 2023 | 50.93% | 23.98% | 5.13 | 12.41% | 11.04% | 64.58% | 2.51 |
| 2024 | 51.13% | 21.34% | 5.19 | 10.17% | 11.04% | 65.07% | 2.54 |

The earlier seasons have more one-sided maps, fewer overtimes and fewer rounds that end with a
detonation. The earlier seasons still share people with the later ones: 208 of 284 player names in
2023 and 236 of 385 in 2026 also appear in 2021 or 2022.

**`rounds_kills.csv` is not a kill feed.** Its `Kill Type` column holds only `2k` to `5k` and `1v1`
to `1v5`. Its multi-kill rows are 58.19%, 58.0%, 57.18%, 56.92%, 57.14% and 57.28% of the kills on
the scoreboards of the same maps, season by season. Single kills are absent.

### 7. The same games in the current dataset

*Source: `q7_same_games_in_the_current_dataset`.*

4,669 usable maps are in both datasets (linked by Game ID and Match ID). They were played from
January to December 2021. This is the only direct test of the new data against a second source.

| What | Agreement |
|---|---|
| Map name | 4,669 of 4,669 |
| Team order | Team 1 in the current data is Team A in the new data: team IDs match in the same order in 4,399 maps (94.22%) and in the other order in 0 |
| Team names | identical for Team 1 in 4,324 maps (92.61%) |
| Final score | 4,667 of 4,669, taking Team 1 as Team A |
| Round winner | 95,983 of 96,001 rounds (99.98%); every round the same in 4,646 of 4,647 maps |
| Side | 94,144 of the 94,144 rounds where the current data has a side. The other 1,857 rounds are all in overtime; the new derivation supplies them |
| How the round was won | one-to-one (Elimination = elim 67,681; Defused = defuse 19,161; Detonated = boom 6,977; Time Expiry = time 2,180), with 2 exceptions |
| Economy | current "bank" equals `Remaining Credits` in 61,913 of 62,137 team-rounds (99.64%); buy classes map one-to-one with 9 exceptions |
| Player rows | 45,874 matched on Game ID and player ID; the agent is the same in all of them |
| Kills, deaths, assists, ACS, first deaths | equal in all 45,874 rows; first kills in 45,872 |
| ADR | within 0.5 in 41,302 rows (90.03%) and within 2 in 43,723 (95.31%); 2,151 rows (4.69%) differ by more than 2 |
| Headshot % | within half a point in 45,506 rows (99.2%) |
| Clutches, plants, defuses | equal in all 29,494 rows with `kills_stats` |
| Multi-kills | 2Ks equal in 96.2% of rows, 3Ks 97.15%, 4Ks 98.71%, 5Ks 99.66% |
| `Econ` rating | equal in 88.74% of rows |

One thing to carry forward: ADR and the multi-kill counts are not identical in the two datasets,
so model results on the new data will not reproduce the current ones exactly even on the same
games.

### 8. Row counts for the proposed split

*Source: `q8_proposed_split`.* See [Proposed split](#proposed-split).

---

## Column mapping

The current dataset is three files. Each table lists every column and where it would come from.

### Games (`games_joined.csv`)

| Current column | Source in the new data | Note |
|---|---|---|
| `GameID` | `Game ID` in the season ID file | joined on the five-name key; 19 usable maps have none |
| `MatchID` | `Match ID` in the season ID file | |
| `Date` | **no source** | an order key can be built instead ([question 3](#3-time-order)) |
| `Patch` | **no source** | |
| `EventName` | `Tournament` | `Stage` and `Match Type` are new and worth keeping |
| `Map` | `Map` | |
| `Team1`, `Team2` | the two names in `Match Name` | not the team columns, because of the NRG rename |
| `Team1ID`, `Team2ID` | `teams_ids.csv`, looked up by name | same as the current ID for 4,399 of 4,669 shared maps |
| `Team1_FirstSide`, `Team2_FirstSide` | derived from win methods | 27,671 maps |
| `Team1_Rounds`, `Team2_Rounds`, `NumRounds` | `Team A Score`, `Team B Score` | |
| `GameWinnerSide` | derived from the score | |
| `Split` | the season | |

### Rounds (`rounds_normalized.csv`)

| Current column | Source in the new data | Note |
|---|---|---|
| `RoundNumber` | `Round Number` in `win_loss_methods_round_number.csv` | |
| `Team1_RoundWon`, `RoundWinnerSide` | `Outcome` per team, with the derived side | |
| `Team1_PreScore`, `Team2_PreScore`, post scores | running count of round winners | |
| `Team1_Side` | first side plus the swap rule | now covers overtime |
| `WinType_POST_ROUND` | `Method` | four values that map one-to-one |
| `Team1Bank_…`, `Team2Bank_…` | `Remaining Credits` in `eco_rounds.csv` | a buy-phase value; the `ObservedTimingUnknown` suffix can go |
| `Team1BuyType_…`, `Team2BuyType_…` | computed from `Loadout Value` | the file's `Type` changes meaning in 2023 |
| new | `Loadout Value` | the numeric value behind the buy class |

### Players (`players_joined.csv`)

| Current column | Source in the new data | Note |
|---|---|---|
| `PlayerID` | `players_ids.csv`, looked up by name within the season | 412 names have no ID and need a generated one |
| `PlayerName` | `Player` in `overview.csv` | |
| `TeamAbbreviation` | **no source in the match files** | `all_teams_mapping.csv` covers 3,432 of 3,950 team names. Only a check in `ml/preprocessing/audit.py` reads this column; the app shows full team names |
| `TeamSide` | whether `Team` is the map's Team A or Team B | |
| `Agent` | `Agents` | |
| `TeamWon`, `NumRounds` | from the map score | |
| `ACS`, `Kills`, `Deaths`, `Assists`, `PlusMinus`, `KAST_Percent`, `ADR`, `HS_Percent`, `FirstKills`, `FirstDeaths`, `FKFD_PlusMinus` | `overview.csv`, rows where `Map` is a map and `Side` is `both` | percentages are text such as `78%` |
| `Num_2Ks` to `Num_5Ks`, `OnevOne` to `OnevFive`, `Econ`, `Plants`, `Defuses` | `kills_stats.csv` | an empty cell means 0; no rows for 23.07% of maps |

### No source

- Match date and time.
- Game patch.
- Economy for the maps listed under question 6, and for overtime rounds from 2023.
- A full kill feed. The current dataset does not have one either.
- Team abbreviations for 518 of the 3,950 team names.

### New in this dataset

- Seasons 2022 to 2026.
- `Stage` and `Match Type` for every map (group stage, playoffs, bracket round).
- A side for overtime rounds.
- `Loadout Value` for each team and round.
- VLR `Rating` (missing for 37.74% of 2021 scoreboard rows).
- Scoreboards split by side (`attack`, `defend`) next to the whole-map row.
- Map picks and bans (`draft_phase.csv`) and series scores (`scores.csv`).
- Per-player weapon, armour and credits per round for one map of each series from 2023
  (`player_loadouts.csv`, 1,500 maps).
- Which rounds had multi-kills and clutches, and by whom (`rounds_kills.csv`).

---

## What breaks

Everything here depends on `Date` or `Patch`, which have no source. The audit found no endpoint or
view that depends on any other missing field.

### API

| Endpoint | What depends on a missing field |
|---|---|
| `GET /api/overview` | monthly `trends`, `coverage_start`, `coverage_end` (grouped by match date) |
| `GET /api/matches` | `date_from` and `date_to` filters; newest-first ordering; `date` and `patch` in each game |
| `GET /api/matches/{game_id}` | `date` and `patch` in the response |
| `GET /api/matches/{game_id}/players` | `date` and `patch` in the nested game |
| `GET /api/players/{player_id}/matches` | newest-first ordering |
| `GET /api/players/{player_id}/impact` | "latest game" is chosen by date when no game is given |
| `GET /api/players/{player_id}/trends` | `date` on each point; "latest 200 games" window |
| `GET /api/players/{player_id}/peer-ranges` | matches saved research rows to a game by `Date` and `Patch` |
| `POST /api/analysis/round` | takes `patch` as an input to the round model |
| `POST /api/analysis/coach` | compares with "strictly earlier series", chosen by date |

Ordering and "earlier than" can move to the order key from question 3. Date filters, the monthly
chart and the `date` and `patch` fields need a product decision: remove them, or replace them with
season, tournament and stage.

### Frontend

| View | What depends on a missing field |
|---|---|
| Home page, archive activity (`components/archive-activity.tsx`) | month-by-month chart that links into date filters |
| Matches list (`app/matches/page.tsx`, `components/match-list.tsx`) | date range filters; date shown on each row |
| Match page (`app/matches/[id]/page.tsx`) | patch and date shown in the header |
| Player page (`app/players/[id]/page.tsx`) | "Performance over time" chart with dates on the axis |
| Coach page (`app/coach/page.tsx`) | date of the game; history grouped by month |
| Models page (`app/models/page.tsx`) | text saying the round model uses the patch |
| `types/api.ts`, `lib/format.ts` | `Game.date`, `Game.patch`, date formatting |

### Models and scripts

- `ml/features/build.py`: `Patch` is a categorical input of both models (`ROUND_CAT` and
  `PLAYER_CAT`).
- `ml/features/history.py`: team ratings are updated in `Date` order and the code requires all
  maps of a series to share one timestamp.
- The train, validation and test split is made by date today.
- Scripts that read `Date` or `Patch`: `ml/evaluate.py`, `ml/improve.py`, `ml/models/context.py`,
  `ml/player_research.py`, `ml/preprocessing/audit.py`, `ml/train.py`, `scripts/check_holdout.py`,
  `scripts/import_data.py`, `scripts/optimize_player.py`, `scripts/peer_intervals.py`,
  `scripts/refine_peer_benchmarks.py`, `scripts/research_report.py`,
  `scripts/verify_peer_intervals.py`, `scripts/verify_player_optimization.py`,
  `scripts/verify_player_research.py`, `scripts/verify_research.py`.
- Every saved model, evaluation and research artifact was produced on the current data and would
  be rebuilt.

---

## Proposed split

Train on 2021–2024, validate on 2025, test on 2026. Seasons never overlap in Match ID, so the
split is exact.

| Part | Seasons | Series | Maps | Round rows | Round rows with economy | Player rows | Player rows with every model input |
|---|---|---:|---:|---:|---:|---:|---:|
| Train | 2021–2024 | 11,822 | 25,250 | 504,294 | 392,149 | 249,070 | 191,400 |
| Validation | 2025 | 498 | 1,272 | 26,804 | 20,701 | 12,720 | 9,990 |
| Test | 2026 | 622 | 1,588 | 33,697 | 25,310 | 15,880 | 12,140 |
| Train on 2023–2024 only | 2023–2024 | 765 | 1,934 | 41,086 | 33,057 | 19,340 | 15,860 |

Round rows are rounds with a winner and a side. Player rows are scoreboard rows of usable maps.

Three things to know about this split:

- **Training is dominated by the older seasons.** 2021 and 2022 supply 23,316 of the 25,250
  training maps (92.34%) and 463,208 of the 504,294 round rows (91.85%). Question 6 shows that
  these seasons are a different kind of competition. The last row of the table is the alternative:
  8.15% of the round rows, all from the same kind of competition as validation and test.
- **Validation and test are small next to training**: 5.32% and 6.68% of the training round rows.
  They are still 26,804 and 33,697 rounds.
- **Most validation and test players have been seen before.** 266 of the 313 player names in 2025
  appear in a training season (187 of them in 2023 or 2024), and 268 of 385 in 2026 (160 in 2023
  or 2024). For teams it is 44 of 48 and 45 of 63.

2026 should stay unopened until the choice between the two training sets has been made on 2025.

---

## Decisions needed

1. **Dates.** Live without them, replacing date features in the app with season, tournament and
   stage, or get them from somewhere else. The Match IDs are VLR's, and the current dataset shows
   that dates exist at the source for the series it shares with the new data. Fetching dates for
   all 12,947 series from VLR is a separate decision about its terms of use and has not been tried.
2. **Training scope.** All of 2021–2024, or 2023–2024 only. The recommendation is to run both and
   choose on 2025.
3. **Missing economy.** Economy can now be a round-model input, but it exists for 77.76% of
   training round rows. Either train the model to cope with missing economy, or serve
   economy-based predictions only where economy exists. China league maps from 2024 would be the
   visible gap.
4. **Patch.** Drop it as a model input, or use the season in its place.
5. **Player identity.** Accept name-based IDs with generated IDs for the 412 names that have none,
   knowing that 2021 and 2022 names are not reliable identities.

The archive has no licence file. Whether the data may be republished on a public site is outside
this audit; the answer is NOT FOUND in the data.

---

## Appendix: other commands

**Tests for the audit code:**

```
.venv/bin/python -I -m pytest ml/tests/test_vct.py scripts/tests/test_audit_vct.py -q
```

**The current dataset, and how much of it the new data also holds** (run from the repository
root with `.venv/bin/python -I`):

```python
import pandas as pd
from ml.preprocessing.vct import read_table, seasons

games = pd.read_csv("data/source/games_joined.csv", dtype=str, keep_default_na=False)
print(len(games), games.Split.value_counts().to_dict())
print(games.Date.min(), games.Date.max())
ids = pd.concat([read_table("data/vct", season, "ids") for season in seasons("data/vct")])
pairs = set(zip(ids["Game ID"], ids["Match ID"]))
games["in_new_data"] = [pair in pairs for pair in zip(games.GameID, games.MatchID)]
print(games.groupby(games.Date.str[:4]).in_new_data.agg(["size", "sum"]).to_dict("index"))
```

Result: 13,228 games (train 9,118, validation 2,191, test 1,919), dated 2020-07-31 to 2022-01-08.
By year: 2020, 3,040 games, 0 in the new data; 2021, 10,101 games, 4,681 in the new data; 2022, 87
games, 0 in the new data. Adding
`print(games[~games.in_new_data & games.Date.str.startswith("2021")].EventName.value_counts().head(8))`
lists the largest 2021 events that are missing; the first four are Valorant Elite Showdown (184
games) and three Game Changers series (125, 106 and 91 games). No tournament name in any season of
the new data contains "Game Changers".

**How the excluded 2021 rows overlap:**

```python
import pandas as pd
from ml.preprocessing.vct import clean_maps, read_table

maps = clean_maps(read_table("data/vct", 2021, "maps_scores"))
print(pd.crosstab(maps.ambiguous_key, maps.no_map_name))
```

Result: 14,456 rows with neither problem, 11 rows that only share a key, 18 that only lack a map
name, 2 with both.
