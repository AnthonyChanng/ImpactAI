# ImpactAI

**Explainable performance analytics for historical professional VALORANT.**

ImpactAI connects a reproducible machine-learning pipeline to a FastAPI backend, PostgreSQL
storage, and a responsive Next.js dashboard. Explore a player's match history, inspect contextual performance,
compare pre-round predictions with recorded outcomes, and generate coaching review priorities
linked to the underlying evidence.

**132,280 player-game records · 13,228 games · 273,163 rounds · July 2020–January 2022**

[Project overview](docs/project-overview.md) · [Model results](docs/evaluation.md) ·
[Methodology](docs/methodology.md) · [Development guide](docs/development.md) · [API reference](docs/api.md)

> **Project status:** working local application and research pipeline. A hosted demo is planned.
> The data represents historical professional matches; it does not describe live ranked gameplay.

## What you can do

- **Explore the archive.** Pick a month on the activity chart to open its matches, then narrow
  the list by map, event, or date. Each team appears beside its score on desktop and mobile.
  The player explorer also filters by name, agent, and map.
- **Review a specific round.** Step through the first half, second half, and overtime with
  the keyboard or on-screen controls. Compare the pre-round win estimate with the recorded
  winner. The URL preserves the selected round for sharing, reload, and browser Back.
- **Inspect a scoreboard player.** Choose **Inspect** to jump to that player's breakdown
  while keeping the selected round. Compare six component scores with historical peer references
  and view experimental ranges where research observations are available.
- **Inspect model explanations.** View local and global SHAP contributions for player-model
  estimates, alongside calibration, baselines, and evaluation slices.
- **Build an evidence-based review plan.** Browse a player's match history by month, including
  games beyond the most recent 100. Compare a performance with earlier same-agent games and
  follow a coaching observation to its source match. The coach checks each item's player, game,
  metric, and model version before displaying the report.

The core workflow runs without a paid language-model API.

## Measured results

The active model artifact, `v1-1c8c8207cf73`, was evaluated on the supplied chronological test
partition after model selection and calibration were frozen.

### Pre-round win probability

Four predictors of the round winner were scored on the same **39,585 held-out rounds**. These come
from 961 series, October 13, 2021 to January 8, 2022. Brackets are 95% intervals from 1,000
paired series-bootstrap resamples. Lower log loss, Brier score and calibration error (ECE) are
better; higher ROC-AUC is better.

| Model | Log loss ↓ | Brier ↓ | ROC-AUC ↑ | ECE ↓ |
|---|---:|---:|---:|---:|
| Constant 0.5 | 0.6931 | 0.2500 | 0.5000 | 0.0852 |
| Buy-type difference only (one feature) | 0.6144 [0.6107, 0.6176] | 0.2141 | 0.6938 | 0.0624 |
| Logistic regression on the model's features | 0.6637 [0.6613, 0.6661] | 0.2354 | 0.6144 | 0.0587 |
| **Active model: XGBoost + temperature calibration** | 0.6356 [0.6325, 0.6387] | 0.2235 | 0.6650 | 0.0542 |

- **The model beats the baselines that share its information.** Its log loss is 0.0281 lower
  than logistic regression on the same features (paired 95% CI 0.0261 to 0.0299), and 0.0575
  lower than the constant.
- **A one-feature economy baseline beats it.** The buy-type baseline's log loss is 0.0212 lower
  (95% CI 0.0183 to 0.0245). That baseline knows each team's buy for the round, which exists only
  after the buy phase. The model predicts before that point, from score and round history. Economy
  is the largest signal the model is missing.
- **Every model under-predicts Team1,** which wins 58.5% of test rounds. The model gives both
  team orders complementary probabilities by design, so it cannot use team order.

Method, intervals, ablations and the buy-type timing check are in the
[M3 results](docs/results.md#m3-honest-model-evaluation-with-real-baselines-2026-12-08).

### Retrospective player analysis

The separate postgame player model achieved **0.3623 log loss**, **0.1193 Brier score**, and
**0.9146 ROC-AUC** across **19,190 held-out player-game records**. It uses completed-game
statistics to estimate association with team victory. Its higher AUC is not evidence of causal
player impact or pregame forecasting ability.

The dashboard's contextual performance index is a separate, explicitly **heuristic** comparison
of combat, openings, damage, assists, objectives, and clutch counts.

[Full metrics](docs/evaluation.json) · [Baseline comparison](docs/baseline-evaluation.json) ·
[Evaluation report](docs/evaluation.md) · [Data audit](docs/data-audit.json)

### API latency on PostgreSQL

The player list used to aggregate all 132,280 player records on every request. Under load it also
returned HTTP 503 once PostgreSQL ran out of shared memory in Docker. Two fixes followed: more
shared memory for the database container, then per-player totals that each import computes once.
Results for the default page with 8 concurrent clients (median of 3 interleaved runs per version):

| `GET /api/players`, 8 concurrent clients | Before | After |
|---|---:|---:|
| p50 latency | 419.3 ms | **15.5 ms** |
| p99 latency | 965.6 ms | **33.7 ms** |
| Throughput | 16.9 req/s | **486.4 req/s** |
| Failed requests | 11 of 1,500 | **0 of 1,500** |

Measured with the committed benchmark (`make bench`) against PostgreSQL 17.11 in Docker Compose
on an Apple M2 laptop; the client, API, and database share one machine. Absolute numbers depend
on that setup.
[Method, query plans, and caveats](docs/results.md) · [All endpoints](docs/perf/players_benchmark.md)

## How the system works

```mermaid
flowchart LR
    A[Historical CSVs] --> B[Audit and chronological splits]
    B --> C[Feature engineering and training]
    C --> D[Versioned models and explanations]
    B --> E[Validated observations]
    D --> F[(PostgreSQL)]
    E --> F
    F --> G[FastAPI]
    D --> G
    G --> H[React dashboard]
    G --> I[Evidence-based coaching]
```

| Layer | Technologies |
|---|---|
| Dashboard | Next.js, React, TypeScript, Tailwind CSS, Recharts |
| API and storage | FastAPI, Pydantic, SQLAlchemy, PostgreSQL, Alembic |
| Machine learning | pandas, NumPy, scikit-learn, XGBoost, SHAP |
| Testing and tooling | pytest, Playwright, Ruff, ESLint, Docker Compose, GitHub Actions |

### Evaluation safeguards

- **Series stay together.** Games and player records from the same esports series never cross
  the supplied training, validation, and test partitions.
- **Preprocessing fits training data only.** Encoders, imputations, and peer references do not
  learn from validation or test observations.
- **Round inputs are explicitly pre-round.** The active model excludes current-round outcomes
  and the source's economy fields, whose timing the source never documents. A training-data check
  found the buy type is recorded in the round's own buy phase. Only the buy-type baseline uses
  it. Team-order swaps produce complementary probabilities.
- **Selection precedes testing.** Separate chronological validation segments select and calibrate
  models. Evaluation includes baselines, calibration, contextual slices, and series-bootstrap intervals.
- **Research stays identifiable.** Later experiments use previously inspected development data;
  their results are not presented as a fresh independent test or silently promoted to the active model.

See [methodology](docs/methodology.md) for feature definitions, exclusions, explanations, and limitations.

## Run locally

### Full application

Requires Docker Compose, a running Docker daemon, Python 3 for extraction, and an authorized copy
of `ImpactAI_Clean_Training_Data.zip`. **Source data and trained model artifacts are not bundled**
because redistribution rights for the supplied data have not been established.

From the repository root:

```bash
cp .env.example .env
python3 scripts/extract_data.py /path/to/ImpactAI_Clean_Training_Data.zip

docker compose build
docker compose up -d db
docker compose run --rm api python -m ml.preprocessing.audit
docker compose run --rm api python -m ml.train
docker compose run --rm api alembic upgrade head
VERSION=v1-...  # Replace with the candidate version printed by training.
docker compose run --rm api python -m scripts.import_data --version "$VERSION" --activate
docker compose up -d api frontend
```

Open the dashboard at **http://localhost:3000** and API documentation at **http://localhost:8000/docs**.
Training can take several minutes and several GB of memory. The frontend starts after the API's
readiness check confirms that observations and active-model predictions are imported.

To try round review after import, open [round 25 on Fracture](http://localhost:3000/matches/60670?round=25#rounds).
This game has four overtime rounds. Use **Next round** to follow the finish, then choose
**Scoreboards** and **Inspect** beside a player to see their performance in that game.

For native Python/Node setup, configuration, database details, and troubleshooting, see the
[development guide](docs/development.md). Compose defaults are intended for local development.

### Checks without the dataset

The automated software checks use small artificial fixtures. They require no private dataset,
trained models, or paid API. Use **Python 3.12** and **Node.js 22**; native XGBoost on macOS also
requires OpenMP (`brew install libomp`).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
pytest -q -m 'not dataset'

cd frontend
npm ci
npm run lint
npm run build
npm run typecheck
npx playwright install chromium
npm run test:e2e
```

Browser tests start an isolated fixture API and frontend automatically. These fixtures never
populate application data or reported model metrics. GitHub Actions runs Python checks against
SQLite and PostgreSQL, frontend checks, desktop/mobile browser workflows, and container builds.

On December 5, 2026, all 29 Playwright scenarios passed on both desktop Chrome and mobile
Chromium emulation (58 fixture checks). Against the local Docker dashboard and historical
PostgreSQL import, 50 checks passed. The other eight use fixture-specific data. To repeat the
historical-data checks with the full application running, run `E2E_DATASET=1 npm run test:e2e`
from `frontend/`. [Verification record](docs/verification.md#match-review--december-5-2026)

### Benchmark the API

With the full application imported, `make bench` starts PostgreSQL and the API with Docker Compose
and measures every endpoint in [`bench/endpoints.toml`](bench/endpoints.toml) at 1 and 8
concurrent clients. It prints a latency table and saves a JSON record under `bench/results/`.
`make explain-players` captures the PostgreSQL query plans for the player list. See the
[development guide](docs/development.md#api-latency-benchmark).

### Evaluate the round model against baselines

With the supplied CSVs extracted and the active artifact trained, `python -m ml.evaluate`
does the following:
- refits the baselines and scores them with the active model on the test period;
- writes [`docs/baseline-evaluation.json`](docs/baseline-evaluation.json) and the
  [reliability diagram](docs/figures/calibration.png).

It takes about a minute on an Apple M2. It stops with an error if it cannot reproduce the active
model's recorded test log loss.

## Repository guide

| Path | Contents |
|---|---|
| [`frontend/`](frontend/) | Dashboard, charts, shared hooks, and browser tests |
| [`backend/`](backend/) | API, database models, migrations, repositories, coaching, and tests |
| [`ml/`](ml/) | Data audits, features, model training, evaluation, and explanations |
| [`scripts/`](scripts/) | Data extraction/import, research experiments, artifact verification, and API benchmarks |
| [`bench/`](bench/) | Benchmark endpoint list and saved benchmark results |
| [`docs/`](docs/) | Architecture, methodology, metrics, performance results, research reports, and setup instructions |

For reproducible experiment commands and artifact formats, see the [research guide](docs/research.md).

## Scope and next steps

The dataset lacks movement, positioning, utility timing, communication, and kill-event sequences.
The system cannot establish causal player contribution, rank/MMR, or kill-by-kill win probability
added. SHAP explains model behavior; coaching thresholds remain descriptive heuristics.

- [ ] Add buy-phase economy to the round model. Develop it on validation and confirm it on a fresh
      holdout, because a one-feature buy-type baseline currently beats the model.
- [ ] Publish a working demo using data suitable for public distribution.
- [ ] Evaluate frozen candidates on a fresh chronological holdout.
- [ ] Have independent reviewers assess coaching relevance and usefulness.

The [validation plan](docs/validation-plan.md) defines the next evaluation steps.

---

Independent research project. Not affiliated with Riot Games.
