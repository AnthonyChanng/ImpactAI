# ImpactAI

**Explainable performance analytics for professional VALORANT matches.**

ImpactAI turns a public dataset of professional VALORANT matches into a PostgreSQL database, two
versioned machine-learning models, a FastAPI service and a Next.js dashboard. In the dashboard you
can browse matches and players, compare a win estimate made before each round with what happened,
and see how one player's performance compares with other players on the same agent and map.
Each result is recorded in a [results log](docs/results.md) with the command, commit and machine
behind it, and with what the result does not show.

The data covers the VALORANT Champions Tour (VCT), the game's professional circuit, for the
seasons 2021 to 2026: **27,380 maps and 559,386 rounds** in 12,757 series, with 273,800 player
scoreboard rows for 15,452 players. A *map* is one game. A *series* is one match between two
teams, made of one or more maps.

[Project overview](docs/project-overview.md) · [Results log](docs/results.md) ·
[Methodology](docs/methodology.md) · [Development guide](docs/development.md) ·
[API reference](docs/api.md) · [Data audit](docs/data-audit-vct.md)

## Data and credit

- **Source.** The Kaggle dataset
  ["Valorant Champion Tour 2021-2026 Data"](https://www.kaggle.com/datasets/ryanluong1/valorant-champion-tour-2021-2023-data),
  published by the Kaggle user `ryanluong1`. It was collected from VLR.gg, a site that records
  professional VALORANT matches. The link's address says 2021-2023; it is the same dataset.
- **No data in this repository.** No data file is committed: not the download, not the tables
  built from it, and not the predictions made for its rows. To run the project you download the
  dataset from Kaggle yourself. The repository holds the code and the results computed from the
  data, such as counts, metrics and timings. One trained model version is committed as well, in
  [`deploy/model/`](deploy/model/README.md) (7.7 MB), so that a host can serve it. It holds the
  fitted models and their evaluation, and no match rows.
- **Not affiliated.** This is a non-commercial fan project. It is not affiliated with or endorsed
  by Riot Games or VLR.gg.
- **What the dataset lacks.** It has no match dates, no game patch (the version of the game a
  match was played on) and no full kill feed: it lists only the kills that were part of a
  multi-kill or a clutch. So the project puts matches in an inferred order of play instead of
  ordering them by date, and it estimates nothing about what happens inside a round.

## What you can do

- **Browse the match archive.** Filter maps by season, tournament and map, or search for a
  tournament by name. Each row shows the tournament, stage, bracket round and score.
- **Review a map round by round.** Step through the rounds with the keyboard or the on-screen
  controls. Each round shows the model's win estimate made before the round, the recorded winner
  and, where the dataset has them, both teams' buys. The page address keeps the selected round,
  so a link, a reload and the browser's Back button all return to it.
- **Inspect a player on a scoreboard.** Choose **Inspect** to see that player's map broken into
  six parts: combat, openings, damage, assists, objectives and clutches. Each part is compared
  with players from the training seasons on the same agent and map. A part the dataset does not
  record for that map is named as missing; it is never shown as zero.
- **Follow a player through the archive.** The player explorer filters by name, agent, map and
  season. A profile charts the player's latest 200 maps in order of play and lists every map
  with its tournament.
- **See why the model said what it said.** Each player estimate comes with the inputs that moved
  it most, computed with SHAP, a standard method for attributing a model's output to its inputs.
  The models page shows calibration, every candidate model that was compared, and the limits of
  the evaluation.
- **Build a review plan from evidence.** The coach page compares one performance with up to nine
  of the player's earlier maps on the same agent, and links each observation to the map it came
  from. It works without a paid language-model API.

## Measured results

The numbers below describe model version `v1-4755c6c4a49d`. Both models were trained on seasons
up to 2024, chosen and calibrated on the 2025 season, and then scored once on the 2026 season.

Two terms are used throughout. *Log loss* is the penalty a predictor pays for the probability it
gave to what actually happened. Lower is better, and always answering 50% scores 0.6931. Brackets
hold 95% intervals from 1,000 bootstrap resamples of whole series, with every predictor scored on
the same resamples.

### Round winner, estimated before the round

The round model estimates the probability that a team wins the next round. Its inputs are the
map, the score, the side each team plays, the winner of the previous round, and both teams'
*economy*: the value of the equipment each team bought for the round and the credits it kept.
Those values are fixed when the buy phase ends, before the round is played.

It was compared with three simpler predictors on the 2026 season, which has 33,697 rounds in 622
series. The table gives log loss.

| Predictor | Rounds with economy (25,293) | All rounds (33,697) |
|---|---:|---:|
| Constant 50% | 0.6931 | 0.6931 |
| Buy-class difference alone (one input) | 0.6345 [0.6310, 0.6382] | 0.6492 [0.6460, 0.6525] |
| Logistic regression on the model's inputs | 0.6302 [0.6264, 0.6339] | 0.6416 [0.6384, 0.6450] |
| **ImpactAI round model** | **0.6223** [0.6186, 0.6261] | **0.6288** [0.6257, 0.6322] |

| Round model minus… | Rounds with economy | All rounds |
|---|---:|---:|
| Constant 50% | −0.0708 [−0.0745, −0.0670] | −0.0643 [−0.0675, −0.0609] |
| Buy-class difference alone | −0.0122 [−0.0141, −0.0103] | −0.0204 [−0.0226, −0.0181] |
| Logistic regression | −0.0079 [−0.0091, −0.0066] | −0.0128 [−0.0144, −0.0114] |

A team's *buy class* is eco, semi-eco, semi-buy or full-buy, read from the value of its
equipment. The round model is XGBoost, a gradient-boosted tree model, followed by temperature
calibration: one number, fitted on the 2025 season, that softens or sharpens every probability.

- **The first column is the fair comparison.** 8,404 of the 33,697 test rounds have no economy
  data. On those rounds the buy-class predictor has nothing to look at and answers 50%, while the
  round model answers with a second model trained without economy. The wider gap in the second
  column comes from that, not from skill.
- **The round model beats all three, by a small margin.** Where every predictor knows the buys,
  one input reaches 0.6345, and the round model's other inputs improve on it by 0.0122.
- On the rounds with economy the round model picks the winner 61.49% of the time, and its
  ROC-AUC, a measure of how well it ranks rounds from likely loss to likely win, is 0.6854.

Method, every metric and the calibration chart are in the
[results log: model evaluation](docs/results.md#rebuild-stage-4-both-models-retrained-on-the-vct-build-and-scored-once-on-2026-2026-12-08).
The numbers as data are in [`docs/vct-model-evaluation.json`](docs/vct-model-evaluation.json).

### Player model: how a finished stat line goes with winning

A second model reads one player's finished scoreboard for one map and estimates how strongly
that stat line goes with the player's team having won. It describes an association. It is not a
forecast, and it does not measure how much the player caused the win.

It was compared with two one-number predictors on the 15,870 player rows of the 2026 season:
K/D, which is kills divided by deaths, and ACS, the average combat score that the game itself
gives each player.

| Predictor | Log loss | ROC-AUC |
|---|---:|---:|
| K/D alone | 0.5326 [0.5235, 0.5422] | 0.8046 [0.7961, 0.8125] |
| ACS alone | 0.6482 [0.6451, 0.6514] | 0.6641 [0.6580, 0.6698] |
| **ImpactAI player model** | **0.4230** [0.4102, 0.4363] | **0.8832** [0.8747, 0.8911] |

The player model's log loss is 0.1097 lower than K/D alone [0.1038, 0.1154] and 0.2252 lower
than ACS alone [0.2140, 0.2354]. Its calibration error is not better than either predictor's.

The dashboard's *contextual index* is a separate thing: a plain average of the six parts listed
above, each compared with training-season players on the same agent and map. It is a heuristic
for reading a scoreboard, not a model output.

Details are in the same
[results log entry](docs/results.md#rebuild-stage-4-both-models-retrained-on-the-vct-build-and-scored-once-on-2026-2026-12-08).

### API latency

This is the baseline for the current data. The API ran as one uvicorn worker against PostgreSQL
17.11, with the client, the API and the database on one Apple M2 laptop. Each endpoint received
20 warm-up requests and then 500 timed ones, in three runs; the table gives the median of the
three runs with 8 clients at once. *p50* is the median response time, and *p99* is the time
that 99% of requests beat.

| Endpoint | What it serves | p50 | p99 |
|---|---|---:|---:|
| `GET /api/players` | Player list | 11.6 ms | 21.9 ms |
| `GET /api/matches` | Map list | 11.6 ms | 23.8 ms |
| `GET /api/matches/{id}/rounds` | One map's rounds and estimates | 15.4 ms | 46.4 ms |
| `GET /api/matches/{id}/players` | One map's scoreboard | 18.2 ms | 56.2 ms |
| `GET /api/players/{id}/matches` | One player's maps | 30.1 ms | 67.9 ms |
| `GET /api/tournaments` | Tournament list | 32.3 ms | 76.6 ms |
| `POST /api/analysis/coach` | Review plan | 24.1 ms | 58.9 ms |
| `POST /api/analysis/round` | A new round estimate | 59.9 ms | 103.3 ms |

- **No request failed:** 0 of 69,000 timed requests across the 23 endpoints measured.
- **The player list still meets its target** of a p99 under 50 ms with 8 clients. It measured
  21.9 ms, and 41.2 ms in the slowest of the three runs. The target was set when the list was
  fixed on a previous dataset half this size (see [Earlier work](#earlier-work)).
- **One endpoint is over 50 ms at p50.** `POST /api/analysis/round` runs the model and no
  database query. One request alone takes 8.4 ms, so eight clients are waiting for the one
  worker's processor.
- **Three runs do not pin a p99 down.** Several p99 values are above 50 ms, and their ranges
  across the three runs are wide.

All 23 endpoints, with one client and with eight, are in the
[full benchmark table](docs/perf/stage3a_benchmark.md). The method and its limits are in the
[results log: API measurements](docs/results.md#rebuild-stage-3a-the-api-on-the-vct-build-and-the-new-model-measured-again-2026-12-08).

### Import time, database size and memory

Measured on the same laptop, which has 8 GB of memory. Most are single runs.

| What | Measured |
|---|---|
| Build the tables from the Kaggle files | 18.3 s |
| Import those tables into an empty PostgreSQL database | 45.8 s |
| Train both models and score them on 2026 | 71.1 s |
| Import the model version's predictions and make it the served version | 67.6 s and 95.8 s (two runs) |
| Database size with the data alone | 307,369,651 bytes |
| Database size with one model version | 880,088,755 bytes |
| API start until it reports ready | 5.08 s |
| API process memory, native on macOS | 188.6 MiB when ready; 192.3 MiB at its highest across the three benchmark runs |
| API process memory in a Linux container limited to 512 MiB with no swap | 265.2 MiB at its highest; the limit was never reached |
| API start in that container when it is also held to a tenth of a CPU | 42.7 to 46.8 s over four starts; about a minute before the image compiled its Python files |

The API fits a 512 MB host. The importer does not: its physical footprint peaked at
1,904,511,280 bytes importing the data and at 2,730,707,752 bytes importing the model version.
The macOS figures are the *physical footprint*, which still counts memory the system has
compressed. Sources:
[dataset build](docs/results.md#rebuild-stage-2-the-vct-20212026-dataset-built-and-imported-2026-12-08),
[training](docs/results.md#rebuild-stage-4-both-models-retrained-on-the-vct-build-and-scored-once-on-2026-2026-12-08),
[import, size and memory](docs/results.md#rebuild-stage-3a-the-api-on-the-vct-build-and-the-new-model-measured-again-2026-12-08),
[the container and the tenth of a CPU](docs/results.md#in-a-container-the-image-512-mb-and-a-tenth-of-a-cpu).

### Limits of these results

- **Overtime rounds are no better than a coin flip.** On the 690 overtime rounds of the 2026
  season the round model's log loss is 0.6958, where a constant 50% scores 0.6931. Its accuracy
  there is 48.12%. No interval was computed for this slice.
- **The order of play is inferred.** The dataset has no dates, so the project orders series from
  tournament, stage and bracket-round names, with VLR.gg's match number as the tie-break. That
  order could be checked only against 2021, where a previous dataset has dates: it puts 14 of
  3,237 pairs of a team's consecutive series the wrong way round (0.43%). The rules were written
  while looking at those 2021 dates, and nothing checks them for 2022 to 2026. The split into
  training, validation and test seasons does not depend on the order; the two halves of 2025
  used for choosing and calibrating do.
- **About a quarter of rounds have no economy.** 429,993 of 559,386 rounds (76.87%) have it. The
  rounds that have it are not a random sample: 2021 has it for 62.2% of its rounds, 2022 for
  99.8%, and from 2023 on no overtime round has it.
- **Some 2026 player rows fall back to a wider comparison.** 2,641 of the 15,870 test rows have
  an agent or a map that the player model never saw in training, and it scores them with no
  agent or map in particular. For the contextual index, 11,060 test rows are compared with
  players on the same agent and map, 3,337 with players on the same agent on any map, and 1,473
  with all players.
- **The candidate list was committed after the first development run.** The list of models to
  compare was written before any was trained, but it was committed to Git after development runs
  on 2021–2025 had started. History can prove only the order of the commits from `1e7ea9b` on.
  The 2025 season was also looked at many times, so its numbers are optimistic; the 2026 numbers
  above are the ones to quote.
- **One test season, read once.** The intervals describe which of the 622 series were drawn,
  not how the models would do on another season.
- **Latency is from one laptop** that also ran the client and the database. Absolute numbers
  depend on that setup.

## How the system works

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
```

1. **Build.** `scripts/build_vct.py` reads the Kaggle files and writes eight tables. A map is
   kept only if it passes every check, for example that its round-by-round winners add up to its
   final score; nothing is repaired or filled in. 27,380 of 28,166 maps are kept. The build also
   assigns the order of play and a revision, which is a hash of its tables.
2. **Import.** `scripts/import_data.py` loads the build into PostgreSQL in one transaction. A
   database holds one build, and importing the same build again changes nothing.
3. **Train, in two steps.** The first step trains every candidate declared in
   [`ml/candidates.py`](ml/candidates.py) (19 for the round model, 21 for the player model)
   without loading a 2026 row. It chooses one per model on the first half of the 2025 series,
   fits the calibration on the second half, and writes the choice to
   [`ml/selection.json`](ml/selection.json), which is committed. The second step repeats the
   choice, stops if it differs from the committed record, and only then reads 2026, scores it
   once and writes the model version. The model that is served is the model that was scored.
4. **Import the model.** The version's predictions for every round and every player row go into
   the database, with per-player totals computed once so that the player list does not
   aggregate on every request.
5. **API.** One FastAPI service answers from PostgreSQL and loads the models for new round
   estimates. A value the dataset lacks is returned as `null`, never as zero or an average.
6. **Frontend.** A Next.js dashboard that reads only the API.

| Layer | Technologies |
|---|---|
| Dashboard | Next.js, React, TypeScript, Tailwind CSS, Recharts |
| API and storage | FastAPI, Pydantic, SQLAlchemy, PostgreSQL, Alembic |
| Machine learning | pandas, NumPy, scikit-learn, XGBoost, SHAP |
| Testing and tooling | pytest, Playwright, Ruff, ESLint, Docker, GitHub Actions |

Four rules keep the evaluation honest:

- **Seasons stay whole.** Every map of a series is in the same split: 2021–2024 for training,
  2025 for validation, 2026 for testing.
- **Preparation learns from training data only.** Encoders, fill-in values and the peer
  comparison groups never see a validation or test row.
- **Round inputs exist before the round.** The round model uses nothing recorded after the buy
  phase. Swapping the two teams gives the complementary probability.
- **The choice is frozen before the test.** The committed selection record names what was
  chosen and what it was chosen over, and the test run refuses to proceed if it cannot
  reproduce it.

See the [methodology](docs/methodology.md) for the inputs, the exclusions and the explanations.

## Run locally

The hosted copy is described under [Deploy](#deploy); these steps run everything on one
machine. You need Python 3.12,
PostgreSQL 17 (a container is enough), Node.js 22 for the dashboard, and the Kaggle dataset
linked [above](#data-and-credit). On macOS, XGBoost also needs OpenMP: `brew install libomp`.

**Put the Kaggle download in `data/vct/`**, unpacked so that the folder holds `vct_2021` to
`vct_2026`. That folder is ignored by Git.

The times in the comments are from the test machine, an Apple M2 laptop with 8 GB of memory.
Run every command from the repository root.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
cp .env.example .env

# An empty PostgreSQL 17 database. This starts a throwaway one in Docker.
docker run -d --name impactai-pg --shm-size 256m \
  -e POSTGRES_DB=impactai -e POSTGRES_USER=impactai -e POSTGRES_PASSWORD=change-me \
  -p 127.0.0.1:55432:5432 postgres:17
export DATABASE_URL=postgresql+psycopg://impactai:change-me@127.0.0.1:55432/impactai

# 1. Build the tables from the dataset: 18.3 s.
python -I -m scripts.build_vct data/vct --output data/normalized --report docs/vct-build-report.json

# 2. Create the schema (1.26 s) and import the tables (45.8 s).
alembic upgrade head
python -m scripts.import_data --observations data/normalized

# 3. Train both models and score them on 2026: 71.1 s. It prints the version name.
python -I -m ml.train

# 4. Import that version and make it the served one: one to two minutes.
python -m scripts.import_data --version v1-4755c6c4a49d --activate

# 5. Start the API. It reported ready 5.08 s after starting.
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the dashboard and open **http://localhost:3000**:

```bash
cd frontend
npm ci
npm run dev
```

`curl -s http://127.0.0.1:8000/ready` answers 200 once the data and the model version are
complete, and the API's own documentation is at **http://127.0.0.1:8000/docs**.

Step 3 uses the committed selection record. With the dataset files this project was built from,
the build's revision is `f79f87ff5c34` and training prints `v1-4755c6c4a49d`. If the Kaggle files
have changed since, the build has another revision and step 3 stops before it reads the test
season. `python -I -m ml.train --development` then writes a new selection record, and step 3
produces a version with a new name. Training's physical footprint peaked at 2,238,581,376
bytes.

The [development guide](docs/development.md) covers SQLite, settings, switching between model
versions, the benchmark scripts and troubleshooting. The Docker Compose files build, but the
Compose flow has not been run on this dataset; use the steps above.

### Checks that need no dataset

The automated checks use a small artificial dataset written by the test suite, so they need no
download, no trained model and no paid API.

```bash
ruff check backend ml scripts conftest.py
ruff format --check backend ml scripts conftest.py
pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py
pytest -q scripts/tests/test_model_release.py

cd frontend
npm ci
npm run lint
npm run typecheck
npm run build
npx playwright install chromium
npm run test:e2e
```

The Python suite builds the artificial dataset, trains a model version on it, imports it with
the real importer and serves every endpoint from it. The browser tests start their own fixture
API and run every scenario at desktop and phone size. GitHub Actions runs the Python checks on
SQLite and PostgreSQL, the frontend checks and the container builds.

## Deploy

A hosted copy runs at **<https://impactai-hazel.vercel.app>**: the dashboard on Vercel, the API
on Render and the database on Neon, all on free plans. The API's host puts it to sleep after 15
minutes without a request, and an uptime monitor requests it every five minutes to keep it
awake; if it has slept, the first page can take about a minute. The
[deployment guide](docs/deploy.md) gives the steps in order, a check for each, what a visitor
sees when the API has been asleep, what search engines are told about the site, and the limits
of the free plans. The API's host builds
[`backend/Dockerfile`](backend/Dockerfile) with the settings in [`render.yaml`](render.yaml), and
serves the model version in [`deploy/model/`](deploy/model/README.md). The database is filled
from your own machine, because the importer needs more memory than the free host has.

## Repository guide

| Path | Contents |
|---|---|
| [`frontend/`](frontend/) | Dashboard pages, charts and browser tests |
| [`backend/`](backend/) | API, database models, migrations, coaching rules and tests |
| [`ml/`](ml/) | Features, the candidate list, training, evaluation and explanations |
| [`scripts/`](scripts/) | Dataset audit and build, import, API benchmark and memory measurement |
| [`bench/`](bench/) | The benchmark's endpoint list and its saved results |
| [`deploy/`](deploy/) | The model version a hosted API serves, without its predictions |
| [`docs/`](docs/) | Results log, methodology, data audit, API reference, development guide and deployment guide |

Where to read next: the [results log](docs/results.md) for every measurement and its limits,
the [data audit](docs/data-audit-vct.md) for what the dataset contains, and the
[methodology](docs/methodology.md) for how the models and the index are defined.

## Earlier work

The project was first built on a different dataset: 13,228 maps played from July 2020 to
January 2022. The first three entries of the [results log](docs/results.md) were measured on it:
the API latency baseline, the fix for the slow player list, and the first model evaluation. They
are kept as the record of how the project got here, and so are the reports in
[`docs/experiments/`](docs/experiments/) and [`docs/evaluation.md`](docs/evaluation.md). The
player-list fix is still how the list works. The list used to aggregate every player row on
each request; computing per-player totals once at import took its p50 latency with 8 clients
from 419.3 ms to 15.5 ms and its p99 from 965.6 ms to 33.7 ms, and giving the database
container more shared memory took failed requests from 11 of 1,500 to none
([measured on the previous dataset](docs/results.md#m2-fix-the-slow-get-apiplayers-2026-12-08)).
The first model evaluation found that a one-input economy predictor beat the model of that
time by 0.0212 log loss, which is why the current round model reads economy.

## Scope

The dataset has no positions, no ability use, no communication and no full kill feed. The
project cannot say how much a player caused a win, cannot estimate a rank, and cannot follow
win probability within a round. SHAP explains what the model did, not what happened in the
game. The coach's thresholds are descriptive rules that no independent reviewer has assessed
yet; the [validation plan](docs/validation-plan.md) describes that review.

---

Non-commercial fan project. Not affiliated with or endorsed by Riot Games or VLR.gg.
