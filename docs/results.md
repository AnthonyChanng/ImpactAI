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

---

## Rebuild stage 4: both models retrained on the VCT build and scored once on 2026 (2026-12-08)

**The M3 numbers above describe the old dataset and the old model.** These describe
`v1-4755c6c4a49d`, trained on the build of stage 2 (revision `f79f87ff5c34`). The API does not
serve it yet: `ml/artifacts/current.json` still names `v1-1c8c8207cf73`, and stage 3 comes next.
See [Not working until stage 3](#not-working-until-stage-3).

### Result

The round model is XGBoost depth 5 with economy inputs, trained on the 2021–2024 rounds that
have economy, plus a fallback of the same kind without economy inputs for the rounds that have
none. One temperature (1.1450) calibrates both. It was compared with three baselines on the 2026
season: 33,697 rounds in 1,587 maps and 622 series. 25,293 of those rounds have economy and 8,404
do not. Brackets are 95% intervals from 1,000 paired series-bootstrap resamples. Lower log loss,
Brier score and ECE are better; higher ROC-AUC and accuracy are better.

**Test rounds with economy** (25,293 rounds in 478 series). Here B1 and M have the same
information.

| Model | Log loss | Brier | ROC-AUC | Accuracy | ECE (10 bins) |
|---|---:|---:|---:|---:|---:|
| B0: constant 0.5 | 0.6931 | 0.2500 | 0.5000 | 49.31% [48.46, 50.20] | 0.0069 [0.0006, 0.0154] |
| B1: buy-class difference (one input) | 0.6345 [0.6310, 0.6382] | 0.2230 [0.2213, 0.2247] | 0.6706 [0.6650, 0.6762] | 60.03% [59.44, 60.64] | 0.0328 [0.0271, 0.0391] |
| B2: logistic regression, same inputs as M | 0.6302 [0.6264, 0.6339] | 0.2210 [0.2192, 0.2226] | 0.6824 [0.6761, 0.6888] | 61.33% [60.70, 61.95] | 0.0337 [0.0285, 0.0396] |
| M: selected XGBoost + temperature | 0.6223 [0.6186, 0.6261] | 0.2181 [0.2165, 0.2197] | 0.6854 [0.6793, 0.6916] | 61.49% [60.89, 62.15] | 0.0152 [0.0114, 0.0210] |

| Difference | Log loss | Brier | ROC-AUC | Accuracy (points) | ECE |
|---|---:|---:|---:|---:|---:|
| M − B0 | −0.0708 [−0.0745, −0.0670] | −0.0319 [−0.0335, −0.0303] | +0.1854 [+0.1793, +0.1916] | +12.18 [+11.07, +13.26] | +0.0082 [+0.0008, +0.0179] |
| M − B1 | **−0.0122 [−0.0141, −0.0103]** | −0.0048 [−0.0056, −0.0041] | +0.0148 [+0.0112, +0.0182] | +1.45 [+0.77, +2.12] | −0.0176 [−0.0223, −0.0107] |
| M − B2 | **−0.0079 [−0.0091, −0.0066]** | −0.0028 [−0.0033, −0.0023] | +0.0030 [+0.0012, +0.0046] | +0.15 [−0.17, +0.50] | −0.0185 [−0.0220, −0.0134] |

**All test rounds** (33,697 rounds in 622 series). B1 predicts 0.5 on the 8,404 rounds without
economy, and M answers there with its fallback.

| Model | Log loss | Brier | ROC-AUC | Accuracy | ECE (10 bins) |
|---|---:|---:|---:|---:|---:|
| B0: constant 0.5 | 0.6931 | 0.2500 | 0.5000 | 49.56% [48.82, 50.26] | 0.0044 [0.0002, 0.0118] |
| B1: buy-class difference (one input) | 0.6492 [0.6460, 0.6525] | 0.2297 [0.2283, 0.2313] | 0.6352 [0.6282, 0.6417] | 57.61% [57.02, 58.23] | 0.0238 [0.0203, 0.0294] |
| B2: logistic regression, same inputs as M | 0.6416 [0.6384, 0.6450] | 0.2261 [0.2246, 0.2276] | 0.6664 [0.6603, 0.6721] | 60.74% [60.18, 61.27] | 0.0266 [0.0216, 0.0321] |
| M: selected XGBoost + temperature | 0.6288 [0.6257, 0.6322] | 0.2209 [0.2196, 0.2223] | 0.6786 [0.6727, 0.6838] | 61.23% [60.69, 61.76] | 0.0130 [0.0094, 0.0181] |

| Difference | Log loss | Brier | ROC-AUC | Accuracy (points) | ECE |
|---|---:|---:|---:|---:|---:|
| M − B0 | −0.0643 [−0.0675, −0.0609] | −0.0291 [−0.0304, −0.0277] | +0.1786 [+0.1727, +0.1838] | +11.67 [+10.83, +12.63] | +0.0086 [+0.0017, +0.0154] |
| M − B1 | −0.0204 [−0.0226, −0.0181] | −0.0088 [−0.0099, −0.0078] | +0.0433 [+0.0375, +0.0494] | +3.62 [+2.94, +4.36] | −0.0108 [−0.0156, −0.0057] |
| M − B2 | −0.0128 [−0.0144, −0.0114] | −0.0052 [−0.0058, −0.0046] | +0.0122 [+0.0099, +0.0146] | +0.49 [+0.16, +0.83] | −0.0136 [−0.0171, −0.0089] |

**Test rounds without economy** (8,404 rounds in 256 series). B1 is B0 here. This is the fallback
on its own.

| Model | Log loss | Brier | ROC-AUC | Accuracy | ECE (10 bins) |
|---|---:|---:|---:|---:|---:|
| B0 and B1: 0.5 | 0.6931 | 0.2500 | 0.5000 | 50.33% [49.01, 51.69] | 0.0033 [0.0002, 0.0169] |
| B2: logistic regression, no economy | 0.6760 [0.6718, 0.6801] | 0.2415 [0.2394, 0.2435] | 0.6039 [0.5923, 0.6153] | 58.97% [57.96, 60.01] | 0.0148 [0.0090, 0.0246] |
| M: fallback XGBoost + temperature | 0.6483 [0.6439, 0.6529] | 0.2292 [0.2272, 0.2314] | 0.6541 [0.6434, 0.6641] | 60.47% [59.38, 61.44] | 0.0112 [0.0093, 0.0219] |

M − B2 here is −0.0277 log loss [−0.0310, −0.0245]. M − B0 is −0.0448
[−0.0493, −0.0402].

- **M beats B1 where both know the buy.** On rounds with economy its log loss is 0.0122 lower
  (95% CI 0.0103 to 0.0141), and it is better on Brier score, ROC-AUC, accuracy and ECE. In M3
  the old model, which had no economy input, lost to the buy-type baseline by 0.0212.
- **The margin over B1 is small.** One input, the buy-class difference, reaches 0.6345. The two
  loadout values, the credits kept, the score, the side and the map together add 0.0122.
- **M beats B2 by less than in M3.** 0.0079 log loss with economy (0.0281 in M3). Its accuracy is
  not clearly higher: +0.15 points [−0.17, +0.50]. With economy among the inputs, a linear model
  gets most of the signal.
- **The gap on all rounds is wider for a reason that is not skill.** B1 has nothing to look at
  on a quarter of the test rounds. Read M − B1 on the first table.
- **B0 has the lowest ECE.** Team 1 wins 49.56% of test rounds, so a constant 0.5 is almost
  perfectly calibrated and says nothing. M's ECE (0.0130) is below B1's and B2's.
- **In overtime M is no better than a coin.** On the 690 overtime rounds of the test season its
  log loss is 0.6958, ROC-AUC 0.4788 and accuracy 48.12% (no interval was computed for slices).

![Round model calibration on the 2026 season](figures/vct-round-calibration.png)

**Player model.** XGBoost on the finished scoreboard of one player in one map, trained on
2023–2024, temperature 0.9047. It says how strongly a stat line goes with the team having won; it
predicts nothing. 15,870 test rows in 622 series.

| Model | Log loss | Brier | ROC-AUC | Accuracy | ECE (10 bins) |
|---|---:|---:|---:|---:|---:|
| B0: constant 0.5 | 0.6931 | 0.2500 | 0.5000 | 50.00% | 0.0000 |
| K/D only | 0.5326 [0.5235, 0.5422] | 0.1800 [0.1765, 0.1839] | 0.8046 [0.7961, 0.8125] | 72.19% [71.35, 72.97] | 0.0132 [0.0105, 0.0208] |
| ACS only | 0.6482 [0.6451, 0.6514] | 0.2287 [0.2273, 0.2302] | 0.6641 [0.6580, 0.6698] | 61.42% [60.78, 62.02] | 0.0108 [0.0068, 0.0188] |
| M: selected XGBoost + temperature | 0.4230 [0.4102, 0.4363] | 0.1398 [0.1350, 0.1449] | 0.8832 [0.8747, 0.8911] | 78.71% [77.77, 79.60] | 0.0185 [0.0158, 0.0243] |

| Difference | Log loss | Brier | ROC-AUC | Accuracy (points) | ECE |
|---|---:|---:|---:|---:|---:|
| M − B0 | −0.2702 [−0.2829, −0.2568] | −0.1102 [−0.1150, −0.1051] | +0.3832 [+0.3747, +0.3911] | +28.71 [+27.77, +29.60] | +0.0185 [+0.0158, +0.0243] |
| M − K/D | −0.1097 [−0.1154, −0.1038] | −0.0402 [−0.0424, −0.0381] | +0.0786 [+0.0754, +0.0821] | +6.53 [+5.92, +7.17] | +0.0053 [−0.0019, +0.0108] |
| M − ACS | −0.2252 [−0.2354, −0.2140] | −0.0889 [−0.0926, −0.0849] | +0.2192 [+0.2144, +0.2239] | +17.30 [+16.49, +18.07] | +0.0077 [+0.0002, +0.0145] |

M is better than K/D alone and ACS alone on log loss, Brier score, ROC-AUC and accuracy. Its ECE
is not better than either.

#### What was chosen, and over what

Chosen on the first 249 series of 2025 in order of play (13,353 rounds, 6,340 player rows), by
lowest log loss, before any 2026 row was loaded. The second 249 series fitted the temperatures.
The record is [`ml/selection.json`](../ml/selection.json).

Round candidates, validation log loss by training scope (the prior scores 0.69315):

| Kind | Economy | 2021–2024 | 2023–2024 |
|---|---|---:|---:|
| XGBoost depth 5 | economy model + fallback | **0.63299** | 0.63311 |
| XGBoost depth 5 | one model, missing economy as NaN | 0.63685 | 0.63793 |
| XGBoost depth 5 | no economy | 0.64710 | 0.64649 |
| XGBoost depth 3 | economy model + fallback | 0.63584 | 0.63423 |
| XGBoost depth 3 | one model, missing economy as NaN | 0.63980 | 0.63901 |
| XGBoost depth 3 | no economy | 0.65520 | 0.65179 |
| Logistic regression | economy model + fallback | 0.64524 | 0.64359 |
| Logistic regression | one model, missing economy as NaN | 0.64562 | 0.64426 |
| Logistic regression | no economy | 0.67355 | 0.67229 |

- **Economy helps every kind of model.** The best model without it scores 0.64649.
- **Two models beat one.** For depth 5 on 2021–2024, the two ways score alike on the 9,759
  selection rounds with economy (0.62631 and 0.62659). On the 3,594 without, the one model that
  was shown missing economy scores 0.66471 and the model that never had economy scores 0.65112.
- **The training scope barely matters for the round model.** 0.63299 against 0.63311. The first
  and second candidates differ by 0.00012, and no interval was computed for it.

Player candidates, validation log loss (the prior scores 0.69315):

| Recipe | 2021–2024 | 2023–2024 |
|---|---:|---:|
| `xgboost` | 0.41480 | **0.41198** |
| `logistic` | 0.42739 | 0.41617 |
| `no_openings` | 0.43272 | 0.42159 |
| `conservative` | 0.43328 | 0.42310 |
| `kd_only` | 0.52931 | 0.52708 |
| `acs_context` | 0.64439 | 0.64346 |
| `acs_only` | 0.64741 | 0.64654 |
| `adr_only` | 0.65651 | 0.65625 |
| `diagnostic_controls_plus_player` (never selectable) | 0.13951 | 0.13971 |
| `diagnostic_controls_only` (never selectable) | 0.14538 | 0.14528 |

Every selectable recipe did better on 2025 when trained on 2023–2024 only. The two diagnostic
recipes see the other nine players' scoreboards, which nearly determine who won; they show that
and are never selected.

What the test season says about those choices, without having been used for them: the selected
round candidate also has the lowest uncalibrated test log loss of the 19 (0.62921; next
0.62987). For the player model the other scope would have scored slightly better on 2026
(`xgboost__2021-2024` 0.42360 against 0.42421, uncalibrated, no interval).

#### The first-listed team

| Split | Seasons | Series | Maps | Rounds | Rounds with economy | Team 1 wins the round | Team 1 wins the map |
|---|---|---:|---:|---:|---:|---:|---:|
| Train | 2021–2024 | 11,637 | 24,526 | 498,905 | 384,023 | 52.91% | 57.68% |
| Validation | 2025 | 498 | 1,267 | 26,784 | 20,677 | 50.70% | 51.07% |
| Test | 2026 | 622 | 1,587 | 33,697 | 25,293 | 49.56% | 47.76% |

By season, Team 1 wins 53.05% of rounds in 2021, 53.15% in 2022, 50.71% in 2023, 51.09% in 2024,
50.70% in 2025 and 49.56% in 2026 (`scripts/first_listed_team.py`).

The excess sits in the qualifier brackets of 2021–2022:
- In 2021–2022, stages or tournaments named "qualifier" hold 15,343 maps. Team 1 wins 59.93% of
  them and 53.87% of their rounds. In the other 7,252 maps of those seasons it wins 54.54% and
  51.51%.
- In 2023–2026 only 203 maps are in such stages. Team 1 wins 50.07% of the other 4,582 maps.
- By round name, Team 1 wins 69.41% of the 2,416 "Round of 128" maps and 62.31% of the 2,672
  "Round of 64" maps.

That is what a bracket that lists the higher seed first would produce. The dataset does not say
how the source orders the two teams: NOT FOUND. The round model cannot use the order either
way, since it sees every round from both sides.

#### Rows that used a fallback

Round model:

| Split | Rounds | Predicted by the fallback (no economy) | On a map the model never saw |
|---|---:|---:|---:|
| Train | 498,905 | 114,882 | 0 |
| Validation | 26,784 | 6,107 | 1,494 (Corrode) |
| Test | 33,697 | 8,404 | 2,992 (Corrode 946, Summit 2,046) |

An unseen map contributes nothing: all its one-hot columns are zero. On the test rounds of
Corrode and Summit the log loss is 0.6409 and 0.6263; the eleven known maps range from 0.6173 to
0.6369.

Player model (inputs: per-round rates of kills, deaths, assists, first kills and first deaths,
ADR, headshot share, clutch rate, objective rate, agent, map, map length):

| Split | Rows | A model input missing | ADR | First kills | First deaths | Headshot % | Clutch and objective rates | Agent never seen | Map never seen | Either |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Train | 245,260 | 56,482 | 2,180 | 2,130 | 2,180 | 2,186 | 56,480 | 0 | 0 | 0 |
| Validation | 12,670 | 2,690 | 930 | 920 | 919 | 900 | 2,690 | 1,483 | 700 | 2,111 |
| Test | 15,870 | 3,740 | 480 | 400 | 400 | 420 | 3,740 | 1,397 | 1,400 | 2,641 |

- **A missing input stays missing.** XGBoost is given NaN and learned where to send it. The
  record lists the inputs in `missing_inputs`. In its explanation the effect of an absent input
  is under `missingindicator_<input>`, never under the input's own name.
- **A missing component is left out of the index.** The six-component index of 56,480 training,
  2,690 validation and 3,740 test rows is the mean of the components the row has. The record
  names the others in `missing_components` and has no entry for them in `components`.
- **Unseen agents in 2026:** waylay (756 rows), vyse (365), tejo (179), veto (94), miks (3).
  **Unseen maps:** Summit (950) and Corrode (450). "Unseen" means absent from 2023–2024, the
  seasons the selected player model was trained on. The record lists them in
  `unseen_categories`.
- **Peer reference level** (fitted on all of 2021–2024): test rows compared within the same
  agent and map 11,060, within the agent 3,337, with everyone 1,473. Validation: 8,895, 1,916
  and 1,859. Train: 244,007, 1,152 and 101.
- Test log loss on rows with a missing input is 0.4149 (3,740 rows), and 0.4255 on complete rows
  (12,130). On the unseen agents it runs from 0.3483 (tejo) to 0.4861 (waylay), leaving out
  the three rows of miks. On Summit it is 0.4462 and on Corrode 0.4322. No intervals.

#### Time, memory and size

| Step | Wall time | Peak memory (resident) |
|---|---:|---:|
| `python -m ml.train --development` (40 candidates, no 2026 row) | 38.0 s | 1,530,150,912 bytes |
| `python -m ml.train` (selection again, 2026, 273,800 explanations) | 71.1 s | 1,284,734,976 bytes |
| `python -m ml.evaluate` (1,000 resamples × 4 populations) | 77.6 s | 1,413,136,384 bytes |
| Import the build into an empty PostgreSQL 17 | 51.5 s | 1,011,564,544 bytes |
| Import the model version | 98.8 s | 1,235,943,424 bytes |
| Import the model version again (3 times) | 7.3 s, 2.3 s, 1.8 s | not measured |

Importing the version again changed nothing: the four model tables kept their row counts and
content hashes, the insert, update and delete counters of every table stayed the same, and the
database stayed at 876,132,019 bytes.

| Table | Rows | Total | Heap | Indexes | Per row |
|---|---:|---:|---:|---:|---:|
| `impact_predictions` | 273,800 | 495,353,856 (472 MB) | 447,684,608 | 47,529,984 | 1,809 bytes |
| `game_players` | 273,800 | 220,241,920 (210 MB) | 172,253,184 | 47,906,816 | 804 bytes |
| `round_predictions` | 559,386 | 70,230,016 (67 MB) | 33,701,888 | 36,495,360 | 126 bytes |
| `rounds` | 559,386 | 68,648,960 (65 MB) | 54,583,296 | 14,016,512 | 123 bytes |
| `games` | 27,380 | 5,578,752 | 3,407,872 | 2,129,920 | 204 bytes |
| `player_summaries` | 15,452 | 3,072,000 | 1,564,672 | 1,482,752 | 199 bytes |
| Whole database | | 876,132,019 (836 MB) | | | |

The database was 307,361,459 bytes (293 MB) with the build alone. The model adds 568,770,560
bytes, and `impact_predictions` is 87% of that.

Where the bytes of a prediction record go. The `detail` column is `json`, stored as text and not
compressed (a row is under PostgreSQL's 2 kB threshold). It averages 1,378 bytes of a 1,454-byte
row:

| Part of `detail` | Average bytes | Share |
|---|---:|---:|
| `explanation` (of which the eight `top` terms: 483) | 647 | 46.9% |
| `components` (5.5 entries on average) | 383 | 27.8% |
| Every other value | 89 | 6.5% |
| Key names and punctuation | 260 | 18.9% |

The precomputed player totals have 15,452 rows, one per player, and all of them equal a fresh
aggregation of the records. The two statements `GET /api/players` runs, executed directly in SQL
21 times each:

| Statement | Median | Fastest | Slowest | Plan |
|---|---:|---:|---:|---|
| Count | 1.637 ms | 1.501 ms | 1.927 ms | Sequential scan of the 15,452 summary rows, 191 buffers |
| Page of 20 | 0.069 ms | 0.064 ms | 0.093 ms | `ix_player_summaries_rank`, then `players_pkey`, 63 buffers |
| Count, aggregating every record instead | 130.5 ms | 129.2 ms | 187.7 ms | |
| Page of 20, aggregating every record instead | 163.9 ms | 155.5 ms | 249.9 ms | |

In M2 the same statements read 7,211 summary rows in 0.691 ms and a page in 0.034 ms.

### What `POST /api/analysis/round` must send

The endpoint is unchanged in this stage. This is the contract stage 3 builds on. It is stored in
the version directory as `round_request` in `feature-schema.json`, and in the bundle's schema.

One row, passed to `ml.models.inference.probabilities(bundle["round_model"], frame, True,
bundle["round_temperature"])`. The answer is P(Team 1 wins the round); swapping the teams gives
one minus it.

| Column | Type | Required | Notes |
|---|---|---|---|
| `Map` | string | yes | Trained on Abyss, Ascent, Bind, Breeze, Fracture, Haven, Icebox, Lotus, Pearl, Split and Sunset. Any other map is accepted and contributes nothing. |
| `RoundNumber` | integer ≥ 1 | yes | |
| `Team1_PreScore`, `Team2_PreScore` | integer ≥ 0 | yes | Rounds won before this one. |
| `ScoreDiff` | integer | yes | `Team1_PreScore − Team2_PreScore`. |
| `Team1_Side` | `attack` or `defend` | yes | Known in overtime too: teams swap every round from round 25, and round 25 is played on the sides of round 1. `unknown` is accepted and contributes nothing. |
| `Phase` | string | yes | `first_half` for rounds 1–12, `second_half` for 13–24, `overtime` after. |
| `PreviousWin` | 0, 0.5 or 1 | yes | 1 if Team 1 won the previous round of the map, 0 if it lost it, 0.5 on round 1. |
| `Team1_LoadoutValue`, `Team2_LoadoutValue` | number ≥ 0, credits | no | What each team bought for the round. Known once both have bought. |
| `Team1_RemainingCredits`, `Team2_RemainingCredits` | number ≥ 0, credits | no | What each team kept after buying. |

- **Send all four economy values or none.** With all four, the economy model answers. It
  computes `LoadoutDiff`, `RemainingCreditsDiff` and `BuyClassDiff` itself (buy level 0 under
  5,000 credits of loadout value, 1 from 5,000, 2 from 10,000, 3 from 20,000); values a caller
  sends under those names are overwritten.
- **Without economy, or with only some of the four,** the fallback answers: the same kind of
  model, trained on every 2021–2024 round, with no economy input. The probability is calibrated
  with the same temperature and is less sharp (test log loss 0.6483 against 0.6223).
- **Never send 0 for a value that is not known.** Zero is a real loadout value. Leave the column
  out or send null.
- **`Patch` and season are not inputs.** A `Patch` column is ignored.
- **What the endpoint sends today** (`Map`, `Patch`, `RoundNumber`, both pre-scores,
  `ScoreDiff`, `Team1_Side`, `Phase`, `PreviousWin`, no economy) still returns a prediction, from
  the fallback. It forces `Team1_Side` to `unknown` in overtime, which this model does not need,
  and it reports `economy_used: false`, which stays true only until it sends economy.
- **One imprecision in the stored copy.** Its `known_values` for `Map` lists the 13 maps of the
  build, as the API's validator does. Corrode and Summit are among them and the model was not
  trained on either. The table above is exact.

### Setup

| Item | Value |
|---|---|
| Commands | `python -I -m ml.train --development`, then `python -I -m ml.train`, then `python -I -m ml.evaluate --version v1-4755c6c4a49d` |
| Code | Development run at `e69ac49`. Selection record committed as `495e163`. Training run that read 2026 and the evaluation: `495e163`. Clean tree each time, recorded by the scripts |
| Runs | Development 2026-12-08 08:57:39 UTC; training 08:59:30 UTC; evaluation 09:01:01 UTC |
| Machine | Apple M2, 8 GB RAM, macOS 27.0, Python 3.12.11 |
| Packages | numpy 2.2.6, pandas 2.3.3, scikit-learn 1.7.2, xgboost 3.0.5, shap 0.49.1, joblib 1.5.2, scipy 1.18.1 |
| Data | `data/normalized`, build revision `f79f87ff5c3415492c73e7560953cf3bf18aebc746e5f7ac6ba10fdd725ede72`, read through `vct_build.load`, which checks every file's hash |
| Database | None for training and evaluation. Sizes and query times: PostgreSQL 17.11 in a throwaway `postgres:17` container (`shared_buffers` 128 MB, 256 MB of shared memory, port 55432), removed with its volume afterwards |
| Outputs | [`vct-model-evaluation.json`](vct-model-evaluation.json), [`figures/vct-round-calibration.png`](figures/vct-round-calibration.png), [`ml/selection.json`](../ml/selection.json). The version directory `ml/artifacts/v1-4755c6c4a49d` is not in Git |

### Method

- **Split.** By the split stored on each series: 2021–2024 train, 2025 validation, 2026 test.
- **Order.** The series sequence of stage 2 replaces the date everywhere. It decides which half
  of 2025 a series falls in, and `ml/features/history.py` follows it.
- **Candidates.** Declared in [`ml/candidates.py`](../ml/candidates.py): 19 for the round model
  and 21 for the player model. Nothing was added or dropped after a result.
- **Selection.** Lowest log loss on the first 249 series of 2025. One temperature per model on
  the other 249 series: 1.1450 for the round model (validation log loss 0.63215 before, 0.63123
  after) and 0.9047 for the player model (0.42161 before, 0.42048 after).
- **The test season was read by one training run.** `--development` drops 2026 rows when it
  loads, before any feature is built. The second step repeats the selection the same way,
  compares it with the committed record, and loads 2026 only if they agree. No bug was found
  afterwards and nothing was run again. The served model is the evaluated model: nothing is
  refitted on more seasons.
- **Economy inputs.** Both teams' loadout value and remaining credits, their two differences,
  and the buy-class difference recomputed from loadout value. All are buy-phase values (stage 2
  audit). A round without them has NaN, never zero.
- **B0** predicts 0.5. Every round is trained from both teams' side, so the training prior is
  exactly 0.5.
- **B1** is a logistic regression on the buy-class difference alone, fitted on the 384,023
  training rounds with economy, from both sides. Its coefficient is 0.7937 log-odds per level.
  Its temperature (1.1547) is fitted on the validation rounds with economy. It predicts 0.5 on a
  round without economy.
- **B2** is the declared candidate `logistic__economy_routed__2021-2024`: logistic regression
  with M's inputs, M's training scope and M's two-model treatment of missing economy.
  Temperature 1.1836. Uncalibrated, it reproduces the test log loss frozen in the version
  directory, 0.6429848949.
- **M** is loaded from its checksummed bundle. Its recomputed test log loss equals the frozen
  one, 0.6287995211, and the script fails if it does not.
- **Player baselines.** The declared `kd_only` and `acs_only` candidates of M's scope, each with
  its own temperature (0.9798 and 0.9456).
- **Metrics and intervals.** As in M3: log loss, Brier score, ROC-AUC, accuracy at 0.5, ECE over
  10 equal-width bins; 1,000 resamples of whole series, every model scored on the same draw.
- **Swap symmetry.** The largest |p + p(swapped) − 1| over 1,000 test rounds is 2.2e-16.

**Mean |SHAP| of the economy model** on the 25,293 test rounds it predicts, one-hot columns
summed per input:

| Input | Mean \|SHAP\| |
|---|---:|
| LoadoutDiff | 0.5555 |
| ScoreDiff | 0.0984 |
| Team1_LoadoutValue | 0.0954 |
| Team2_LoadoutValue | 0.0951 |
| Team1_Side | 0.0472 |

`BuyClassDiff` follows at 0.0206 and `PreviousWin` at 0.0111. In M3, without economy,
`PreviousWin` led at 0.4228.

### Not working until stage 3

- **Nothing is activated.** `current.json` was not changed. To serve this version:
  `python -m scripts.import_data --version v1-4755c6c4a49d --activate` into a database that holds
  the build.
- **Records leave out missing components.** `coach.py` does arithmetic on
  `components[c]["z"]` and `peer_ranges.py` reads `components[c]["value"]` for all six. 62,910
  records lack Objectives and Clutches, and some lack Damage or Openings.
- **`ImpactOut` drops the new keys.** `missing_inputs`, `unseen_categories` and
  `missing_components` are in every record and not in the response schema.
- **Player totals can be NULL.** 6 players have no average combat score and 11 no ADR;
  `PlayerOut` requires numbers. `scripts/explain_players.py --compare-live` stops on them with a
  `TypeError`.
- **The round endpoint** sends no economy, forces an unknown side in overtime and reports
  `economy_used: false`.
- **Not ported, by decision:** `ml/player_research.py`, `ml/improve.py` and the `peer_intervals`,
  `refine_peer_benchmarks`, `optimize_player`, `research_report`, `explain_players`,
  `check_holdout` and `verify_*` scripts. They still import. `ml/improve.py` calls `TeamHistory`
  with dated games, which now needs a sequence, and the `verify_*` scripts recompute old numbers
  with feature lists that no longer hold `Patch`.
- **Tests.** The three stage 3 expected failures are unchanged. The 20 `dataset`-marked tests in
  `backend/tests/test_api.py` still expect the old data.

### Limits

- **One season, read once.** 622 series of 2026. The intervals cover which series were drawn,
  not another season.
- **2025 was looked at many times.** It chose the candidates, the economy treatment and the
  scopes, and its second half fitted the temperatures. Validation numbers are optimistic;
  the test numbers are the ones to quote.
- **The candidate list was written before the first training run but committed after it.**
  Development runs on 2021–2025 happened while the code was still uncommitted. The list's hash in
  the first scratch record equals the committed one (`86609a97cbce`), and that scratch record is
  not in Git, so only the commit order from `1e7ea9b` on can be checked from history.
- **The first two round candidates are 0.00012 apart on validation,** with no interval. The
  choice between the two scopes is close to a coin flip for the round model, and for the player
  model the scope chosen on 2025 was not the better one on 2026.
- **Rounds with economy are not a random sample** (stage 2): they lean to 2022 and away from
  overtime. The first result table describes those rounds only.
- **Overtime.** The model has the side in overtime now and still does not beat 0.5 there.
- **The player model looks at the finished map.** Its probability is an association with having
  won, not a forecast and not a causal contribution.
- **A score from fewer than six components is ranked among scores from all six.** The record
  says which components are missing; the percentile does not adjust for it.
- **Unseen agents and maps get no special estimate.** They are scored as "no agent in
  particular". The counts above say how often; the per-agent numbers have no intervals.
- **The order of play inside a season is inferred** (stage 2). It decides the two halves of
  2025 but not the train, validation and test seasons.
- **Slices, the per-agent numbers and the SHAP ranking have no intervals.** SHAP describes the
  economy model from Team 1's side, before the symmetric average and the temperature.
- **Size.** The database is 836 MB with one model version. A second version adds about 542 MB.
- **Timings are single runs** on a laptop, except the two listing statements (21 runs).

### Reproduce

```bash
git checkout 495e163
# data/normalized must hold build f79f87ff5c34 (stage 2: python -I -m scripts.build_vct ...)
python -I -m ml.train --development --selection /tmp/selection.json   # loads no 2026 row
python -I -m ml.train            # checks ml/selection.json, then reads 2026: v1-4755c6c4a49d
python -I -m ml.evaluate --version v1-4755c6c4a49d
python -I -m scripts.first_listed_team data/normalized
pytest -q -m 'not dataset'
pytest -q -m dataset ml/tests/test_integrity.py   # needs the build and the version

# Sizes and query times, in a throwaway PostgreSQL 17:
alembic upgrade head
python -I -m scripts.import_data --observations data/normalized
python -I -m scripts.import_data --version v1-4755c6c4a49d     # no --activate
```

The version ID hashes the build revision, the training code, `requirements.lock` and the bytes
of `ml/selection.json`. A development run writes a new record with its own time and commit, so
write it elsewhere when the aim is to get the same ID. At a commit whose training code and
record are unchanged, `python -m ml.train` finds the version directory and only verifies it
(9.8 s), without loading a 2026 row.

### What changed and why

**Problem.** The old models were trained on a dataset that ends in January 2022 and could not be
imported next to the VCT build. The old round model had no economy input and lost to a
one-input economy baseline (M3). Evaluating a new model honestly needed a season nobody had
tuned on, and a way to show afterwards that nobody had.

**What was added.**
- [`ml/preprocessing/dataset.py`](../ml/preprocessing/dataset.py): frames from the build, with a
  switch that keeps the test season out.
- [`ml/features/build.py`](../ml/features/build.py): economy inputs, no patch, rates that stay
  missing. [`ml/models/round.py`](../ml/models/round.py): one object that answers for every
  round. [`ml/models/context.py`](../ml/models/context.py): a peer index that leaves out what a
  row does not have.
- [`ml/candidates.py`](../ml/candidates.py) and a two-step [`ml/train.py`](../ml/train.py);
  [`ml/selection.json`](../ml/selection.json).
- [`ml/evaluate.py`](../ml/evaluate.py) for a named version, with separate tables for rounds
  with and without economy.
- [`scripts/first_listed_team.py`](../scripts/first_listed_team.py).
- 44 tests, and the train-to-import test no longer expected to fail. The fast suite is 365
  passed and 3 expected failures, on SQLite and on PostgreSQL 17. The 7 `dataset`-marked tests in
  `ml/tests/test_integrity.py` were moved to the new build and pass on it.

**Decisions and alternatives.**
- **Selection is a committed file, checked by the run that reads the test season.**
  - A convention ("do not look at 2026") cannot be verified later. A record committed first can:
    `495e163` holds the choices, and the training run recorded `495e163` as its commit.
  - The second step does not trust the record blindly. It repeats the selection without 2026 and
    stops if a selected candidate, a temperature or any candidate's validation log loss differs.
  - The alternative was one command that selects and scores in a single pass, as before. It
    gives the same numbers and no evidence of the order.
- **An economy model plus a fallback, not one model with missing values.**
  - Both were declared and compared on 2025. With economy they score alike; without it the
    single model is worse (0.66471 against 0.65112 for depth 5).
  - A round without economy is not a round with unusual economy. It comes from maps whose
    economy the source did not record, and a tree that learned "missing goes left" on a quarter
    of its rows learned something about those maps, not about the round.
  - The cost is two estimators in the bundle and a rule for partial input: some of the four
    values is treated as none.
- **NaN, never zero or a median, for a tree model.** Zero is a real loadout value. A median
  would give a made-up buy to 114,882 training rounds. Logistic candidates cannot take NaN, so
  they get the training median and a column that says the value was missing.
- **Unseen agents and maps contribute nothing.** The one-hot encoder ignores them. Mapping a new
  agent to its role, or to the most similar known agent, would need knowledge the dataset does
  not have, and would be a guess presented as data.
- **Missing inputs are marked in the record, and missing components are left out of it.** A
  component filled with the peer mean would read as "average" for a player nobody measured.
- **Two training scopes, chosen on 2025.** 2021–2022 are mostly qualifier brackets (15,343 of
  22,595 maps), and from 2023 on almost none are (203 of 4,785). For the round model the scope
  did not matter; for the player model the recent seasons did better on 2025.
- **The peer context uses all of 2021–2024,** whatever scope the player model chose. It is a
  reference population, not a fitted predictor, and more rows mean fewer global fallbacks.
- **B1 predicts 0.5 without economy** rather than being dropped from the all-rounds table. A
  model that cannot answer has to answer something, and 0.5 is what it knows.
- **Records are rounded to six decimals.** A line of the prediction file averages 1,379 bytes,
  against 1,634 in the old version, with three more keys in it.
- **`Patch` is dropped and the season is not put in its place.** The test season would be a
  category the model never saw.

**Failure modes.**
- **The record and a fresh selection disagree** (new data, changed code, another library
  version): the training run stops before loading 2026 and says which number differs.
- **The record is edited by hand to pick another candidate:** same stop. A new record is also a
  new version ID.
- **The data changes under the model:** the manifest names the build revision, and the importer
  and `ml.evaluate` refuse another build.
- **A caller sends zero for unknown economy:** the economy model answers as if both teams bought
  nothing. The contract forbids it; nothing in the model can detect it.
- **A new map or agent arrives:** predictions continue, less informed, and the counts in
  `metrics.json` rise. Summit and Corrode already make up 2,992 of 33,697 test rounds.
- **A season without any economy:** every round goes to the fallback, and the model is the
  no-economy model (test log loss 0.6483 on such rounds).
- **A resample with one outcome only:** ROC-AUC is undefined there; the script counts those
  resamples instead of failing. There were none in this evaluation.

**Interview questions you should be able to answer**

1. *Your model now beats the economy baseline. How do you know that is not tuning on the test
   season?*
   - Every choice was made on 2025: the candidate, the way missing economy is handled, the
     training scope and the temperature. The development command drops 2026 rows when it loads.
   - The choices were committed as a file before the run that reads 2026, and that run refuses
     to continue unless it reproduces them. The commit order is in the history.
   - It was run once. The margin is small and stated with its interval: 0.0122 log loss, 0.0103
     to 0.0141, on rounds where both models know the buy.
   - What it does not show: another season, or rounds without economy, where the baseline has
     nothing to look at.
2. *A quarter of the rounds have no economy. Why two models instead of one that handles missing
   values?*
   - Both designs were declared in advance and compared on validation. On rounds with economy
     they are equal. On rounds without, the single model is clearly worse.
   - Missing economy is a property of the map's source, not of the round. A model trained with
     it mixes two populations in one set of trees.
   - The fallback is exactly the no-economy candidate, so its behaviour is known on its own:
     0.6483 on the test rounds without economy.
   - The price is a routing rule. A request with some of the four values is treated as having
     none, and the response should say which model answered.
3. *The 2026 season has agents and maps the model never saw. What happens to those rows?*
   - Their one-hot columns are all zero, so the model answers from the other inputs. Nothing is
     substituted.
   - They are counted: 2,992 test rounds on two new maps, and 2,641 player rows with a new agent
     or map. The record of each such row lists what was unseen.
   - On those slices the numbers are close to the rest (round log loss 0.6409 and 0.6263 against
     0.6288 overall), but they have no intervals, and one new agent (waylay, 756 rows) is the
     worst player slice at 0.4861.
   - The peer index falls back from agent and map to agent, then to everyone, and the record
     says which level was used.
