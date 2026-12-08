# ImpactAI: project overview

[Back to the project](../README.md) · [Methodology](methodology.md) · [Results log](results.md)

ImpactAI is an analytics application for reviewing professional VALORANT matches. It runs
locally. The usual path through it is: find a player, open one of their maps, read how each part
of the performance compares with other players on the same agent and map, and then ask the coach
page for review priorities that point back to that record.

The data is the Kaggle dataset "Valorant Champion Tour 2021-2026 Data", collected from VLR.gg.
After the project's checks it holds **27,380 maps, 12,757 series, 559,386 rounds and 273,800
player rows for 15,452 players**, from the seasons 2021 to 2026. A *map* is one game, a *series*
is one match between two teams, and a *player row* is one player's scoreboard line for one map.
It is not a live connection to the game and it does not describe ranked play.

## How the pieces work together

```mermaid
flowchart LR
    A[Kaggle CSV files] --> B[Build: checked tables<br/>and an order of play]
    B --> C[(PostgreSQL)]
    B --> D[Train: choose on 2025,<br/>score once on 2026]
    D --> E[Model version: models,<br/>predictions, explanations]
    E --> C
    C --> F[FastAPI]
    E --> F
    F --> G[Next.js dashboard]
    F --> H[Evidence-based coaching]
    H --> G
```

**Build.** `scripts/build_vct.py` reads the download and writes eight tables. A map is kept only
if it passes every check, such as round winners that add up to the final score and a scoreboard
of ten players. Nothing is repaired or filled in. The dataset has no dates, so the build also
gives every series a place in an inferred order of play. The result has a revision, a hash of
its tables, and everything later is tied to it.

**Training.** pandas and NumPy prepare the inputs; scikit-learn and XGBoost fit the models. The
split is by season: 2021–2024 for training, 2025 for validation and 2026 for testing, so a series
is never divided. The candidates are declared in code before any is trained. A first step
chooses among them on 2025 without loading a 2026 row and writes a selection record, which is
committed. A second step refuses to run unless it reproduces that record, and only then scores
2026, once. The output is a versioned directory with the models, their predictions for every
round and player row, the explanations and checksums.

**Storage and serving.** SQLAlchemy models and Alembic migrations hold tournaments, series, maps,
teams, players, player rows, rounds, model versions, predictions and coaching reports in
PostgreSQL. Each import is one transaction and can be repeated without changing anything.
FastAPI and Pydantic expose typed endpoints with filters and pagination. Predictions are stored,
so an ordinary page request does not run a model; only a request for a new round estimate does.
A value the dataset lacks is returned as `null`, never as zero.

**Dashboard.** Next.js, React, TypeScript, Tailwind CSS and Recharts provide the overview, the
match archive and round review, the player explorer and profiles, the agents page, the models
page and the coach page.

## What each output means

| Output | How it is produced | What it tells you |
|---|---|---|
| Contextual index and percentile | Six components, each standardized against training-season players in the same context, averaged with equal weights on a 0–100 scale | A description of how a stat line compares with peers. It is a heuristic |
| Component peer means | Reference means that start from all players and are pulled toward the same agent, then the same agent and map, then the same agent, map and map length | Whether combat, openings, damage, assists, objectives or clutches were above or below what similar players recorded |
| Win association (player model) | XGBoost on one player's finished scoreboard, with agent, map and map length | How strongly that stat line goes with the team having won. It is not a forecast and not the player's share of the win |
| Round win probability (round model) | XGBoost on what is known before the round: map, score, side, previous round and both teams' buys | A probability for the round about to be played, not a running estimate within it |
| Model explanation | SHAP terms for the player model | Which inputs moved the model's output. It is not proof of cause |

The index combines combat, opening duels, damage, assists, objectives and clutches. Small peer
groups fall back toward wider ones, and the page shows which group was used. A component the
scoreboard does not record for a map is named as missing and left out; it is never counted as
zero. **The win-association probability is never relabelled as an impact score.**

The coach describes strengths and review priorities from the stored component values and peer
means. It compares a performance with up to nine of the player's earlier maps on the same agent,
separates a repeated pattern from an isolated dip or a short history, and can report no clear
weakness. Its thresholds are descriptive rules that no independent reviewer has assessed. Each
statement links to the map, player, metric and model version behind it. It works without a paid
language-model API; an optional provider may only reorder the verified evidence.

## What is measured

The [results log](results.md) holds every measurement with its command, commit and machine. For
the current data it records the dataset build, both models scored on the 2026 season against
baselines, the API's latency and memory, and the dashboard checked against the real API. The
[README](../README.md#measured-results) summarizes them.

## What is verified, and what is not

Automated checks cover the build's rules, the season split, the inputs each model may read,
the frozen peer references, missing and unseen values, team-swap symmetry of the round model,
checksums of a model version, database constraints and migrations, every API endpoint, the
coach's grounding, and the dashboard's pages at desktop and phone size. They run on a small
artificial dataset, so they need no download; a separate set runs against the real build when it
is present. The [development guide](development.md#verification) gives the commands.

These checks support the behaviour that was implemented. They do not show that every input is
handled or that the models are the best possible.

The limits that matter most:

- The dataset has no positions, no ability use, no communication and no full kill feed. The
  project cannot say how much a player caused a win, cannot estimate a rank, and cannot follow
  win probability within a round.
- The order of play is inferred, because the dataset has no dates.
- About a quarter of rounds have no economy data, and the round model is no better than 50% in
  overtime.
- One season, 2026, was the test, and it was read once.
- The coach's rules have not been reviewed by people who coach. The
  [validation plan](validation-plan.md) describes that review; it has not been run.
- The saved "expected range" comparisons from earlier research apply to a previous dataset
  only, so the dashboard reports them as unavailable.

## Earlier work on a previous dataset

The project was first built on a different dataset of 13,228 maps played from July 2020 to
January 2022. The first three entries of the results log, the [evaluation report](evaluation.md)
with its JSON files, the reports in [`experiments/`](experiments/), the
[verification record](verification.md) and the [research guide](research.md)'s experiment
commands all describe that dataset and the models trained on it. They are kept as written, as
the record of how the project got here. Their numbers must not be compared with the current
ones: the data, the split and the models are different.
