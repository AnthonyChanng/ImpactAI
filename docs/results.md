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
