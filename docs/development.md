# Development guide

[Back to the project](../README.md) · [API reference](api.md) · [Research guide](research.md)

## Status

The data, both models, the API and the frontend run on the Kaggle dataset "Valorant Champion
Tour 2021-2026 Data" (VCT); the measurements are in the [results log](results.md). The project
was first built on a different, earlier dataset, which this guide calls the previous dataset.
One part has not been run on the VCT data:

- **The Docker Compose flow.** `docker compose config --quiet` and `docker compose build` pass,
  as in CI. A Compose database volume that still holds the previous dataset is refused by the
  migration, and `ml/artifacts/current.json` must name a model version imported into the
  Compose database before the `api` service can start. Use the native flow below. The `api`
  service mounts `ml/artifacts` and `data/research` read-only and nothing else; the importer
  runs on the host.

## Requirements

- Python 3.12. On macOS, XGBoost needs OpenMP: `brew install libomp`. Linux needs `libgomp1`.
- PostgreSQL 17. A container is enough; see the first step below.
- The Kaggle dataset "Valorant Champion Tour 2021-2026 Data", unpacked so that `data/vct/`
  holds `vct_2021` … `vct_2026`.
- Node 22 and npm, only for the frontend.

Neither the dataset nor anything made from it is in Git: not the build in `data/normalized/`,
not the models and predictions in `ml/artifacts/`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
cp .env.example .env
```

Run every command from the repo root. Python that reads the dataset or the build runs with
`-I`, and takes its paths as arguments: the dataset is a download, so nothing in or beside it
may be picked up as code.

## The flow: build, migrate, import, train, import the model, run

Times and sizes measured on one laptop are summarized in the
[README](../README.md#import-time-database-size-and-memory) and recorded in the
[results log](results.md).

### 0. A database

Any new, empty PostgreSQL 17 database. For a throwaway one:

```bash
docker run -d --name impactai-pg --shm-size 256m \
  -e POSTGRES_DB=impactai -e POSTGRES_USER=impactai -e POSTGRES_PASSWORD=change-me \
  -p 127.0.0.1:55432:5432 postgres:17
export DATABASE_URL=postgresql+psycopg://impactai:change-me@127.0.0.1:55432/impactai
```

`--shm-size 256m` matters: parallel queries keep hash tables in `/dev/shm`, and Docker's 64 MB
default ran out under concurrent requests (see
[the player-list fix](results.md#m2-fix-the-slow-get-apiplayers-2026-12-08) in the results
log). `DATABASE_URL` can also be set in
`.env`. URL-encode special characters in the password. Remove the container and its data with
`docker rm -f -v impactai-pg`.

### 1. Build the tables from the dataset

```bash
python -I -m scripts.build_vct data/vct --output data/normalized --report docs/vct-build-report.json
```

Writes eight CSVs and `quality_report.json` to `data/normalized/`. A map is kept only if it
passes every check; nothing is repaired or filled in. The report carries the build's revision,
a hash of its tables. Everything later is tied to that revision.

### 2. Migrate

```bash
alembic upgrade head
```

The migration refuses a database that already holds matches, players or rounds: rows of the
previous dataset cannot be given the new columns.

### 3. Import the observations

```bash
python -m scripts.import_data --observations data/normalized
```

One transaction. A database holds one build: importing the same build again changes nothing,
and another build is refused.

### 4. Train

```bash
python -I -m ml.train
```

Training has two steps. `python -I -m ml.train --development` loads no 2026 row, compares every
candidate in `ml/candidates.py` on 2025 and writes `ml/selection.json`. That file is committed
before the second step. `python -I -m ml.train` repeats the selection, stops if it differs from
the file, and only then reads 2026 and writes `ml/artifacts/<version>/`. With the committed
`ml/selection.json` the version is `v1-4755c6c4a49d`; a new selection record is a new version.
`python -I -m ml.evaluate --version <version>` writes the evaluation in `docs/`.

### 5. Import the model version and activate it

```bash
python -m scripts.import_data --version v1-4755c6c4a49d --activate
```

One transaction: the version's predictions for every player record and round, and the two
per-player summaries made from them (all time, and per season). The version is refused unless
it was trained on the imported build. `--activate` then writes
`ARTIFACT_DIR/current.json`, the pointer the API reads when it starts. Without `--activate`
the version is imported and verified, and the pointer is left alone.

`ARTIFACT_DIR` defaults to `ml/artifacts`. To serve a version without changing that
directory's pointer, give the importer and the API another directory that links to the version:

```bash
mkdir -p /tmp/impactai-artifacts
ln -s "$PWD/ml/artifacts/v1-4755c6c4a49d" /tmp/impactai-artifacts/
export ARTIFACT_DIR=/tmp/impactai-artifacts
python -m scripts.import_data --version v1-4755c6c4a49d --activate
```

### 6. Run the API

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
curl -s http://127.0.0.1:8000/ready
```

`/ready` answers 200 once the observations, the active version's predictions and both player
summaries are complete, and 503 with the reason until then. `/health` says that the
process is up and whether models are loaded; it asks the database nothing, so a host can call
it often without keeping a sleeping database awake. API docs: `http://127.0.0.1:8000/docs`.
One process, one worker. Restart it after activating another version.

### SQLite

`DATABASE_URL=sqlite:///./data/impactai-vct.db` works for the same commands and is what the
test suite uses by default. Give the file a new name: a `data/impactai.db` that holds the
previous dataset cannot be migrated. SQLite is a local convenience: its connection pool
serializes database sessions, so use one API process and do not import while serving. The full
VCT import has been run on PostgreSQL only; on SQLite the suite imports the small artificial
build.

### Settings

`DATABASE_URL`, `ARTIFACT_DIR`, `PEER_INTERVAL_DIR`, `CORS_ORIGINS` and the optional
`COACH_LLM_*` are read from the environment or `.env`. `PEER_INTERVAL_DIR` names a saved
research run; no run exists for this build, so the peer-range endpoint answers "unavailable"
whether or not the directory is there.

Four kinds of setting exist for a public host and are off locally:

- `CDN_CACHE_SECONDS` (default `0`). When it is above zero, a successful `GET` under `/api`
  answers with `Cache-Control: public, max-age=60` and `CDN-Cache-Control: max-age=<seconds>`,
  so a CDN in front of the API may keep the answer. `/health`, `/ready`, `POST` requests and
  errors never carry them.
- `STORE_COACH_REPORTS` (default `true`). When it is `false`, `POST /api/analysis/coach`
  computes and returns its report and neither reads nor writes the `coaching_reports` table.
- `RATE_LIMIT_CLIENT_READS`, `RATE_LIMIT_TOTAL_READS`, `RATE_LIMIT_CLIENT_COMPUTE` and
  `RATE_LIMIT_TOTAL_COMPUTE` (default `0`, no limit). Requests allowed in 60 seconds, from one
  caller address and from all callers together, for `GET` requests under `/api` and for the
  `POST` requests. Past a limit the API answers 429 with a `Retry-After` header. The
  [deployment guide](deploy.md#request-limits) gives the hosted values and what they rest on.
- `ORIGIN_SECRET` (default empty, no check). When it is set, a request under `/api` must carry
  the same value in an `X-Origin-Secret` header, or the API answers 403. The hosted dashboard's
  proxy sends it ([`frontend/vercel.json`](../frontend/vercel.json)); `/health` and `/ready`
  need no header.

When it starts, the API checks the files it reads from the version directory against the
manifest's hashes: `bundle.joblib`, `metrics.json`, `audit.json` and `feature-schema.json`. It
does not need the version's prediction files; the importer does, and checks every file.
`python -m scripts.export_serving_model --version VERSION --output DIRECTORY` copies those
files and the manifest into a directory the API can serve from.

## Model releases and rollback

Training writes an immutable candidate under `ml/artifacts/VERSION`, with its metrics in
`metrics.json` beside the bundle. The running API loads `current.json` at startup. Record the
current version before switching, and use the same artifact directory and database throughout.

1. Stage a candidate with `python -m scripts.import_data --version "$VERSION"`. The importer
   verifies checksums and that the version was trained on the imported build, then checks
   prediction counts before committing. The API keeps serving its current version.
2. Activate with `python -m scripts.import_data --version "$VERSION" --activate`. This can also
   perform the initial import. A failed import rolls back the transaction. If the import
   commits and the pointer write fails, rerun the same command.
3. Restart the API and check `GET /ready`: it names the active version and its counts. To roll
   back, run the activation command with the previous version, restart, and check again.

With no arguments the importer imports or repairs the active version. Importing a complete
version again writes nothing.

Each import also writes that version's rows in `player_summaries` and
`player_season_summaries`: per-player totals over all maps, and over each season's maps. They
are behind `GET /api/players` and `GET /api/players?season=`. Agent and map filters still
aggregate live. Summaries are kept per version, so activation and rollback need no rebuild.
`/ready` reports 503 until both cover every player record. Migration `f3a9c2d41b77` fills the
per-season table for a database imported before it existed, and rerunning the import rebuilds
either table without reloading predictions. `python -m scripts.explain_players --compare-live`
checks every served row, all time and per season, against a fresh aggregation.

## API latency and footprint

Both scripts read `bench/endpoints.toml`, which names every `/api` endpoint with IDs of the VCT
build and says how each ID was chosen.

```bash
# Start the API, time it to /ready, request every endpoint once and read its memory.
python -m scripts.api_footprint --port 8123 --keep-running

# 20 warmup and 500 measured requests per endpoint, at concurrency 1 and then 8.
python -m scripts.bench_api --base-url http://127.0.0.1:8123 \
  --database "PostgreSQL 17.x (postgres:17 container, same machine)" \
  --server "native uvicorn, 1 worker"

# Memory of the server afterwards; then stop it.
python -m scripts.api_footprint --memory PID
```

`api_footprint` starts uvicorn itself with the environment it was given, so `DATABASE_URL` and
`ARTIFACT_DIR` must be set. It records two memory readings: resident memory, and on macOS the
physical footprint with its peak, which still counts pages the system has compressed. Resident
memory alone falls when the machine is short of memory and must not be used to size a host.

`bench_api` is closed-loop: each connection sends its next request only after the previous
response arrives. Each run prints p50/p95/p99/max latency, throughput and errors, exits
non-zero if a measured request failed, and saves `bench/results/<UTC time>-<git SHA>.json`
with the command, SHA, hardware, model version and row counts. Commit before benchmarking: a
run from a tree with tracked changes gets a `-dirty` suffix. `python -m scripts.bench_compare`
gives the median and range of repeated runs. Label the database and server honestly; record
results that matter in [results.md](results.md).

Keep the machine awake and on the same power source for every run you compare. Each result
records the power source, Low Power Mode and `suspended_seconds`, the wall-clock time the
monotonic clock missed. A run suspended for more than 2 seconds exits with code 3 and must be
discarded.

`make bench`, `make bench-up` and `make explain-players` run the same scripts against the Docker
Compose `db` and `api` services. They need that database to hold the VCT import and
`ml/artifacts/current.json` to name the model version imported into it, which has not been done
(see the note at the top). The comment at the top of the `Makefile` gives the commands, and
`bench-up` prints what is missing when the `api` service does not become ready.

## Verification

Checks that work on a clean checkout, without the dataset or trained models:

```bash
ruff check backend ml scripts conftest.py
ruff format --check backend ml scripts conftest.py
pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py
pytest -q scripts/tests/test_model_release.py
```

These use a small artificial dataset, written by `ml/tests/vct_dataset.py` in the layout of the
real one. The suite builds it, trains a model version on it once per session, imports that
version with the real importer and serves every endpoint from it. Artificial data never reaches
the dashboard or a reported metric. GitHub Actions runs the four commands on SQLite and on an
isolated PostgreSQL database, plus the frontend checks and the container builds. To run the
PostgreSQL path locally, create an **empty database named `impactai_test`** and set
`TEST_DATABASE_URL` to its URL; the tests refuse any other database name.

Tests marked `dataset` need the real build in `data/normalized/` and a model version trained
on it (steps 1 and 4 above). They need no database: the API tests copy one tournament of the
build, with the version's predictions for it, into a temporary SQLite file. They find the
version by the build's revision, not by `current.json`. Without the prerequisites they are
skipped; `--require-dataset` fails instead, so a full run cannot silently leave them out.

```bash
python -I -m pytest -q -m dataset --require-dataset
```

## Frontend

The frontend's own checks run against a fixture API under `frontend/tests`, which follows the
response shapes in `backend/app/schemas`, and do not use this backend:

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm run build
npx playwright install chromium
npm run test:e2e   # or: PLAYWRIGHT_CHANNEL=chrome npm run test:e2e
```

The test runner starts the fixture API on port 18001 and Next.js on port 3100. Artificial
fixtures are confined to `frontend/tests`. `npm run dev` serves the app on port 3000 and proxies
`/api/*` to `BACKEND_URL` (default `http://127.0.0.1:8000`). Set `BACKEND_URL` in the frontend
process environment **before building**; the repository-root `.env` is read by Python and
Compose, not by Next.js. `npm run start` serves the standalone production build on
`127.0.0.1:3000`. A build on Vercel, where `VERCEL` is set, does not make the standalone
output.

A request to the API may take up to 90 seconds before the page gives up. After four seconds
without an answer the page frame shows one line saying the API may be starting, which is what
a visitor of a hosted copy sees while a sleeping API wakes.

Each route under `frontend/app` is two files. `page.tsx` runs on the server and holds the
page's title, description and canonical address, which Next.js accepts only from a server
file. `view.tsx` is the page itself and runs in the browser. A new route needs both, and its
own call to `pageMetadata` in [`frontend/lib/site.ts`](../frontend/lib/site.ts); a route that
is in the navigation is also added to `SECTION_PATHS` there, which is what the sitemap lists.
Entries in the results log and the data audit from before 2026-12-11 name a route's
`page.tsx` for code that is now in the `view.tsx` beside it.

A file in `frontend/public` is served as it is at the top of the site; the one there now is
the file that proves the hosted copy's ownership to Google. The standalone server serves the
folder only from beside itself, so `npm run start` and the container image copy it there.

The addresses in those tags, in `robots.txt` and in the sitemap start with `SITE_URL`, which
defaults to the hosted copy's address. A copy served anywhere else should set `SITE_URL` in
the frontend process environment before building, or its pages will name the hosted copy as
the original. The [deployment guide](deploy.md#search-engines) describes what a search engine
is given.

## Deployment notes

The [deployment guide](deploy.md) puts the database on Neon, the API on Render and the
dashboard on Vercel. A copy has run that way since 2026-12-09 at
<https://impactai-hazel.vercel.app>, with request limits and a secret between the dashboard's
host and the API. The guide lists what is still not done, such as authentication, backups and
alerts for the hosts' limits.

The API is a single FastAPI service; no queue or other service is needed. Default credentials
in `.env.example` and the Compose file are for development only.

## Source-data notes

The dataset is the Kaggle collection "Valorant Champion Tour 2021-2026 Data", read from files
on disk. The application does not scrape third-party sites and does not connect to a live Riot
account.
[data-audit-vct.md](data-audit-vct.md) describes what the files contain and the rules the build
applies.
