# Development guide

[Back to the project](../README.md) · [API reference](api.md) · [Research guide](research.md)

## Rebuild in progress: the VCT 2021–2026 dataset

The database schema at head holds the VCT dataset, not the one the rest of this guide describes.
Stages 2 and 4 of the rebuild are done: the data can be built and imported, and both models are
trained on it. The API and frontend (stage 3) still expect the old dataset, so **the quick start
below does not work at head**. See the stage 2 and stage 4 entries in the
[results log](results.md) for what fails.

What works now, from the repo root, with the Kaggle dataset unpacked in `data/vct/`:

```bash
python -I -m scripts.build_vct data/vct --output data/normalized --report docs/vct-build-report.json
alembic upgrade head            # needs a new, empty database
python -m scripts.import_data --observations data/normalized
python -I -m ml.train           # verifies or trains the version that ml/selection.json describes
python -m scripts.import_data --version v1-4755c6c4a49d
python -I -m ml.evaluate --version v1-4755c6c4a49d
```

- The build writes eight CSVs and `quality_report.json` to `data/normalized/` (git-ignored).
- The migration refuses a database that already holds matches, players or rounds. Rows of one
  dataset cannot be given the other's columns.
- Importing the same build again changes nothing. A database holds one build; another build is
  refused.
- Training has two steps. `python -I -m ml.train --development` loads no 2026 row, compares
  every candidate in `ml/candidates.py` on 2025 and writes `ml/selection.json`. That file is
  committed before `python -I -m ml.train` is run: the second step repeats the selection,
  stops if it differs from the file, and only then reads 2026 and writes
  `ml/artifacts/<version>/`. A new selection record is a new version.
- `python -m scripts.import_data --version ...` needs a version trained on the imported build.
  Add `--activate` to make it the served version; nothing has been activated yet.

## Quick start with Docker Compose

Install Docker with a running daemon and Python 3 (only needed to extract the provided archive).
Supply your authorized `ImpactAI_Clean_Training_Data.zip`; data and trained artifacts are not
distributed in Git because source licensing was not supplied.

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

Open **http://localhost:3000**. API docs: **http://localhost:8000/docs**.
Compose starts the frontend only after `/ready` confirms that observations and active-model
predictions are completely imported. `/health` checks database connectivity and reports whether
models are loaded; it does not imply an import is complete. Inspect startup with
`docker compose ps` and `docker compose logs api`.
`docker compose down` stops services without deleting the database volume. Do not use `down -v`
unless you intend to delete the local database. Default credentials are development-only; replace
them through environment variables for deployment. URL-encode special characters in connection URLs.

Training uses the full data, not a synthetic demo. It can take several minutes and several GB of
RAM including dependency/build caches. Leave a few GB of disk space for data, predictions, database,
feature datasets, and build artifacts. Models and calibration are trained before any import/API use.

## Native development

Requirements: Python 3.12, Node 22 (Node ≥20.9 supported by Next.js), npm, and PostgreSQL 17.
On macOS, install OpenMP for XGBoost: `brew install libomp`. Linux needs `libgomp1`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
cp .env.example .env
python scripts/extract_data.py /path/to/ImpactAI_Clean_Training_Data.zip
python -m ml.preprocessing.audit
python -m ml.train
```

Start PostgreSQL (for example `docker compose up -d db`) and set `DATABASE_URL` in `.env`.
Then:

```bash
alembic upgrade head
VERSION=v1-...  # Use the candidate version printed by training.
python -m scripts.import_data --version "$VERSION" --activate
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

For a database-free-service smoke test, set `DATABASE_URL=sqlite:///./data/impactai.db` in `.env`
before migration/import/startup. SQLite is a local convenience; PostgreSQL is the deployment
database. Avoid running a bulk SQLite import while serving traffic because its writer lock can
delay coaching writes. The local SQLite connection pool serializes database sessions; use one API
process with SQLite and PostgreSQL for concurrent deployment. PostgreSQL migrations and full
imports were independently verified.

`DATA_DIR` and `ARTIFACT_DIR` configure the importer/API. Training accepts `--data-dir` and
`--output` (defaults: `data/source`, `ml/artifacts`). Always run Python commands from the repo root.
Next.js proxies `/api/*` to `BACKEND_URL` (default `http://127.0.0.1:8000`). To change that target,
set it in the frontend process environment **before building**; Docker sets it through a build arg.
The repository-root `.env` is read by Python and Compose, not automatically by Next.js.

## Model releases and rollback

Training writes an immutable candidate under `ml/artifacts/VERSION`. Its metrics are in
`metrics.json` alongside the bundle. The running API loads `current.json` at startup.
Record the current version before switching. Use the artifact directory and database for the
same deployment throughout.

1. Stage a candidate with `python -m scripts.import_data --version "$VERSION"`. The importer
   verifies checksums and source hashes, then checks observation and prediction counts before
   committing. The API continues serving its current version.
2. Activate with `python -m scripts.import_data --version "$VERSION" --activate`. This can
   also perform the initial import. A failed import rolls back the transaction. If the import
   commits and the pointer write fails, rerun the same command.
3. Restart the API (`docker compose restart api` under Compose) and check `GET /ready`.
   Its response includes the active version and counts. To roll back, run the activation
   command with the previous version, restart, and check readiness again.

The no-argument import command continues to import or repair the active version. Existing
`current.json` files and versioned bundles remain compatible.

Each import also rebuilds that version's rows in `player_summaries`, the precomputed per-player
totals behind the unfiltered `GET /api/players` listing. Agent and map filters still aggregate
live. Summaries are kept per version, so activation and rollback need no rebuild. `/ready`
reports 503 until a version's summaries cover every player record. Migration `c4e2a9d7f1b3`
backfills them for databases imported before the table existed, and rerunning the import
rebuilds them without reloading records.

## API latency benchmark

`make bench` runs against PostgreSQL, the source of truth for performance numbers. It requires
the Compose quick start above (imported data and an active model) and the native Python
environment for the client. The target rebuilds and starts `db` and `api`, waits for `/ready`,
then runs `python -m scripts.bench_api`. For each endpoint in `bench/endpoints.toml` it sends 20
warmup requests and 500 measured requests, at concurrency 1 and then 8. The client is closed-loop:
each connection sends its next request only after the previous response arrives.

Each run prints a Markdown table of p50/p95/p99/max latency, throughput, and errors by HTTP status
or transport exception, and exits non-zero if any measured request failed. It also saves
`bench/results/<UTC time>-<git SHA>.json` with the command, SHA, hardware, Docker VM resources,
PostgreSQL version, model version, and imported row counts. Commit before benchmarking. Runs from a
working tree with tracked-file changes get a `-dirty` suffix and a warning. Record results that
matter in [results.md](results.md).

Keep the machine awake and on the same power source for every run you compare. On macOS,
`make bench` runs under `caffeinate -is`, but closing the lid on battery still sleeps. Each result
records the power source, Low Power Mode, and `suspended_seconds`: wall-clock time the monotonic
clock missed. A run suspended for more than 2 seconds exits with code 3 and must be discarded.
`python -m scripts.bench_compare` summarizes repeated runs per stage and flags suspended runs.

To benchmark another server, such as native `uvicorn` on SQLite, run the script directly and
label the database honestly:

```bash
python -m scripts.bench_api --base-url http://127.0.0.1:8000 \
  --database "SQLite (data/impactai.db, local file)" --server "native uvicorn, 1 worker"
```

`make bench-down` stops `api` and `db` without deleting the database volume.

## Verification

Start with checks that work on a clean checkout without datasets or trained models:

```bash
pytest -q -m 'not dataset'
ruff check backend ml scripts conftest.py
ruff format --check backend ml scripts conftest.py
```

These use small artificial fixtures solely to test software invariants: migration upgrade/downgrade,
foreign keys, probability bounds, readiness, feature history, context scoring, serialization,
checksum validation, and provider fallback. They never populate the dashboard or reported metrics.
The GitHub Actions workflow runs these against SQLite and an isolated PostgreSQL database, plus
frontend lint/type/build checks and container builds. The workflow does not require private data
or run paid providers. To exercise the PostgreSQL test path locally, use an **empty database named
`impactai_test`** and set `TEST_DATABASE_URL` to its connection URL.

Dataset-marked ML tests need the supplied datasets and a completed training run. Real-record API
tests seed a temporary database from one match in the local SQLite import; they do not modify
your application PostgreSQL data. `pytest` skips these tests when prerequisites are missing;
`--require-dataset` fails instead, so a full integration run cannot silently omit them.
If you used PostgreSQL above, create the isolated SQLite fixture database once:

```bash
DATABASE_URL=sqlite:///./data/impactai.db alembic upgrade head
DATABASE_URL=sqlite:///./data/impactai.db python -m scripts.import_data
pytest -q --require-dataset
cd frontend
npm run typecheck
npm run lint
npm run build
```

The suite covers corrupted score histories, grouped chronology, current-round leakage, symmetry,
unknown-context fallbacks, deterministic fitting, schema mismatch, checksum rejection, SHAP
additivity, all major APIs, invalid/missing data, filtering, and coaching evidence/cache consistency.

For deterministic browser tests without private data or trained models:

```bash
cd frontend
npx playwright install chromium
npm run test:e2e
# Alternatively use an installed Chrome browser:
PLAYWRIGHT_CHANNEL=chrome npm run test:e2e
```

The test runner starts a test-only fixture API on port 18001 and Next.js on port 3100.
Artificial fixtures are confined to `frontend/tests`; they never populate application storage or
reported model metrics. CI runs these desktop/mobile workflows and retains failure traces/screenshots.
For integration against a running application with the original imported dataset, run
`E2E_DATASET=1 npm run test:e2e` (default port 3000; override with `TEST_BASE_URL`).

Tests cover player search → match selection → round analysis → coach evidence, pending-report
cancellation, URL navigation/Back/Forward, filter persistence, debouncing and caching, retries,
experimental ranges, overview counts, agent filtering, and viewport overflow. Test reports
are in `frontend/playwright-report`; failures include traces. [Verification record](verification.md)
distinguishes executed checks from configuration-only coverage.

## Production build

```bash
cd frontend
npm ci
npm run build
npm run start
```

The native start script serves the standalone Next.js output on **127.0.0.1:3000** and copies
static assets into that output. Container startup binds within the container; Compose exposes
ports only on the host loopback interface. API is a single FastAPI service; no queues or external
microservices are necessary. Add infrastructure-specific auth, TLS, backups, and rate limiting
before internet deployment. Restart the API after publishing a newly trained/imported model version.


## Source-data notes

The archive's original preprocessing script is retained in `data/source` for provenance. Its
missing raw inputs are not required for auditing or training from the supplied clean files.
The application does not scrape third-party sites or connect to a live Riot account.
