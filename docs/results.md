# Results log

[Back to the project](../README.md) · [Development guide](development.md)

Each entry comes from a script committed to this repo. It records the exact command, the git SHA,
the date, the hardware, and the database. PostgreSQL is the source of truth for performance
numbers; any SQLite number is labeled as SQLite.

---

## M1: API latency baseline on PostgreSQL (2026-12-07)

### Setup

| | |
|---|---|
| Command | `make bench` (starts Compose `db` + `api`, waits for `/ready`, runs `python -m scripts.bench_api`) |
| Raw result | [`bench/results/2026-12-07T223044Z-97b5347c67e4.json`](../bench/results/2026-12-07T223044Z-97b5347c67e4.json) |
| Git SHA | `97b5347c67e4592cb657912fd7bea3deea93067d`, no uncommitted changes to tracked files |
| Date | 2026-12-07, 22:30:44 to 22:34:05 UTC |
| Hardware | Apple M2, 8 cores, 8 GiB RAM, macOS 27.0 (arm64) |
| Docker | Docker Desktop 4.91.0, Engine 29.8.0; Linux VM with 8 CPUs and 3.82 GiB memory (4,106,604,544 bytes) |
| Database | **PostgreSQL 17.11** (Debian 17.11-1.pgdg13+2), Compose `db` service, default settings: `shared_buffers` 128MB, `work_mem` 4MB, `max_parallel_workers_per_gather` 2, `/dev/shm` 64 MB |
| API | Compose `api` service: uvicorn, 1 worker; sync handlers in FastAPI's thread pool; SQLAlchemy default pool (5 + 10 overflow) |
| Client | Python 3.12.11, httpx 0.28.1, on the macOS host; requests go through Docker Desktop's port forward to `127.0.0.1:8000` |
| Data | Model `v1-1c8c8207cf73`; 13,228 games; 132,280 player records; 273,163 rounds; 132,280 impact predictions; 273,163 round predictions |
| Load | Per endpoint and concurrency level: 20 warmup requests (not timed), then 500 timed requests. Concurrency 1, then 8. Closed loop with keep-alive connections. Percentiles are nearest-rank (each is an observed request) |

### Baseline

| Endpoint | Concurrency | p50 ms | p95 ms | p99 ms | max ms | req/s | errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| GET /api/overview (cached) | 1 | 1.8 | 4.2 | 10.0 | 50.7 | 423.7 | 0 |
| GET /api/overview (cached) | 8 | 11.9 | 22.3 | 35.5 | 43.5 | 604.9 | 0 |
| GET /api/matches | 1 | 5.0 | 7.8 | 12.3 | 29.9 | 182.3 | 0 |
| GET /api/matches | 8 | 18.9 | 33.1 | 50.1 | 69.0 | 384.8 | 0 |
| GET /api/matches/60670 | 1 | 2.3 | 4.7 | 11.7 | 22.8 | 364.1 | 0 |
| GET /api/matches/60670 | 8 | 13.8 | 33.0 | 198.1 | 236.6 | 421.5 | 0 |
| GET /api/matches/60670/players | 1 | 5.1 | 11.2 | 19.0 | 96.8 | 162.7 | 0 |
| GET /api/matches/60670/players | 8 | 28.1 | 69.0 | 174.3 | 184.9 | 233.5 | 0 |
| GET /api/matches/60670/rounds | 1 | 4.3 | 11.5 | 23.1 | 43.6 | 178.3 | 0 |
| GET /api/matches/60670/rounds | 8 | 22.5 | 38.3 | 168.5 | 188.4 | 307.3 | 0 |
| **GET /api/players** | 1 | **118.2** | 239.6 | **426.7** | 653.3 | 7.1 | 0 |
| **GET /api/players** | 8 | **669.6** | 1362.0 | **1913.6** | 2081.0 | 10.2 | **2 (503: 2)** |
| GET /api/players/893 | 1 | 3.9 | 6.2 | 12.6 | 70.6 | 224.8 | 0 |
| GET /api/players/893 | 8 | 23.5 | 31.7 | 40.8 | 52.5 | 331.5 | 0 |
| GET /api/players/893/matches | 1 | 12.9 | 15.2 | 18.1 | 236.6 | 73.2 | 0 |
| GET /api/players/893/matches | 8 | 51.6 | 108.5 | 124.3 | 134.4 | 141.5 | 0 |
| GET /api/players/893/trends | 1 | 17.9 | 33.7 | 71.8 | 93.2 | 48.2 | 0 |
| GET /api/players/893/trends | 8 | 135.1 | 219.5 | 429.6 | 516.2 | 54.5 | 0 |
| GET /api/players/12117 | 1 | 3.2 | 4.4 | 5.1 | 9.4 | 295.8 | 0 |
| GET /api/players/12117 | 8 | 21.5 | 30.3 | 36.6 | 43.0 | 360.4 | 0 |
| GET /api/models/metrics | 1 | 2.9 | 7.3 | 10.6 | 13.6 | 277.1 | 0 |
| GET /api/models/metrics | 8 | 18.0 | 39.0 | 46.6 | 56.4 | 389.6 | 0 |
| POST /api/analysis/round | 1 | 7.0 | 10.7 | 17.5 | 44.4 | 133.0 | 0 |
| POST /api/analysis/round | 8 | 48.3 | 80.8 | 269.5 | 351.8 | 143.5 | 0 |
| POST /api/analysis/coach | 1 | 5.9 | 8.0 | 10.6 | 11.8 | 160.7 | 0 |
| POST /api/analysis/coach | 8 | 33.5 | 53.6 | 92.9 | 101.3 | 222.8 | 0 |

The endpoint IDs are explained at the top of [`bench/endpoints.toml`](../bench/endpoints.toml).
Player 893 has the longest history (278 games); player 12117 has the median history (5 games).

### Findings

1. **`GET /api/players` is the one slow endpoint.** Its p50 is 118.2 ms at concurrency 1 and
   669.6 ms at concurrency 8, with p99 at 1,913.6 ms. Every other endpoint has p50 at or below
   17.9 ms at concurrency 1. The M2 target is p99 under 50 ms at concurrency 8.
2. **`GET /api/players` fails under concurrency on this setup.** At concurrency 8, 2 of 500 timed
   requests returned HTTP 503, and one warmup request did too (API access log: 3 × 503 during the
   run). An earlier run on the same data had 3 of 500 timed failures. The PostgreSQL log shows why:
   `ERROR: could not resize shared memory segment "/PostgreSQL.…" to 4194304 bytes: No space left
   on device`.
   - The count query behind `/api/players` runs as a parallel plan (2 workers). It builds a
     *Parallel Hash* that `EXPLAIN ANALYZE` measures at 7,264 kB. PostgreSQL keeps those hash
     tables in dynamic shared memory (`dynamic_shared_memory_type = posix`, which means
     `/dev/shm`).
   - Docker gives the container a 64 MB `/dev/shm` by default. With eight requests in flight,
     each running a parallel count and then a parallel page query, the segments do not fit.
   - The API maps every `SQLAlchemyError` to 503 "Database unavailable; run migrations and import."
     That message is wrong for this error, and the exception is not logged, so the cause was only
     visible in the PostgreSQL log.
   - This is not fixed in M1, which only measures. Fixes belong in M2: raise `shm_size` on the
     `db` service (configuration only), and/or remove the per-request aggregation, which removes
     the Parallel Hash.
3. **Concurrency 8 mostly queues.** Going from concurrency 1 to 8 raises throughput by only
   1.08–2.11× across endpoints (for example, `/api/matches/60670`: 364.1 to 421.5 req/s), while
   p50 rises 3.8–7.6×. This fits a
   single uvicorn worker that spends most request time in Python. That is an inference, not a
   measurement; profiling, or a run with more workers, would confirm it.
4. **p99 is noisy run to run; p50 and p95 are stable.** With 500 samples, p99 is the 5th-slowest
   request. Two runs 5 minutes apart, on the same data and server, gave these p99 values:

   | Endpoint (concurrency 8) | p99, first run | p99, baseline run |
   |---|---:|---:|
   | `/api/matches/60670` | 31.1 ms | 198.1 ms |
   | `/api/matches` | 187.2 ms | 50.1 ms |

   For before/after claims, repeat runs and report the spread, especially for p99.

The first run's raw result is
[`bench/results/2026-12-07T222544Z-e5ff635006f1.json`](../bench/results/2026-12-07T222544Z-e5ff635006f1.json)
(SHA `e5ff635`). For `/api/players` it measured:
- Concurrency 1: p50 105.3 ms, p99 292.8 ms.
- Concurrency 8: p50 598.0 ms, p99 1,672.7 ms, 3 errors.

That harness version did not yet record status codes; `97b5347` added them. Its database label has
its spaces stripped by a Makefile bug, also fixed in `97b5347`; the server was the same.

**Not comparable:** earlier figures for `/api/players` (p50 ≈ 522 ms, p99 ≈ 1.3 s) came from a
one-off, uncommitted measurement. That measurement used **SQLite** with native uvicorn and a
different client. This harness has not been run against SQLite.

### Reproduce

```bash
git checkout 97b5347c67e4592cb657912fd7bea3deea93067d
# Requires the Compose quick start in docs/development.md (imported data, active model).
make bench
```

`make bench` exits non-zero when any timed request fails, which it does today because of
finding 2.

### What changed and why

**Problem.** Earlier latency numbers were one-off runs against SQLite with no committed script,
SHA, or environment record. They could not be repeated, and a later fix could not be compared
against them on equal terms. M2 needs a "before" number on PostgreSQL, the database the Compose
deployment uses.

**What was added.**
- [`scripts/bench_api.py`](../scripts/bench_api.py), with tests in
  [`scripts/tests/test_bench_api.py`](../scripts/tests/test_bench_api.py).
- The endpoint list, [`bench/endpoints.toml`](../bench/endpoints.toml).
- The `make bench` / `bench-up` / `bench-down` targets in the [`Makefile`](../Makefile).
- A usage section in [`development.md`](development.md#api-latency-benchmark).
- The two raw results under `bench/results/`.

No application code changed.

**Decisions and alternatives.**
- **Load generator: Python + httpx, not k6, wrk, ab or Locust.** httpx is already in
  `requirements.lock`, so there is no new dependency or binary. The harness is tested in the
  normal pytest run. It writes the environment metadata into the same JSON as the numbers, and it
  records every failure by status code, which is how finding 2 was traced.
  - k6 is the better tool for high load and fixed arrival rates, but it adds a binary and a
    JavaScript script.
  - wrk is faster, but its error reporting and metadata need Lua scripting.
  - ab sends HTTP/1.0 to one URL at a time; it is what produced the one-off numbers.
  - Locust reports approximate (bucketed) percentiles.
- **Closed loop, not open loop.** Each client sends its next request only after the previous
  response. This is simple, and it is fair for before/after comparisons at a fixed concurrency.
  It understates tail latency at a given arrival rate (coordinated omission): when the server
  slows down, the client also sends less. Capacity testing would need an open-loop tool such as
  k6's `constant-arrival-rate`.
- **Warmup of at least one request per connection.** Timed requests reuse open keep-alive
  connections, so TCP setup and first-request caches are excluded. `/api/overview` is cached in
  the process for 120 seconds, so its row measures cache hits, and the endpoint name says so.
- **Nearest-rank percentiles.** Every reported value is a real request latency, not an
  interpolation between two requests.
- **Failures count and still contribute latency.** A fast 503 can otherwise make an endpoint look
  quicker. The script exits non-zero on any failure, so a broken run cannot pass silently.
- **TOML, not YAML.** Python's built-in `tomllib` reads it, so PyYAML is not needed.
- **PostgreSQL in Docker Compose on the same laptop.** This matches the project's deployment
  path. On macOS, Docker Desktop adds a Linux VM and a port-forward hop, so absolute numbers are
  higher than on a Linux host. Compare numbers only within the same setup.

**Interview questions you should be able to answer**

1. *Your p99 for one endpoint went from 31 ms to 198 ms between two identical runs. What does that
   tell you, and how would you show that an M2 fix is a real improvement?*
   - With 500 samples, p99 is the 5th-slowest request, so a few scheduler or VM hiccups move it.
   - Repeat the before and after runs several times and compare p50 and p95 as well as p99.
   - Claim only improvements much larger than the run-to-run spread, measured on the same machine
     and data.
2. *What is coordinated omission, and does this benchmark have it?*
   - A closed-loop client waits for each response, so when the server stalls it stops sending.
     The requests that would have queued during the stall are never measured.
   - So yes, this benchmark has it; tail latency here is a lower bound for a real arrival rate.
   - That is acceptable for comparing two versions at fixed concurrency. For capacity claims, use
     an open-loop generator.
3. *Why did `/api/players` return 503 at concurrency 8 but never at concurrency 1, and why was it
   hard to see?*
   - PostgreSQL parallel hash joins keep their hash tables in POSIX shared memory (`/dev/shm`),
     which Docker limits to 64 MB by default.
   - Eight concurrent parallel aggregations ran out of space, and PostgreSQL raised an error.
   - The API turned every database error into a generic 503 without logging it. The cause showed
     up only in the PostgreSQL log, once the benchmark recorded status codes.
   - Fix it with `shm_size`, or by not aggregating 132,280 rows per request. Log unexpected
     database errors.

---

## M2: Fix the slow `GET /api/players` (2026-12-08)

### Result

`GET /api/players` (default page: 20 players, no filters), PostgreSQL 17.11. Each stage was
measured in 3 runs, interleaved with the other stages. Values are the median of the 3 runs, with
the fastest and slowest run in parentheses.

| Concurrency | Stage | p50 ms | p95 ms | p99 ms | req/s | errors |
|---:|---|---:|---:|---:|---:|---:|
| 1 | before | 90.2 (86.4–118.6) | 106.5 (94.7–197.9) | 117.6 (105.6–310.7) | 10.8 (7.4–11.3) | 0 / 1500 |
| 1 | shm fix | 87.9 (86.7–96.2) | 102.4 (96.6–233.4) | 141.4 (112.5–367.8) | 11.0 (8.8–11.3) | 0 / 1500 |
| 1 | **summaries** | **3.1** (2.9–3.1) | 4.4 (3.7–5.4) | **7.8** (4.6–14.7) | **303.1** (284.9–321.4) | 0 / 1500 |
| 8 | before | 419.3 (409.9–585.1) | 822.3 (775.5–1327.6) | 965.6 (880.0–1686.2) | 16.9 (11.6–17.4) | **11 / 1500** |
| 8 | shm fix | 459.8 (418.9–703.1) | 937.9 (781.2–1671.7) | 1094.8 (866.3–2115.9) | 15.1 (9.7–17.0) | **0 / 1500** |
| 8 | **summaries** | **15.5** (15.0–15.9) | 24.0 (22.8–24.7) | **33.7** (29.6–33.7) | **486.4** (477.2–500.3) | 0 / 1500 |

- **Target met:** p99 under 50 ms at concurrency 8. The slowest of the three runs had p99 33.7 ms.
- **Concurrency 8:** p99 fell from 965.6 to 33.7 ms (29× lower), p50 from 419.3 to 15.5 ms, and
  throughput rose from 16.9 to 486.4 requests per second.
- **Concurrency 1:** p50 fell from 90.2 to 3.1 ms.
- **Errors:** before the fix, every run had HTTP 503s at concurrency 8 (4, 4 and 3 of 500). With
  the shared-memory fix, none did. That fix alone did not change latency, as expected.
- **No regressions:** at concurrency 8, every other endpoint's p50 stayed within 2.1 ms across
  the three stages. The exception is `/api/players/893/trends` (107.8, 116.3, 116.5 ms), whose run
  ranges overlap. Their p99 values vary about as much as repeated runs of one stage do.
  The full table is in [perf/players_benchmark.md](perf/players_benchmark.md).

### Setup

| | |
|---|---|
| Session | 2026-12-08, 01:51:02 to 02:13:57 UTC. Three rounds; each round ran `make bench` at the before, shm-fix and summaries commits in turn |
| Commits | before `c70e69b`; shm fix `997a644` (PostgreSQL `shm_size: 256mb` and error logging; same server code as `16dccb1`); summaries `f1861ed` |
| Raw results | 9 files in [`bench/results/`](../bench/results/) dated `2026-12-08T01*` and `2026-12-08T02*` |
| Plans | [`perf/players_before.txt`](perf/players_before.txt) (at `c70e69b`), [`perf/players_after.txt`](perf/players_after.txt) (at `f1861ed`), both from `make explain-players` |
| Hardware and stack | As in M1: Apple M2, 8 GiB; Docker VM with 8 CPUs and 3.82 GiB; PostgreSQL 17.11 in Compose; one uvicorn worker; same data and model `v1-1c8c8207cf73` |
| Power | Battery until 01:57:14, AC power until 02:09:09, then battery; Low Power Mode off. Interleaving gave every stage runs on both. Round 2 ran entirely on AC power and shows the same result on its own: p99 at concurrency 8 went from 965.6 to 33.7 ms |
| Sleep checks | A sentinel sampled wall-clock against monotonic time every 5 seconds: 273 samples, maximum drift 0.0 s. Every run with the new harness recorded `suspended_seconds` 0.0 |

**Discarded runs.** An earlier attempt is not used. The Mac went into clamshell sleep at
22:46:54 UTC, and five runs continued during brief maintenance wake-ups.
[`bench/results/excluded/`](../bench/results/excluded/) keeps them, with the reason. After that
the harness gained sleep detection: it records `suspended_seconds` and exits with code 3 when the
machine slept. It also records the power source.

### Cause

From [`perf/players_before.txt`](perf/players_before.txt):
- Every request ran two statements over all 132,280 player records for the active model, only to
  return 20 rows.
- The **count** query took 44.0 ms. It built a 7,264 kB parallel hash, held in shared memory.
- The **page** query took 84.7 ms and touched 398,477 buffers. It looked up `game_players` 132,280
  times through a cache (Memoize) that never got a hit ("Hits: 0").
- Both statements already used **index-only scans**, thanks to the covering indexes from migration
  `b91537ac901e`. So the cost was the aggregation itself, not a missing index.
- At concurrency 8, eight requests did this work at once. They queued for the CPU and filled
  Docker's 64 MB `/dev/shm`, which caused the 503s described in M1.

`EXPLAIN ANALYZE` adds timing overhead, which is why 44.0 + 84.7 ms exceeds the 90.2 ms p50
measured end to end. Use the plans for their shape, and the benchmark for latency.

### Fix

1. **Shared memory (`997a644`).** The Compose `db` service gets `shm_size: 256mb`, and the API logs
   database errors with their cause. Errors went from 11 per 1,500 requests to 0; latency did not
   change.
2. **Precomputed totals (`f1861ed`).** A new `player_summaries` table holds one row per model
   version and player: games, the averages and sums the list shows, and a precomputed `rank`
   (most games first, then player id).
   - The import builds it inside its transaction, using the same query as the live listing.
   - Migration `c4e2a9d7f1b3` backfills databases imported before the table existed.
   - The unfiltered listing, with or without a name search, reads it in `rank` order through
     `ix_player_summaries_rank`.
   - Agent and map filters change the totals themselves (only that agent's or map's games), so
     they keep the live aggregation.
   - `/ready` fails unless the summaries' game counts add up to every player record.

After the fix ([`perf/players_after.txt`](perf/players_after.txt)):
- The count reads the 7,211 summary rows in 0.691 ms.
- The page query reads 20 rows by index in 0.034 ms, touching 63 buffers instead of 398,477.

**Correctness.** `make explain-players EXPLAIN_ARGS=--compare-live` checked every served row
against a fresh aggregation:
- All 7,211 players match, in the same order.
- `games`, `acs`, `adr`, `kills` and `deaths` are identical. `score` differs by at most 4.97e-14,
  which is floating-point summation order.

Tests check on both SQLite and PostgreSQL that:
- The served rows equal the live aggregation, and `page_size` bounds the rows returned.
- Missing summaries fail readiness.
- The default page reads the rank index and never touches `game_players`.
- A re-import repairs missing summaries without reloading records.

### Limits

- Agent- and map-filtered listings still aggregate live and were not benchmarked. Name searches
  use the summaries but were not benchmarked either.
- At concurrency 8 the endpoint now behaves like the other light endpoints (p50 15.5 ms;
  `/api/matches/60670` is 12.1 ms). The remaining queueing is the single uvicorn worker, not this
  query.
- The summaries cannot drift from the records as long as data changes only through the import:
  - Observations are immutable per source revision; the importer refuses a different revision.
  - Predictions are immutable per model version.
  - A manual SQL edit would bypass this. Readiness only checks the game totals.
- Every number here was measured on one laptop with Docker Desktop. Compare against other numbers
  only on the same setup.

### Reproduce

```bash
# Each stage: check out the commit, then run 3 times (interleave stages if you can).
git checkout c70e69b && make bench                  # before (64 MB /dev/shm, live aggregation)
git checkout 997a644 && make bench                  # shm fix
git checkout f1861ed && docker compose run --rm api alembic upgrade head && make bench
make explain-players OUT=docs/perf/players_after.txt EXPLAIN_ARGS=--compare-live
python -m scripts.bench_compare "before=..." "shm fix=..." "summaries=..."  # see perf/players_benchmark.md
```

### What changed and why

**Problem.** The players list was the only slow endpoint: p99 about 1 s at 8 concurrent clients.
It also failed under load, because each request recomputed totals over every player record to
show 20 rows.

**Alternatives considered.**
- **Keyset pagination** (the spec's first suggestion). It replaces `OFFSET` with "rows after the
  last one seen". The plans show `OFFSET` was never the cost: page 1 has no offset and still read
  all 132,280 records. The listing also sorts by an aggregate (games played), so a keyset cursor
  would still need every total computed first.
- **A covering index.** It already existed, and both plans use index-only scans. An index can make
  reading the records cheaper, but the aggregation still has to read all of them.
- **A PostgreSQL materialized view.** It would work on PostgreSQL, but CI also runs on SQLite,
  which has no materialized views. Refreshing it would also need its own coordination with model
  activation. A plain table, rebuilt in the import transaction and keyed by model version, works
  on both databases. Activation and rollback then need no rebuild.
- **An in-process cache** like `/api/overview`'s 120-second cache. The first request for each search
  and page would still be slow, each worker would hold its own copy, and the benchmark's warmup
  would hide the slow requests. The result would look fast without being fast.
- **Turning off parallel queries** to stop the 503s. That would make every large query slower.
  Raising `shm_size` is the standard fix for PostgreSQL in Docker. Both were later made unnecessary
  for this endpoint by not running the big query at all; the larger `/dev/shm` still protects
  filtered listings and other queries.

**Why this approach.** The data only changes when an import runs, so the work can happen once
there, not on every request. The fix keeps the response shape, so the frontend needed no change.
The live query remains, used for filters and as the reference that the precomputed rows are
tested against.

**Interview questions you should be able to answer**

1. *The spec suggested keyset pagination first. Why wouldn't it have helped, and how did you know
   before writing any code?*
   - The `EXPLAIN ANALYZE` plans showed page 1, which has no offset, already reading all 132,280
     records twice.
   - The cost was aggregating to sort by games played, and both scans were already index-only.
   - Pagination changes which rows are returned, not how many records must be aggregated to
     rank them.
2. *You now serve precomputed data. How do you know it is correct, and how could it go stale?*
   - It is built from the same query as the live path, in the import transaction, keyed by model
     version.
   - Records are immutable per source revision and model version, so only an import can change
     the inputs, and the import rebuilds the summaries.
   - `/ready` fails unless the totals cover every record.
   - Tests compare the two paths on SQLite and PostgreSQL, and a full-data check matched all
     7,211 players.
   - It could go stale through a manual database edit. Say so rather than claiming it can't.
3. *How do you know the 29× improvement is real and not noise from your laptop?*
   - Three runs per stage, interleaved, in one session, reporting the median and the range.
   - The ranges don't overlap: the before stage's fastest run had p99 880 ms; the slowest
     summaries run had 33.7 ms.
   - Every run passed the sleep checks. An earlier session that ran during sleep was thrown out.
   - The power source changed mid-session, but the AC-only round shows the same result.
   - Other endpoints did not change, so the gain is specific to this query, not the machine.

---

## M3: Honest model evaluation with real baselines (2026-12-08)

### Result

The active round model (`v1-1c8c8207cf73`, XGBoost depth 5 with temperature calibration) was
compared with three baselines on the unchanged test period. That period has 39,585 rounds in 961
series, from 2021-10-13 to 2022-01-08. Brackets are 95% intervals from 1,000 paired series-bootstrap
resamples. Lower log loss, Brier score and ECE are better; higher ROC-AUC and accuracy are better.

| Model | Log loss | Brier | ROC-AUC | Accuracy | ECE (10 bins) |
|---|---:|---:|---:|---:|---:|
| B0: constant 0.5 | 0.6931 | 0.2500 | 0.5000 | 58.52% [57.86, 59.16] | 0.0852 [0.0786, 0.0916] |
| B1: buy-type difference (one feature) | 0.6144 [0.6107, 0.6176] | 0.2141 [0.2126, 0.2155] | 0.6938 [0.6896, 0.6985] | 66.13% [65.64, 66.64] | 0.0624 [0.0578, 0.0673] |
| B2: logistic regression, same features as M | 0.6637 [0.6613, 0.6661] | 0.2354 [0.2343, 0.2366] | 0.6144 [0.6084, 0.6203] | 61.44% [60.99, 61.94] | 0.0587 [0.0543, 0.0630] |
| M: active XGBoost + temperature | 0.6356 [0.6325, 0.6387] | 0.2235 [0.2222, 0.2249] | 0.6650 [0.6596, 0.6705] | 62.17% [61.66, 62.68] | 0.0542 [0.0501, 0.0585] |

Paired differences, M minus baseline. Each difference is computed on the same resampled series:

| Difference | Log loss | Brier | ROC-AUC | Accuracy (points) | ECE |
|---|---:|---:|---:|---:|---:|
| M − B0 | −0.0575 [−0.0606, −0.0544] | −0.0265 [−0.0278, −0.0251] | +0.1650 [+0.1596, +0.1705] | +3.65 [+2.96, +4.38] | −0.0310 [−0.0341, −0.0276] |
| M − B1 | **+0.0212 [+0.0183, +0.0245]** | +0.0094 [+0.0081, +0.0109] | −0.0289 [−0.0341, −0.0242] | −3.96 [−4.50, −3.46] | −0.0082 [−0.0100, −0.0063] |
| M − B2 | **−0.0281 [−0.0299, −0.0261]** | −0.0119 [−0.0126, −0.0111] | +0.0506 [+0.0477, +0.0535] | +0.73 [+0.38, +1.03] | −0.0044 [−0.0055, −0.0031] |

- **M beats B2 on every metric.** It uses the same inputs as the logistic regression, and its log
  loss is 0.0281 lower (95% CI 0.0261 to 0.0299). The trees find structure the linear model misses.
- **M loses to B1, a one-feature economy baseline.** It loses on log loss, Brier score, ROC-AUC
  and accuracy. B1's log loss is 0.0212 lower (95% CI 0.0183 to 0.0245), and its accuracy is 3.96
  points higher. M is better only on calibration error (ECE).
  - The two have different information. B1 knows each team's buy for the round, which exists only
    after the buy phase. M predicts before the buy phase, from score and round history only.
  - So the honest reading is "economy is the largest signal the model is missing", not "the
    model is good".
- **The old README claim was weak, as the spec warned.** It said the model reduced log loss by 8.3%
  relative to a constant prior. B0 is a coin flip, and any informative model beats it.

What this supports on a resume: "On 39,585 chronologically held-out rounds, a paired series
bootstrap showed the XGBoost model beats a same-feature logistic baseline by 0.028 log loss (95% CI
0.026–0.030). A one-feature buy-type baseline beats it by 0.021 (0.018–0.025), which identified
economy as the largest missing signal." It does not support "beat an economy baseline".

### Setup

| Item | Value |
|---|---|
| Command | `python -m ml.evaluate` (wall time 67 s) |
| Code | `0065d93`, clean tree (recorded by the script) |
| Run | 2026-12-08 04:25:07 UTC |
| Machine | Apple M2, 8 GB RAM, macOS 27.0, Python 3.12.11 |
| Packages | numpy 2.2.6, pandas 2.3.3, scikit-learn 1.7.2, xgboost 3.0.5, shap 0.49.1, scipy 1.18.1 |
| Data | `data/source/*.csv` from the supplied archive. SHA-256 for every file is in the output; `rounds_normalized.csv` begins `5653d2d0fe79`. |
| Database | None. The script reads the CSVs and the checksummed model bundle directly. |
| Outputs | [`baseline-evaluation.json`](baseline-evaluation.json), [`figures/calibration.png`](figures/calibration.png) |

The splits are the supplied chronological, series-grouped splits, unchanged:

| Split | First match | Last match | Series | Games | Rounds | Team1 win rate |
|---|---|---|---:|---:|---:|---:|
| Train | 2020-07-31 | 2021-07-20 | 4,482 | 9,118 | 188,453 | 58.19% |
| Validation | 2021-07-20 | 2021-10-12 | 961 | 2,191 | 45,125 | 57.52% |
| Test | 2021-10-13 | 2022-01-08 | 961 | 1,919 | 39,585 | 58.52% |

### Method

- **B0** predicts 0.5 for every round. Training shows every round from both teams' perspectives,
  so the training prior is exactly 0.5. The unbalanced Team1 training rate (0.5819) is reported
  separately as an asymmetric reference: its test log loss is 0.6786 and its ECE is 0.0033. It is
  not B0, because no symmetric model can use team order.
- **B1** is a logistic regression on one feature: Team1's buy level minus Team2's, with eco=0,
  semi-eco=1, semi-buy=2, full-buy=3. Its fitted coefficient is 0.7729 log-odds per level.
- **B2** is the logistic regression `ml/train.py` already compares, on the same standardized
  round features as M. Uncalibrated, it reproduces the recorded test log loss, 0.6636653524.
- **Calibration.** B1 and B2 get M's recipe: trained on both perspectives, with one temperature fitted
  on the second half of validation series. The temperatures are 0.9506 (B1), 0.9741 (B2) and 0.8741
  (M, frozen).
- **M** is loaded from its checksummed bundle. Its recomputed test log loss matches the frozen
  artifact to within 1e-9, and the script fails if it does not.
- **Metrics.**
  - Log loss, Brier score, ROC-AUC, accuracy, and ECE over 10 equal-width bins.
  - Accuracy predicts Team1 when p ≥ 0.5, so B0 always predicts Team1. That is why its accuracy
    equals the test Team1 rate.
- **Intervals.** Each of the 1,000 resamples draws 961 test series with replacement. Every model is
  scored on the same draw, and the difference is taken within that draw. Percentile intervals.
- **Is buy type pre-round?** This was checked on 188,453 training rows only.
  - Both teams are `eco` in 100% of 18,235 pistol rounds (rounds 1 and 13), when every team starts
    with the same credits. So a row's buy type is that round's own buy.
  - The buy-type difference predicts the previous round's winner with AUC 0.7741 and the current
    round's with 0.6811. It barely predicts the next round's winner (0.4904).
  - Had the field been recorded after the round, it would include the money the round's winner
    had just earned, so it would track the current round's winner most closely. It tracks the
    previous round's winner most closely instead.
  - "Pre-round" for B1 therefore means after the buy phase and before the round is played.
- **Why not bank.** The bank difference predicts the current round with training AUC 0.5209. It
  has 2 values above the 45,000-credit team maximum, the largest being 500,000.

**Ablations** retrain M's configuration without one feature group and score uncalibrated
predictions on all 45,125 validation rounds. The test period is not used.

| Removed group | Validation log loss | Δ log loss | Validation ROC-AUC | Δ ROC-AUC |
|---|---:|---:|---:|---:|
| none (full model) | 0.6355 | — | 0.6699 | — |
| previous-round winner | 0.6600 | +0.0245 | 0.6082 | −0.0617 |
| score state | 0.6422 | +0.0067 | 0.6592 | −0.0107 |
| round number / phase | 0.6414 | +0.0059 | 0.6644 | −0.0054 |
| side | 0.6359 | +0.0003 | 0.6694 | −0.0005 |
| map | 0.6357 | +0.0002 | 0.6693 | −0.0006 |
| patch | 0.6354 | −0.0001 | 0.6703 | +0.0004 |

The retrained full model matches the frozen bundle's validation predictions exactly (maximum
difference 0.0), so each Δ isolates the removed group. The round model has no economy or
player-form features, so the spec's "economy" and "player form" groups do not exist.

**Top-5 mean |SHAP|.** These are TreeSHAP log-odds contributions on all 39,585 test rounds, with
one-hot columns summed per input feature:

| Feature | Mean \|SHAP\| |
|---|---:|
| PreviousWin | 0.4228 |
| ScoreDiff | 0.1258 |
| RoundNumber | 0.1154 |
| Team1_PreScore | 0.0550 |
| Team2_PreScore | 0.0490 |

Side (0.0370), map (0.0204), phase (0.0068) and patch (0.0030) follow. The ablations agree: the
previous round's winner carries most of the signal. That is the same momentum the buy type
reflects, which helps explain why B1 does well.

### Limits

- **B1 and M differ in information, not just in method.** B1 is a ceiling on what the current
  features miss, not a like-for-like model comparison. B2 is the like-for-like comparison.
- **The buy-type timing evidence is strong but indirect.** The source never documents when the
  field is recorded, and its columns keep the `ObservedTimingUnknown` label. The active model
  still does not use it.
- **Every symmetric model under-predicts Team1.** Team1 wins 58.5% of test rounds, and the
  reliability diagram sits above the diagonal for B0, B1, B2 and M. A constant 0.5819 has ECE
  0.0033 but worse log loss (0.6786) than M. The data does not say why the listed-first team wins
  more often.
- **Ablations are one uncalibrated validation run each, without intervals.** The side, map and
  patch effects (under 0.0004) are too small to call.
- **SHAP describes the underlying model from Team1's side,** before symmetric averaging and the
  temperature. It explains model behavior, not causes.
- **This test period has now been inspected several times.** Adding buy type to M and judging it
  here would be tuning on test (forbidden by [verification.md](verification.md)). A model that
  uses economy needs validation-only development and a fresh holdout.
- **The bootstrap does not cover drift beyond January 2022,** or ranked play.
- **Adding `ml/evaluate.py` changes the code fingerprint that `python -m ml.train` hashes into
  version IDs.** Retraining at this SHA gives a new ID with the same recipe, as verification.md
  already notes.
- **Departures from the spec.**
  - The bootstrap resamples series, not map-games, per the verified correction.
  - B1 uses buy type, not bank.
  - The calibration figure is generated by the script, not hand-made.

### Reproduce

```bash
git checkout 0065d93
python -m ml.evaluate          # needs data/source/*.csv and ml/artifacts/v1-1c8c8207cf73
pytest -q ml/tests/test_evaluate.py
```

### What changed and why

**Problem.** The README compared the model only with a constant prior and called the result an
8.3% log-loss reduction. Any model with signal beats a coin flip. There were no intervals on the
differences, and no comparison with the economy information the dataset contains. An interviewer
could fairly ask "compared to what?".

**What was added.**
- [`ml/evaluate.py`](../ml/evaluate.py), with tests in
  [`ml/tests/test_evaluate.py`](../ml/tests/test_evaluate.py).
- [`baseline-evaluation.json`](baseline-evaluation.json) and
  [`figures/calibration.png`](figures/calibration.png).
- An updated README results section, and notes in [evaluation.md](evaluation.md) and
  [methodology.md](methodology.md).

The active model is unchanged.

**Decisions and alternatives.**
- **B0 = 0.5, not the Team1 rate.**
  - The model is perspective-symmetric by design: swapping team order must swap the probability.
    A constant 0.5819 exploits team order, which the model deliberately ignores. It would make B0
    look better for a reason unrelated to round play.
  - Both are reported. Labelling which one is B0 prevents a misleading comparison either way.
- **B1 on buy type, with "pre-round" defined as after the buy phase.**
  - Excluding economy entirely would leave no economy baseline, and the spec's question ("does
    the model beat economy alone?") unanswered.
  - Bank is weak (training AUC 0.52) and has impossible values.
  - A full table of buy-type pairs would not be a one-feature heuristic.
  - The timing check was run on training data, so the decision did not look at test.
- **The same calibration recipe for every learned model.**
  - Comparing uncalibrated baselines with a calibrated M would credit M for calibration, not for
    modeling.
  - The temperatures B1 and B2 received (0.95 and 0.97) were close to 1, so this barely changes
    their numbers. The rule is still what makes the comparison fair.
- **A paired series-cluster bootstrap.**
  - Rounds within a map, and maps within a series, share the same two teams, so they are not
    independent. Resampling rounds or map-games would understate uncertainty.
  - Pairing matters for close comparisons. M's and B2's individual accuracy intervals overlap
    ([61.66, 62.68] and [60.99, 61.94]). The paired difference is +0.73 points [+0.38, +1.03],
    which excludes zero.
- **Ablations on validation.** Retraining and comparing on test would make the test period a
  development set.
- **Reproduction gates.** The script refuses to report unless M and B2 reproduce their frozen
  test log losses. That proves this evaluation measures the same models the README already
  described.
- **Equal-width ECE bins.** Quantile bins would follow each model's own spread of predictions, and
  B1 has only 7 distinct predictions. Fixed bins make ECE comparable across the four models.

**Interview questions you should be able to answer**

1. *Your XGBoost model loses to a one-feature heuristic. Is the model bad?*
   - It beats the baseline that uses the same information. Against logistic regression on its own
     features, log loss is 0.028 lower, with a CI excluding zero.
   - It loses to buy type because buy type is information it never sees: each team's spending once
     the buy phase ends. The model predicts before that point.
   - The finding is that economy is the largest missing signal. The next step is a model that
     includes it, developed on validation and confirmed on a fresh holdout, not on this test set.
2. *Why a paired series bootstrap, and when does pairing change the conclusion?*
   - The maps in a series share the same two teams, so they are correlated. Resampling whole
     series keeps that correlation.
   - Scoring every model on the same draw removes the variation they share, such as a draw with
     many upsets. The difference's interval is then much tighter than either model's interval.
   - M vs B2 accuracy shows it: the individual intervals overlap, but the paired difference
     excludes zero.
3. *The buy-type column is labeled "ObservedTimingUnknown". How do you know it isn't leaking
   the round's outcome?*
   - In all 18,235 training pistol rounds both teams are recorded as `eco`, and every team starts
     those rounds with the same money. So the field describes that round's own buy.
   - It predicts the previous round's winner (AUC 0.774) better than the current one (0.681), and
     barely predicts the next one (0.490). That fits economy carried in from earlier rounds, not
     a post-round value.
   - The evidence comes from training data only, and it remains indirect. That is why the active
     model still excludes the field and only the baseline uses it.

---

## Rebuild stage 2: the VCT 2021–2026 dataset, built and imported (2026-12-08)

**The M1, M2 and M3 numbers above describe the old dataset** (13,228 maps played between July 2020
and January 2022). They will be replaced when the API (stage 3) and the models (stage 4) run on
the dataset described here. Until then the app does not run at this commit; see
[Not working until stages 3 and 4](#not-working-until-stages-3-and-4).

### Result

A build step turns the Kaggle "Valorant Champion Tour 2021-2026 Data" CSVs into eight normalized
tables, and the importer loads them into PostgreSQL. The audit behind the choices is in
[data-audit-vct.md](data-audit-vct.md). Rows in PostgreSQL after the import, per season:

| Season | Split | Tournaments | Stages | Series | Maps | Player rows | Rounds | Players in the season |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 2021 | train | 142 | 327 | 7,057 | 13,944 | 139,440 | 281,570 | 11,051 |
| 2022 | train | 58 | 164 | 3,815 | 8,651 | 86,510 | 176,249 | 7,517 |
| 2023 | train | 10 | 17 | 331 | 830 | 8,300 | 17,757 | 284 |
| 2024 | train | 15 | 34 | 434 | 1,101 | 11,010 | 23,329 | 260 |
| 2025 | validation | 15 | 26 | 498 | 1,267 | 12,670 | 26,784 | 313 |
| 2026 | test | 15 | 30 | 622 | 1,587 | 15,870 | 33,697 | 385 |
| **All** | | **255** | **598** | **12,757** | **27,380** | **273,800** | **559,386** | |

The `teams` table has 3,936 rows and `players` has 15,452. All eight tables together have
893,564 rows.

- **Kept:** 27,380 of 28,166 maps (97.21%) and 12,757 of 12,952 series (98.49%). The 786 excluded
  maps are counted by cause below. This is 2.07 times the old dataset's 13,228 maps.
- **Order without dates.** Every series has a `sequence` from 1 to 12,757 and every map one from
  1 to 27,380. On the 2,027 series of 2021 that have a date in the old dataset, the key puts 14 of
  3,237 pairs of a team's consecutive series the wrong way round (0.43%). Match ID alone gets 155
  wrong (4.79%).
- **Economy:** 429,993 of 559,386 rounds (76.87%) have loadout values and credits. The rest are
  NULL, never zero.
- **Import:** 49.8 s for a new database (median of 3 runs, 43.6 to 57.9 s). Importing the same
  build again takes 4.9 s (3.7 to 5.1 s) and writes nothing. The database is 293 MB.
- **Deterministic:** a fresh build reproduced the committed report exactly, including the
  revision hash `f79f87ff5c34`.

### Setup

| Item | Value |
|---|---|
| Build | `python -I -m scripts.build_vct data/vct --output data/normalized --report docs/vct-build-report.json` (18.3 s) |
| Order check | `python -I -m scripts.check_vct_order data/vct --current data/source` |
| Import | `alembic upgrade head`, then `python -m scripts.import_data --observations data/normalized` |
| Code | Order key `a729947`, build `21bbd7a`, schema and importer `8026a88` |
| Date | 2026-12-08 |
| Machine | Apple M2, 8 GiB RAM, macOS 27.0; Python 3.12.11, pandas 2.3.3, SQLAlchemy 2.0.43, Alembic 1.16.5, psycopg 3.2.10 |
| Database | **PostgreSQL 17.11** (Debian 17.11-1.pgdg13+2), `postgres:17` image in a throwaway container on `127.0.0.1:55432`, Docker Engine 29.8.0, `--shm-size 256m`, default settings. Each timed run used a new, empty database. The container was removed afterwards. It was not the Compose `db` service |
| Data | 48 source files, 8 per season. The SHA-256 of each is in the report under `source_files`. No CSV is committed |
| Build output | Revision `f79f87ff5c3415492c73e7560953cf3bf18aebc746e5f7ac6ba10fdd725ede72`; 57 MB in `data/normalized/` (git-ignored) |
| Outputs | [`vct-build-report.json`](vct-build-report.json), [`vct-order-check.json`](vct-order-check.json) |

### Evidence

#### Maps kept and excluded

A map is excluded by the first check it fails, in the order of the table, so each excluded map
is counted once.

| | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | All |
|---|---:|---:|---:|---:|---:|---:|---:|
| Map rows in the source file | 14,503 | 8,884 | 830 | 1,104 | 1,277 | 1,588 | 28,186 |
| Exact duplicate rows dropped | 16 | 4 | 0 | 0 | 0 | 0 | 20 |
| Maps | 14,487 | 8,880 | 830 | 1,104 | 1,277 | 1,588 | 28,166 |
| **Kept** | 13,944 | 8,651 | 830 | 1,101 | 1,267 | 1,587 | **27,380** |
| **Excluded** | 543 | 229 | 0 | 3 | 10 | 1 | **786** |
| No map name | 20 | 20 | 0 | 0 | 0 | 0 | 40 |
| Showmatch | 0 | 0 | 0 | 0 | 5 | 0 | 5 |
| The same series and map occurs more than once | 11 | 0 | 0 | 0 | 0 | 0 | 11 |
| No single Game ID in the season's ID file | 14 | 4 | 0 | 0 | 1 | 0 | 19 |
| Final score is not a finished map | 16 | 12 | 0 | 0 | 0 | 0 | 28 |
| No round rows | 42 | 18 | 0 | 0 | 1 | 0 | 61 |
| Round winners do not rebuild the final score | 58 | 29 | 0 | 0 | 1 | 0 | 88 |
| No round tells the sides | 152 | 89 | 0 | 3 | 1 | 1 | 246 |
| Rounds disagree about the sides | 4 | 1 | 0 | 0 | 1 | 0 | 6 |
| No scoreboard | 3 | 0 | 0 | 0 | 0 | 0 | 3 |
| Scoreboard is not ten players, five a side | 222 | 56 | 0 | 0 | 0 | 0 | 278 |
| A player has no kills, deaths or assists | 1 | 0 | 0 | 0 | 0 | 0 | 1 |

Four more checks excluded nothing in any season: an unknown win method, a player without exactly
one agent, a title that does not name the two teams, and two names sharing one player ID.

A finished map is 13 rounds against 11 or fewer, or an overtime score won by two.

**Series.** The ID files list 12,952 series (7,225 / 3,842 / 331 / 434 / 498 / 622). 12,757 kept
at least one map (7,057 / 3,815 / 331 / 434 / 498 / 622). 195 lost every map. 401 kept series are
missing at least one map that was played (239 / 154 / 0 / 3 / 4 / 1). Their remaining maps keep
their original map numbers, so the gap is visible.

#### Sides

The half-score columns are mislabelled (audit, question 4), so they are not used. A round's win
method names the winner's side: a spike detonation is an attacking win, a defuse or a time-out
is a defending win, and an elimination says nothing. One such round in regulation fixes which
side each team started on. Teams swap after round 12. In overtime they swap every round, and
round 25 is played on the starting sides.

- Among kept maps, 163,675 of 549,340 regulation rounds name a side.
- All such rounds in a map must agree. 6 maps were excluded because they did not, and 246 because
  no round names a side.
- The overtime rule is checked, not assumed. 2,713 of the 10,046 overtime rounds in kept maps
  name a side, in 1,625 maps. All 2,713 match the rule; a map with one that did not would be
  among the 6 excluded.
- Attackers win 49.65% of all kept rounds.

#### Economy

Economy comes from a separate file per season. A map uses it only if the file agrees with the
win-method file on who won each round, and it covers every round, or exactly rounds 1 to 24 of a
map that went to overtime. A round gets all six values (loadout value, remaining credits and buy
class, for both teams) or none.

| | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | All |
|---|---:|---:|---:|---:|---:|---:|---:|
| Maps with economy | 8,652 | 8,643 | 771 | 813 | 998 | 1,215 | 21,092 |
| of those, regulation rounds only | 0 | 0 | 96 | 78 | 120 | 125 | 419 |
| Maps with no economy rows | 5,292 | 7 | 59 | 288 | 269 | 372 | 6,287 |
| Maps whose economy disagrees on winners | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| **Rounds with economy** | 175,119 | 175,891 | 16,093 | 16,920 | 20,677 | 25,293 | **429,993** |
| **Rounds without** | 106,451 | 358 | 1,664 | 6,409 | 6,107 | 8,404 | **129,393** |
| because the map has none | 106,335 | 172 | 1,241 | 6,104 | 5,639 | 7,868 | 127,359 |
| because the file stops before overtime | 0 | 0 | 412 | 304 | 464 | 536 | 1,716 |
| because the file has 0 for a team's loadout and credits | 116 | 186 | 11 | 1 | 4 | 0 | 318 |
| Share of rounds with economy | 62.2% | 99.8% | 90.6% | 72.5% | 77.2% | 75.1% | 76.9% |

**Buy class.** The file's own label changes meaning between seasons: 2021–2022 use four value
bands, and 2023–2026 use "Pistol", "Eco", "Half Buy" and "Full Buy" with different limits. The
build recomputes one class from the loadout value in every season: eco under 5,000, semi-eco
from 5,000, semi-buy from 10,000, full-buy from 20,000.

- In 2021 the recomputed class equals the file's label for 349,568 of 350,238 team-rounds, and
  in 2022 for 350,546 of 351,782. All of the other 670 and 1,236 have a loadout value exactly on
  a band edge.
- In all 42,130 pistol rounds (rounds 1 and 13) with economy, both teams are `eco`.
- The largest loadout value is 36,200 and the largest remaining credits 45,000.

#### Scoreboard statistics

A kept map has ten players, five a side, each with one agent and with kills, deaths and assists.
Combat score, damage and first kills are missing for whole maps, mostly in the China league, and
stay NULL:

| Player rows without | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | All |
|---|---:|---:|---:|---:|---:|---:|---:|
| Combat score (ACS) | 120 | 20 | 90 | 0 | 10 | 80 | 320 |
| Damage per round (ADR) | 150 | 30 | 590 | 1,410 | 930 | 480 | 3,590 |
| First kills | 120 | 20 | 580 | 1,410 | 920 | 400 | 3,450 |
| First deaths | 150 | 30 | 590 | 1,410 | 919 | 400 | 3,499 |
| Maps where all ten have all of them | 13,929 | 8,648 | 771 | 960 | 1,174 | 1,539 | 27,021 |

#### Players and teams

The match files name players and teams; only the ID files carry IDs.

- A name gets the ID its own season's ID file gives it. This covers every name in 2022–2026 but
  one, and 10,662 of 11,051 names in 2021.
- 39 names in 2021 take the single ID that other seasons give the name.
- 350 names in 2021 and 1 in 2022 have no usable ID. They get a generated ID, at or above
  1,000,000,000, derived from the name. The `players` table has 351 such rows (2.27%), with a
  NULL `source_id`, on 998 scoreboard rows in 436 maps. One team name has a generated ID.
- Team names come from the match title. The team columns rename a team in 66 / 30 / 66 / 99 maps
  of 2023–2026.
- 217 names carry more than one source ID, always in different seasons, and stay separate
  players (8,816 scoreboard rows). 13 IDs carry more than one name and stay one player, shown
  under the latest name.

#### Order key

Per season, each name rule becomes a constraint "every series of group A is played before every
series of group B". The order satisfies every constraint and otherwise follows Match ID. Seasons
follow each other: 2021 has sequence 1 to 7,057, 2022 from 7,058, 2023 from 10,873, 2024 from
11,204, 2025 from 11,638 and 2026 from 12,136 to 12,757. Maps of a series are ordered by Game ID.
No season's rules contradicted each other.

How often a name could not be read, and what decided instead. The rows overlap:

| Series | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | All |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ordered (every series in the ID file) | 7,225 | 3,842 | 331 | 434 | 498 | 622 | 12,952 |
| Round name gives a place in the bracket | 6,187 | 3,551 | 297 | 406 | 498 | 572 | 11,511 |
| Round name gives none: Match ID orders it inside its stage | 1,038 | 291 | 34 | 28 | 0 | 50 | 1,441 |
| Stage name unread in a tournament with several stages: Match ID orders it among them | 208 | 120 | 0 | 0 | 0 | 0 | 328 |
| Tournament name unread: Match ID places the tournament in the season | 617 | 463 | 297 | 40 | 40 | 48 | 1,505 |
| No name rule applies at all: Match ID alone | 36 | 5 | 0 | 0 | 0 | 0 | 41 |
| Place differs from plain Match ID order | 5,787 | 1,379 | 37 | 252 | 78 | 94 | 7,627 |
| League series held back to the start of its phase | 0 | 0 | 0 | 123 | 164 | 187 | 474 |

So Match ID alone decides 41 series (0.3%). It is the tie-break inside a stage for 1,441 (11.1%),
and it places the whole tournament for 1,505 (11.6%). Of the 1,441, 1,423 are kept series.

Checked against the dates the old dataset has for 2,027 of the 7,225 series of 2021. "Wrong" is a
pair of series the order puts the other way round from their dates:

| Pairs of dated series | Pairs | Match ID alone | + round names | + stage names | + tournament names (the key) |
|---|---:|---:|---:|---:|---:|
| All | 2,051,495 | 77,102 (3.76%) | 77,408 (3.77%) | 61,377 (2.99%) | 53,729 (2.62%) |
| In one tournament | 24,222 | 2,733 (11.28%) | 2,166 (8.94%) | 1,066 (4.40%) | 1,066 (4.40%) |
| Sharing a team | 28,056 | 473 (1.69%) | 397 (1.42%) | 180 (0.64%) | 41 (0.15%) |
| One team's consecutive series | 3,237 | 155 (4.79%) | 102 (3.15%) | 39 (1.20%) | 14 (0.43%) |

Each kind of rule against the same dates:

| Rule | Rules in 2021 | Dated pairs they order | Dates disagree | Match ID disagrees |
|---|---:|---:|---:|---:|
| Tournament before tournament | 623 | 196,111 | 12 | 1,755 |
| Stage before stage | 267 | 11,432 | 0 | 1,075 |
| Bracket round before the next round | 1,008 | 4,539 | 10 | 285 |
| Upper-bracket round before the lower-bracket round it feeds | 164 | 266 | 3 | 20 |

#### Import

| Run | Database | Importer's timer | Wall clock |
|---|---|---:|---:|
| 1 | new, empty | 57.9 s | 59.0 s |
| 2 | new, empty | 43.6 s | 45.0 s |
| 3 | new, empty | 49.8 s | 51.2 s |
| Repeat of each | already imported | prints "Observations already imported" | 5.1, 4.9, 3.7 s |

- The timer includes reading the CSVs and checking them against the report's hashes.
- **Size:** 307,345,075 bytes (293 MB) straight after the import, the same in runs 2 and 3.
  Run 1's database was 307,418,803 bytes after a repeat import and the read queries below.
  The table sizes are from run 1.

| Table | Total | Rows only | Note |
|---|---:|---:|---|
| `game_players` | 210 MB | 164 MB | Indexes are 46 MB, of which `ix_game_players_summary` is 32 MB |
| `rounds` | 65 MB | 52 MB | Primary key 13 MB |
| `games` | 5,448 kB | 3,328 kB | |
| `matches` | 2,152 kB | 1,008 kB | |
| `players` | 1,624 kB | 696 kB | |

- **Counts:** the importer compares the count of every table with the report before it commits.
  `dataset_revisions` holds the revision and the eight counts.
- **Content:** 24 sums and counts over the kills, deaths, assists, combat score, damage, first
  kills, loadout values, credits, sides, buy classes, scores and sequences are the same in
  PostgreSQL and in the CSVs. The `stats` JSON agrees with the `kills` column on all 273,800 rows.
- **Order:** `matches.sequence` is 1 to 12,757 and `games.sequence` 1 to 27,380, with no repeats.
- **Shape:** `matches` has no `date`, `patch` or `event` column. 27 rounds keep a loadout value of
  0 because the team's remaining credits are not 0 (at least 500).

#### Tests

- 89 new tests: 51 for the order key, 20 for the build, 3 for the two commands, 15 for the
  importer. They run on a small artificial dataset written by `ml/tests/vct_dataset.py`.
- Fast suite on SQLite: 320 passed, 4 expected failures, 27 deselected.
- CI's two commands on PostgreSQL 17.11: 320 passed and 3 expected failures, then 1 expected
  failure.
- The 4 expected failures are strict, so each fails the suite once its stage fixes it. They are
  listed in the next section.

### Not working until stages 3 and 4

The schema changed in place, and the API and training code were left alone on purpose.

**API (stage 3).** `backend.app.main` still imports and starts. These fail when called:
- `GET /api/overview` reads `Match.date` for its trend and its coverage dates
  ([`main.py`](../backend/app/main.py) lines 209 and 235–236).
- `GET /api/matches` filters on `Match.event` and `Match.date` and orders by `Match.date`
  (lines 264–280).
- `GET /api/players/{id}/trends` formats `Match.date` (line 461).
- Every endpoint that returns a game goes through `game_out` in
  [`analytics.py`](../backend/app/repositories/analytics.py), which reads `date`, `event` and
  `patch`. `impact_rows` orders by `Match.date` and `earlier_performances` compares it, so the
  player history, impact, peer-range and coach endpoints fail too.
- [`schemas/__init__.py`](../backend/app/schemas/__init__.py): `GameOut` requires `date` and
  `event`, and `PlayerOut.acs` and `adr` are required numbers but can now be NULL.
- [`peer_ranges.py`](../backend/app/services/peer_ranges.py) matches research rows on a game's
  patch.
- `GET /api/matches/{id}/rounds` reads no removed column, but it still reports
  `unknown_overtime_side`, which is no longer true.
- `/ready` stays 503 until a model trained on this build is imported.

**Tests.**
- Stage 3, expected failures: `test_event_search_interprets_sql_wildcards_as_literal_text`,
  `test_coach_history_excludes_future_other_agent_and_same_series_and_upgrades_cache`,
  `test_peer_range_endpoint_is_optional_and_checks_performance_exists`.
- Stage 4, expected failure: the train-to-import test in `scripts/tests/test_model_release.py`.
- The 20 `dataset`-marked tests in `backend/tests/test_api.py` error on a local SQLite file
  built from the old dataset (`no such column: games.sequence`). CI does not run them.

**Models (stage 4).** `ml/train.py` and `ml/preprocessing/audit.py` still read the old three
files in `data/source`. They run, but their artifacts name `source_hashes`, not a build
revision, so the importer refuses them. No model is trained on this build yet, so no predictions
or player totals exist for it.

**Frontend (stage 3).** Not changed and not run. Its tests use a fixture server, so the schema
change does not reach them. Pages and components that show a date, an event or a patch will need
the season, tournament and stage in their place.

**Operations.** The migration refuses a database that holds observations, so an existing database
cannot be upgraded in place. Use a new, empty one. [development.md](development.md) still
describes the old flow below its note.

### Limits

- **The order is not a clock.** `sequence` says which series came first. It cannot give days of
  rest, or say that two series were played on the same day.
- **The check against dates is in-sample.** The rules were written while looking at the 2021
  dates. No dates exist for 2022–2026, so the key is unverified there.
- **Regions inside a league phase are not ordered reliably in 2024–2026.** The four regional
  leagues of a phase run at the same time, and their pages were created in blocks. A feature must
  not depend on the order of two series from different regions in one phase.
- **2023 tournaments are placed by Match ID.** 297 of its 331 series are in tournaments whose
  name no rule reads.
- **883 kept maps have exactly one regulation round that names a side.** One wrong win method
  there would flip the sides of the whole map. Only 6 maps anywhere have rounds that disagree.
- **Economy is uneven.** 2021 has it for 62.2% of rounds, 2022 for 99.8%. From 2023 no overtime
  round has it. A model that uses economy sees a different mix of maps than one that does not.
- **The importer checks counts, not content.** The content comparison above was run once by hand.
- **Player totals were not measured at this size.** They need predictions, which need stage 4.
  Tests cover the new behaviour: an average is over the maps that have the value, and NULL when
  none does.
- **Import time was measured on one laptop,** 3 runs, with Docker Desktop.
- **`game_players.stats` repeats the scoreboard row as JSON,** inside that table's 164 MB. It
  stays because the API reads it; stage 3 can decide.
- **Nothing here looked at 2025 or 2026 outcomes to make a choice.** The split is by season, and
  the filters are the same in every season. Training scope is a stage 4 decision.

### Reproduce

```bash
git checkout 8026a88
python -I -m scripts.build_vct data/vct --output data/normalized --report docs/vct-build-report.json
python -I -m scripts.check_vct_order data/vct --current data/source   # needs the old dataset's dates
docker run -d --name impactai-stage2-pg --shm-size 256m -p 127.0.0.1:55432:5432 \
  -e POSTGRES_USER=impactai -e POSTGRES_PASSWORD=throwaway -e POSTGRES_DB=impactai_vct postgres:17
export DATABASE_URL=postgresql+psycopg://impactai:throwaway@127.0.0.1:55432/impactai_vct
alembic upgrade head
time python -m scripts.import_data --observations data/normalized   # again: changes nothing
docker rm -f -v impactai-stage2-pg
pytest -q ml/tests/test_vct_order.py ml/tests/test_vct_build.py scripts/tests/test_vct_commands.py \
  scripts/tests/test_import_data.py
```

### What changed and why

**Problem.** The old dataset stops in January 2022 and its source is not documented. The VCT
dataset covers 2021–2026, but it has no dates and no patches, its economy file is incomplete,
its side columns are mislabelled, and its match files identify players by name only. The app's
schema assumed all of those.

**What was added.**
- [`ml/preprocessing/vct_order.py`](../ml/preprocessing/vct_order.py): the order of play.
- [`ml/preprocessing/vct_build.py`](../ml/preprocessing/vct_build.py) and
  [`scripts/build_vct.py`](../scripts/build_vct.py): the build and its quality report.
- [`scripts/check_vct_order.py`](../scripts/check_vct_order.py): the check against 2021 dates.
- Migration `e5b7c1d09a42` and the models: `tournaments`, `stages`, `dataset_revisions`;
  `season`, `sequence` and bracket round on `matches`; `sequence`, map number and first side on
  `games`; six nullable economy columns on `rounds`. `date`, `event`, `patch` and the unused
  `raw` JSON columns are gone.
- [`scripts/import_data.py`](../scripts/import_data.py): `--observations` for a build, and
  `--version` for a model trained on that build.

**Decisions and alternatives.**
- **Constraints plus a tie-break, not a sort key.**
  - A sort key of (tournament, stage, round) needs every name to have a rank. Many names say
    nothing, and two regional tournaments cannot be ranked against each other at all.
  - A constraint is added only where a name is clear. Everything else falls back to Match ID,
    and the report counts how often.
  - Match ID alone was the other option. It is wrong for 11.28% of dated pairs inside one
    tournament, because match pages are not created in the order the matches are played.
  - Fetching dates from VLR was ruled out.
- **Sides from win methods.** The alternative, the half-score columns, is mislabelled. Win
  methods also allow a check: every round that names a side must agree with the swap rule.
- **A failed map is dropped; its series stays.** Dropping whole series would lose 401 more
  series that still have usable maps. The cost is a gap in the map numbers of those series.
- **Combat score, damage and first kills are nullable.** Requiring them would drop 359 more
  maps. 341 of those are in 2023–2026, and 333 of the 341 are in China tournaments, so the
  filter would remove one region, not random maps. Kills, deaths and assists are still
  required.
- **Economy is NULL where missing, and all six values or none.** Zero is a real value (27 rounds
  have a zero loadout), so a zero fill could not be told from data. A CHECK constraint keeps the
  six values together, so no round has a loadout value without a buy class.
- **One buy class from the value, not the file's label.** The label's bands change in 2023.
  A model trained on 2021–2022 labels would read later seasons differently.
- **The season's source ID first, a generated ID last.** IDs from the source keep two players
  with the same name apart. Hashing the name gives the same generated ID on every build, and
  the build stops if two names ever hash to one ID.
- **One build per database, named by a hash.** The importer refuses a second build, and refuses
  a model that was not trained on the build in the database. Merging builds would leave rows
  whose origin nobody could state.
- **The migration refuses a database with rows.** Old rows have no season, tournament or
  sequence, and nothing could derive them. Keeping both shapes side by side would double the
  schema and make every query choose.
- **Split by season, stored on the series.** 2021–2024 train, 2025 validation, 2026 test. The
  season comes from the folder a file is in, so the split does not depend on the order key.

**Failure modes.**
- **A new naming convention.** A name no rule reads falls back to Match ID without an error. The
  `order` section of the report counts it, so a jump in those counts after a data update is the
  signal to read.
- **Contradicting rules.** The build stops; it does not pick a winner.
- **A changed source file.** The revision changes, and the importer refuses it for a database
  that holds the earlier build.
- **An edited build file.** `load` compares each CSV with the report's hash and stops.
- **An interrupted import.** The import is one transaction, so nothing is left behind. Two
  imports cannot run at once: the second waits on a table lock.
- **A Match ID or Tournament ID used in two seasons,** or a source ID in the generated range:
  the build stops.

**Interview questions you should be able to answer**

1. *The dataset has no dates. How do you split by time and build "recent form" features?*
   - The split does not need the order: it is by season, and the season is the folder.
   - Inside a season, tournament, stage and round names give constraints, and Match ID decides
     the rest.
   - Against the 2021 dates, a team's consecutive series are in the wrong order 0.43% of the
     time, down from 4.79% with Match ID alone.
   - That check is in-sample, and 2022–2026 have no dates to check. Regions inside a league
     phase are not ordered reliably, so form features should use a team's own history.
2. *The side columns are wrong. How do you know which side a team played, overtime included?*
   - A detonation is an attacking win; a defuse or a time-out is a defending win. One such
     round fixes the starting sides.
   - Teams swap after round 12 and every round in overtime.
   - Every round that names a side must agree. 6 maps did not and were excluded, and 246 had no
     such round. All 2,713 overtime rounds that name a side match the rule.
   - The weak spot is the 883 maps that rest on a single round.
3. *A quarter of the rounds have no economy. Why NULL, and what does that cost later?*
   - Zero is a possible loadout value, so a zero fill would look like a team that bought
     nothing. Dropping those maps would remove 38% of 2021's rounds and every overtime round
     from 2023 on.
   - NULL keeps the choice open: a model can use only rounds with economy, or handle missing
     values itself.
   - The cost is that "rounds with economy" is not a random sample. It leans to 2022 and away
     from overtime, so results on it must be reported next to results on all rounds.
