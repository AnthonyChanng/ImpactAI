# Methodology and boundaries

[Back to the project](../README.md) · [Results log](results.md) · [Data audit](data-audit-vct.md)

This page says how the data is prepared, how the two models and the contextual index are
defined, how they are evaluated, and what none of them can tell you. The measured numbers are in
the [results log](results.md).

Words used here: a **map** is one game. A **series** is one match between two teams, made of one
or more maps. A **season** is one year of the VALORANT Champions Tour (VCT). A **player row** is
one player's finished scoreboard line for one map.

## Data and its checks

The data is the Kaggle dataset "Valorant Champion Tour 2021-2026 Data", which was collected from
VLR.gg. It describes professional matches, not ranked play. The [data audit](data-audit-vct.md)
describes its files.

`python -I -m scripts.build_vct` turns the download into eight tables. A map is kept only if it
passes every check, and nothing is repaired or filled in. The checks include: the map has a
name and is not a showmatch; its round-by-round winners add up to its final score; its rounds
agree about which team attacked; and its scoreboard has ten players, five a side. 27,380 of
28,166 maps pass (97.21%), in 12,757 series, with 273,800 player rows and 559,386 rounds. The
results log counts the 786 excluded maps by the check each failed.

The build is deterministic. Its *revision* is a hash of its tables, and every model version and
database import is tied to one revision.

What the dataset does not have, and what the project does about it:

- **No dates and no game patch.** The build gives every series a place in an inferred *order of
  play*, from tournament, stage and bracket-round names, with VLR.gg's match number as the
  tie-break. It is an order, not a clock: it cannot say how many days passed between two
  series. It was checked against 2021 only, where a previous dataset has dates, and the rules
  were written while looking at those dates. Within one league phase of 2024 to 2026, the order
  of two series from different regions is not reliable.
- **Economy for about a quarter of rounds.** 429,993 of 559,386 rounds (76.87%) record what each
  team bought and kept. For the others the values are missing. They are stored and served as
  missing, never as zero.
- **Some scoreboard columns for some maps.** Older scoreboards lack damage, first kills, first
  deaths, headshot share, or the clutch and plant counts. Of the 245,260 training player rows,
  56,482 lack at least one input of the player model, nearly all of them the clutch and
  objective counts. A missing value stays missing everywhere: in the database, in the models'
  inputs and on the page.
- **No full kill feed.** Nothing is estimated inside a round.

## Splits and the evaluation protocol

The split is by season, so every map of a series is in the same part.

| Part | Seasons | Series | Maps | Rounds | Player rows |
|---|---|---:|---:|---:|---:|
| Training | 2021–2024 | 11,637 | 24,526 | 498,905 | 245,260 |
| Validation | 2025 | 498 | 1,267 | 26,784 | 12,670 |
| Test | 2026 | 622 | 1,587 | 33,697 | 15,870 |

The protocol has two steps, and the second cannot start until the first is committed.

1. **Development.** `python -I -m ml.train --development` loads no 2026 row. It trains every
   candidate declared in [`ml/candidates.py`](../ml/candidates.py): 19 for the round model and
   21 for the player model. The first 249 validation series, in order of play, choose one
   candidate per model by lowest log loss. The other 249 fit one *temperature* per model: a
   single number in the range 0.5 to 3 that divides the model's log-odds, which softens or
   sharpens every probability without changing their order. The step writes its choice and
   every candidate's validation score to [`ml/selection.json`](../ml/selection.json), the
   *selection record*, which is committed.
2. **The test run.** `python -I -m ml.train` repeats the selection, still without a 2026 row,
   and stops if it differs from the committed record. Only then does it load 2026, score it once
   and write the model version. The served model is the scored model; nothing is refitted on
   more seasons afterwards.

Each candidate has a *training scope*: all of 2021–2024, or only 2023–2024, the two seasons
closest to the validation season. The scope is chosen on validation like everything else.

Every declared candidate is also scored on the test season, uncalibrated, for reporting. None is
reselected. `python -I -m ml.evaluate` then compares the chosen models with baselines on the
same test rows. Its intervals come from 1,000 resamples of whole series, with every predictor
scored on the same resamples, because rounds and players of one series are not independent. The
seed is 42 throughout.

A model version's name, such as `v1-4755c6c4a49d`, is a hash of the build revision, the training
code, the locked package versions and the selection record. Changing any of them gives a new
version.

Two limits of the protocol are stated in the results log and repeated here. The candidate list
was written before the first training run but committed after development runs had begun, so
history proves only the commit order from `1e7ea9b` on. And the validation season chose the
candidates, the scopes and the temperatures, so validation scores are optimistic; the test
scores are the ones to quote.

## Round model: win probability before the round

The round model estimates the probability that a team wins the next round.

**Inputs.** The map; the round number; both teams' scores before the round and their difference;
the side the team plays; the phase (rounds 1–12, rounds 13–24, or overtime); and the result of
the previous round, with a neutral 0.5 in round one. The *economy* inputs are both teams'
loadout value (what their equipment for the round is worth) and remaining credits (what they
kept), the two differences, and the difference in *buy class*. A team's buy class is eco below
5,000 credits of loadout value, semi-eco from 5,000, semi-buy from 10,000 and full-buy from
20,000.

**Why economy is allowed.** These are buy-phase values, fixed before the round is played. The
[data audit](data-audit-vct.md#4-economy-timing) shows this on training seasons only: in round
one, loadout value plus remaining credits comes to about the same amount for every team, the
starting money, so money earned during the round is not in the numbers.

**Excluded.** The round's winner, how it was won and the score after it. A test changes a
round's result, its win method and the economy of later rounds, and checks that the round's
inputs do not move.

**Missing economy.** The candidates treat it in three ways: no economy input at all; one model
for every round, with economy marked missing where the data has none; or two models, one trained
on rounds with economy and a second, without economy inputs, for the rest. The third way was
chosen on validation. The chosen round model is XGBoost (gradient-boosted trees) of depth 5
trained on 2021–2024, with a fallback of the same kind for rounds without economy.

**Team order.** Which team the data calls "team 1" must not matter. Every training round is
shown from both teams' sides, and a prediction is the average of the model's answer and one
minus its answer for the swapped round, before the temperature is applied. Swapping the teams
therefore gives the complementary probability, to within floating-point error.

**Baselines.** A constant 50%; a one-input logistic regression on the buy-class difference; and
a logistic regression with the round model's inputs, scope and treatment of missing economy.

**What it is not.** It is a probability before the round, not a running estimate within it. It
does not see team strength, the players on the server or tactics. In overtime it does no better
than 50%.

## Player model: how a stat line goes with winning

The player model reads one player row and estimates how strongly that stat line goes with the
player's team having won the map.

**Inputs.** Per-round rates of kills, deaths, assists, first kills and first deaths; average
damage per round; headshot share; clutches won per round; plants plus defuses per round; and
the agent, the map and a length band (18 rounds or fewer, 19 to 24, more than 24).

**Excluded.** The player's identity, the side, and five columns the scoreboard also carries:
KAST, the economy rating, the two plus-minus columns and VLR.gg's rating.

**Candidates.** K/D alone, average combat score alone, damage alone, average combat score with
the agent, map and length band, logistic regressions on the full input set and on two smaller
ones, and XGBoost on the full set. The chosen model is XGBoost trained on 2023–2024. Two further
candidates also see the other nine players' scoreboards. Those nearly determine who won, so they
are reported as a diagnostic and can never be chosen.

**Missing and unseen values.** XGBoost is given a missing input as missing. Each prediction
names the inputs it lacked and any agent or map the model never saw in training; an unseen agent
or map contributes nothing to the estimate.

**What it is not.** It looks at the finished map, so it is an association with having won. It is
not a forecast, and it is not the player's share of the win. The dashboard never labels this
probability as an impact score.

## Contextual index (a heuristic)

The index compares one player row with training-season rows in a similar context. It has six
components:

| Component | What is measured |
|---|---|
| Combat | (Kills − deaths) per round |
| Openings | (First kills − first deaths) per round |
| Damage | Average damage per round |
| Assists | Assists per round |
| Objectives | (Plants + defuses) per round |
| Clutches | Clutches won (1v1 to 1v5) per round |

**Reference groups.** Means and variances are fitted on the training seasons only. They start
from all training rows and are then pulled toward narrower groups in turn: the same agent; the
same agent and map; the same agent, map and length band. A group with `n` rows that have the
component gets weight `n / (n + 50)` and the wider group keeps the rest, so a small group cannot
move the reference far. Variance is floored at 10% of the overall variance.

**Score.** Each component becomes a standardized value, clipped to the range −3 to 3. The score
is `50 + 15 × the mean of those values`, clipped to 0–100. A component the row lacks is left out
of the mean and named in the result; nothing is filled in for it.

**Percentile.** A score is ranked among training scores on the same agent and map when at least
50 exist, otherwise among those on the same agent, otherwise among all. The result says which of
the three was used. Ties share a rank.

**What it is not.** The equal weights are a design choice, not learned and not validated.
Clutch and objective counts have no count of opportunities and can reflect a role. A score made
from fewer than six components is ranked among scores made from all six. A low component is a
prompt to review a map, not proof of a mistake. The index is not a rank, a rating or a measure
of how much a player caused a result.

## Explanations and coaching

**Explanations.** For a tree model, each player estimate is explained with TreeSHAP, which
splits the model's output, in log-odds before calibration, among its inputs. A record stores the
starting value, the eight largest terms and the sum of the rest, so the terms add up to the
estimate. The effect of an input the row lacks is reported under a name that says it was
missing, never under the input's own name. These terms describe what the model did. They are
not causes.

**Coaching.** The coach reads one stored performance and up to nine of the player's maps on the
same agent from strictly earlier series. A component at or below −0.5 standardized units is a
candidate for review. It is called a repeated pattern only with at least four earlier maps of
which at least 60% cross the same threshold; otherwise it is labelled isolated or limited
history, and a report can find no clear weakness. A component the performance lacks is not
assessed. Every statement carries the player, map, metric and model version it came from. The
thresholds are descriptive rules that no independent reviewer has assessed; the
[validation plan](validation-plan.md) describes that review.

An optional language-model provider, configured on the server, may only reorder the verified
evidence items. Its free text and any number it invents are discarded, and a malformed answer
falls back to the fixed order. Nothing requires a paid provider.

## Artifacts and operations

Training writes a version directory with the models, their inputs' schema, the metrics, the
predictions for every round and player row, and a manifest of checksums. The models are stored
with Joblib, which can run code when loaded, so only locally trained files are ever loaded; the
checksums detect corruption, not a deliberate rewrite. No API accepts an uploaded model.

PostgreSQL stores the observations and, separately, each model version's predictions. An import
is one transaction and can be repeated without changing anything. A database holds one build,
and a model version is refused unless it was trained on that build. The API reads which version
to serve when it starts.

The application runs locally. Before exposing it to the internet it would need authentication,
rate limiting, TLS and backups. It does not scrape any site and does not connect to a Riot
account.
