# Results log

[Back to the project](../README.md) · [Development guide](development.md)

Each entry comes from a script committed to this repo. It records the exact command, the git SHA,
the date, the hardware, and the database. PostgreSQL is the source of truth for performance
numbers; any SQLite number is labeled as SQLite.

Entries are in the order the work was done. The first three (M1 to M3) were measured on the
project's previous dataset of 13,228 maps and are kept as the record of that work. The entries
whose titles start with "Rebuild" describe the current data, the VCT seasons 2021 to 2026. The
last two entries, "Deployment preparation" and "Deployed", are about hosting: they measure the
API and train nothing.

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
- A usage section in [`development.md`](development.md#api-latency-and-footprint).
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

## Rebuild stage 3a: the API on the VCT build and the new model, measured again (2026-12-08)

**These are a new baseline, not a before and after.** The data, the model and the way the API
was run all differ from M1 and M2, so no number here should be set against a number there. The
differences are listed under [Setup](#setup-5). The frontend is not part of this stage: see
[What the frontend must change](#what-the-frontend-must-change).

### Result

Every endpoint of `backend/app/main.py` answers from a PostgreSQL database that holds build
`f79f87ff5c34` with `v1-4755c6c4a49d` active. `/ready` is 200. The three tests that were
expected to fail until this stage pass, and nothing is expected to fail any more.

#### Latency

Native uvicorn, one worker, PostgreSQL 17.11. Per endpoint and concurrency: 20 warmup requests,
then 500 timed. Three runs; each value is the median of the three, with the fastest and slowest
run in parentheses. All columns, p95 included, are in
[perf/stage3a_benchmark.md](perf/stage3a_benchmark.md).

| Endpoint | p50 ms, 1 client | p99 ms, 1 client | p50 ms, 8 clients | p99 ms, 8 clients | req/s, 8 clients | errors |
|---|---:|---:|---:|---:|---:|---:|
| GET /api/overview (cached) | 1.9 (1.8–1.9) | 3.4 (2.9–3.9) | 7.3 (7.1–7.3) | 19.7 (17.9–33.9) | 1004 (999–1014) | 0 / 3000 |
| GET /api/matches | 4.2 (4.2–4.2) | 6.2 (6.1–7.5) | 11.6 (11.6–11.7) | 23.8 (21.1–74.8) | 655 (609–663) | 0 / 3000 |
| GET /api/matches?season=2021&tournament=challengers | 15.9 (15.9–16.1) | 19.7 (18.8–19.9) | 24.2 (23.9–24.8) | 36.0 (34.3–101.1) | 321 (301–326) | 0 / 3000 |
| GET /api/tournaments | 21.3 (21.3–21.6) | 25.0 (24.6–29.0) | 32.3 (31.9–32.5) | 76.6 (67.4–87.3) | 232 (231–234) | 0 / 3000 |
| GET /api/matches/207219 | 2.1 (2.1–2.2) | 3.4 (3.3–4.5) | 8.2 (8.0–8.3) | 18.5 (18.0–18.6) | 905 (888–951) | 0 / 3000 |
| GET /api/matches/207219/players | 4.8 (4.8–4.9) | 7.7 (7.2–7.8) | 18.2 (18.1–18.3) | 56.2 (50.7–73.9) | 394 (391–409) | 0 / 3000 |
| GET /api/matches/207219/rounds | 3.8 (3.7–3.8) | 6.1 (5.9–10.9) | 15.4 (15.2–15.9) | 46.4 (45.5–74.3) | 490 (452–499) | 0 / 3000 |
| GET /api/players | 4.1 (3.8–4.2) | 6.1 (5.8–6.4) | 11.6 (11.4–11.6) | 21.9 (19.9–41.2) | 658 (640–675) | 0 / 3000 |
| GET /api/players?season=2021 | 3.9 (3.8–4.4) | 6.3 (5.8–12.5) | 11.7 (11.6–11.7) | 22.0 (20.6–23.8) | 660 (649–677) | 0 / 3000 |
| GET /api/players?season=2026 | 3.1 (3.1–3.2) | 5.0 (4.9–5.1) | 11.7 (11.7–11.8) | 21.1 (20.3–22.2) | 658 (657–659) | 0 / 3000 |
| GET /api/players/9801 | 6.2 (5.8–6.2) | 8.3 (7.7–8.4) | 14.9 (14.8–15.0) | 23.9 (23.7–24.0) | 525 (524–527) | 0 / 3000 |
| GET /api/players/9801/matches | 11.7 (11.3–12.1) | 15.8 (15.7–21.5) | 30.1 (30.1–30.3) | 67.9 (65.3–68.6) | 243 (242–245) | 0 / 3000 |
| GET /api/players/9801/impact | 7.8 (7.7–7.9) | 11.1 (10.3–15.7) | 14.9 (14.9–15.0) | 75.9 (27.3–78.3) | 488 (478–519) | 0 / 3000 |
| GET /api/players/9801/trends | 8.2 (8.1–8.2) | 11.0 (10.9–11.5) | 20.9 (20.3–22.5) | 55.0 (50.1–63.7) | 354 (328–374) | 0 / 3000 |
| GET /api/players/1139/peer-ranges | 3.4 (3.3–3.4) | 5.8 (5.3–6.4) | 11.2 (11.1–11.4) | 22.2 (20.4–48.3) | 685 (649–690) | 0 / 3000 |
| GET /api/players/41694 | 4.0 (4.0–4.1) | 6.3 (6.0–8.1) | 14.7 (14.6–16.3) | 25.5 (24.3–32.6) | 521 (468–537) | 0 / 3000 |
| GET /api/agents | 2.1 (2.1–2.2) | 4.3 (2.7–4.8) | 9.6 (9.5–9.9) | 56.0 (46.8–64.8) | 718 (668–730) | 0 / 3000 |
| GET /api/models | 1.9 (1.8–1.9) | 2.6 (2.1–3.5) | 6.9 (6.9–7.0) | 15.3 (15.2–16.7) | 1101 (1085–1109) | 0 / 3000 |
| GET /api/models/metrics | 2.2 (2.2–2.2) | 2.8 (2.7–2.9) | 10.4 (10.4–10.5) | 17.8 (16.8–18.1) | 750 (743–752) | 0 / 3000 |
| GET /api/analysis/global-features | 1.9 (1.8–1.9) | 2.4 (2.2–2.7) | 6.9 (6.9–7.0) | 15.0 (14.6–15.9) | 1096 (1085–1111) | 0 / 3000 |
| POST /api/analysis/round | 8.4 (8.4–8.4) | 11.5 (10.2–20.1) | 59.9 (59.8–60.0) | 103.3 (87.6–110.6) | 131 (130–131) | 0 / 3000 |
| POST /api/analysis/round (with economy) | 8.3 (8.2–8.4) | 12.9 (9.8–12.9) | 58.5 (58.0–59.4) | 97.3 (81.2–103.0) | 134 (131–136) | 0 / 3000 |
| POST /api/analysis/coach | 9.3 (8.8–9.5) | 13.3 (12.8–15.8) | 24.1 (24.0–24.2) | 58.9 (58.1–58.9) | 312 (309–315) | 0 / 3000 |

- **`GET /api/players` still meets M2's target** of p99 under 50 ms at concurrency 8, on twice
  the data: 21.9 ms, and 41.2 ms in the slowest of the three runs. p50 is 11.6 ms.
- **The season listings cost the same as the all-time one.** Season 2021 (11,051 players, the
  largest) and season 2026 (385) both have p50 11.7 ms and p99 under 24 ms at concurrency 8 in
  every run.
- **No request failed:** 0 of 69,000 timed requests.
- **One endpoint is over 50 ms at p50:** `POST /api/analysis/round` at concurrency 8, 59.9 ms
  without economy and 58.5 ms with it. It runs no query. One request takes 8.4 ms alone, and
  throughput is 117 requests per second with one client and 131 with eight, so the eight
  clients are queueing for one worker's CPU.
- **Several p99 values at concurrency 8 are above 50 ms with wide ranges** (tournaments 76.6,
  a player's impact 75.9 with a range of 27.3 to 78.3). Three runs do not pin a p99 down; see
  Limits.

`bench/endpoints.toml` now names every `/api` endpoint, 23 entries where M1 had 13. Each ID was
chosen by a rule stated in the file, from the imported build:

| ID | Rule |
|---|---|
| Game 207219 | The map with the most rounds: Ascent, 48 rounds, 25–23, VCT 2025: EMEA Stage 1. Its 24 regulation rounds have economy and its 24 overtime rounds do not |
| Player 9801 | The longest history: 572 maps |
| Player 41694 | A typical history: 5 maps, the median. Of the players with 5 maps, the one whose latest map is the most recent |
| Player 1139 | Played game 207219 and, of its ten players, has the most earlier maps on the same agent (87), so the coaching report reads a full nine-map history |
| Season 2021 | The season with the most players (11,051) |
| Season 2026 | The latest season (385 players) |

#### Startup and memory

The API process, native on macOS (arm64), from `python -m scripts.api_footprint`:

| Moment | Physical footprint | Resident memory |
|---|---:|---:|
| `/ready` first answers 200, **5.08 s** after the process starts | 197,788,632 bytes (188.6 MiB) | 245,809,152 (234.4 MiB) |
| 2 seconds later | 197,772,248 (188.6 MiB) | 222,920,704 (212.6 MiB) |
| After the first request to each of the 25 endpoints, and 20 more to each | 196,051,952 (187.0 MiB) | 223,936,512 (213.6 MiB) |
| After the first benchmark run (23,000 timed requests) | 200,295,792 (191.0 MiB) | 174,538,752 (166.5 MiB) |
| After the third | 201,672,096 (192.3 MiB) | 174,014,464 (166.0 MiB) |
| Highest footprint the process ever had | 201,672,096 (192.3 MiB) | |

- **No single endpoint moves it.** After each first request the footprint stayed between 184.3
  and 188.7 MiB; the table is in
  [`bench/results/footprint-2026-12-08T103521Z-4e38a5b62c90.json`](../bench/results/footprint-2026-12-08T103521Z-4e38a5b62c90.json).
- **Resident memory is not the number to size a host by here.** The laptop was short of memory
  (about 9.8 GB of swap in use), and macOS compresses idle pages. Seconds after the third run
  the process's resident memory read 24,657,920 bytes (23.5 MiB) while its footprint was
  unchanged. The footprint counts compressed pages; it is the figure Activity Monitor shows.
- **Slow first requests after a start:** `GET /api/agents` 315 ms, `GET /api/overview` 154 ms,
  `GET /ready` 113 ms. The first two are then cached for 120 seconds.

**Does it fit a 512 MB host? Yes for the API process, no for the importer.**

A check I added to answer the question directly, which the brief did not ask for: the same
commit built from `backend/Dockerfile` and run as a Linux container with `--memory=512m
--memory-swap=512m` (a hard limit, no swap), against the same database.

| In the limited container | Value |
|---|---:|
| `/ready` 200 | after about 7 s (polled once a second) |
| Process peak resident memory (`VmHWM`) at ready | 262,164 kB (256.0 MiB) |
| After the 53 requests of the status sweep | 266,452 kB (260.2 MiB) |
| After one full benchmark run, 23,000 timed requests, 0 errors | 274,632 kB (268.2 MiB) |
| Anonymous memory after that run | 190,287,872 bytes (181.5 MiB) |
| Peak the memory controller recorded, page cache included | 336,723,968 bytes (321.1 MiB), reached at startup |
| Times the limit was hit; processes killed for memory | 0; 0 |

- The peak leaves 191 MiB under the limit, and part of that peak is page cache from reading
  the model file, which the kernel gives back under pressure.
- This is one worker, one model version loaded, no LLM provider, on arm64. A second worker was
  not measured; a second process of this size would not fit under the limit.
- **The importer needs more than twice the limit.** Importing the observations peaked at
  1,151,090,688 bytes of resident memory and importing the model version at 1,266,909,184.
  Their physical footprints peaked higher, at 1,904,511,280 and 2,730,707,752 bytes (the same
  two logs; added with the
  [deployment entry](#the-import-and-a-correction-to-the-importers-memory)). On a 512 MB host
  the import has to be run from another machine against the host's database.

#### Players by season

`GET /api/players?season=` reads `player_season_summaries`, one row per version, season and
player who played in that season, written by the importer in the transaction that writes the
predictions. Membership is exact: a player is listed for a season if and only if the row exists.

| Season | Players listed | Player records behind them | No ACS in the season | No ADR in the season |
|---:|---:|---:|---:|---:|
| 2021 | 11,051 | 139,440 | 5 | 5 |
| 2022 | 7,517 | 86,510 | 0 | 0 |
| 2023 | 284 | 8,300 | 0 | 4 |
| 2024 | 260 | 11,010 | 0 | 10 |
| 2025 | 313 | 12,670 | 0 | 6 |
| 2026 | 385 | 15,870 | 1 | 1 |
| All | 19,810 rows | 273,800 | 6 | 26 |

- `python -m scripts.explain_players --compare-live` compared every served row with a fresh
  aggregation of the 273,800 records, for all time and for each season: same rows, same order,
  largest difference 7.11e-14 in the average score and 0 in everything else, and no value NULL
  on one side only ([perf/stage3a_players.txt](perf/stage3a_players.txt)). It stopped with a
  `TypeError` on NULL averages before this stage.
- The table is 3,932,160 bytes. The two statements behind the largest season listing ran in
  1.684 ms (count) and 0.125 ms (page of 20), both on `ix_player_season_summaries_rank`
  ([perf/stage3a_players_season_2021.txt](perf/stage3a_players_season_2021.txt)).
- A season with an agent or map filter still aggregates live, as the all-time listing does.

#### Queries over 50 ms

| Query | Time | What was done |
|---|---:|---|
| `GET /api/agents`: every player record joined to its prediction and map, grouped by agent | 248.9 ms | **Fixed.** The answer is kept in process for 120 seconds per version and map, as the overview's already was. Median with one client: 160.8 ms before (one trial run), 2.2 ms after |
| `GET /api/overview`: rounds per season, 559,386 round rows joined to maps and series | 69.6 to 73.3 ms | **Not changed.** It runs at most once in 120 seconds. Counting per map first was slower (86.1 to 87.7 ms). Adding up `games.num_rounds` in the seasons query that already runs (19.0 ms) would avoid the join, but would report what the maps claim, not the round rows that are there |
| `GET /ready`: seven counts, the slowest 32.6 ms | 50.0 ms for the endpoint | **Not changed.** No single statement is over 50 ms, and a readiness check that reads a cache would not be checking |

Plans: [perf/stage3a_plans.txt](perf/stage3a_plans.txt). Everything else was under 22 ms at p50
with one client.

#### Import, repeated where the importer's output changed

The importer now writes one more table, so the stage 4 measurements of the model import, the
repeated import and the sizes were repeated. The observation import writes what it wrote
before and was timed again anyway. Training and evaluation were not repeated: nothing they
read or write changed.

| Step | This stage | Stage 4 |
|---|---:|---:|
| `alembic upgrade head` on an empty database | 1.26 s | not measured |
| Import the build | 45.8 s; peak resident 1,151,090,688 bytes | 51.5 s; 1,011,564,544 |
| Import the model version and activate it | 67.6 s and 95.8 s (two runs, two commits); peak resident 1,266,909,184 and 1,380,368,384 | 98.8 s; 1,235,943,424 |
| Import the model version again, three times | 5.95, 1.89, 1.87 s | 7.3, 2.3, 1.8 s |
| Import the build again, three times | 3.84, 3.50, 3.46 s | not measured |
| Database with the build alone | 307,369,651 bytes | 307,361,459 |
| Database with the model version | 880,088,755 bytes | 876,132,019 |
| `player_season_summaries` | 19,810 rows; 3,932,160 bytes | did not exist |
| `player_summaries` | 15,452 rows; 3,080,192 bytes | 3,072,000 |

- The two model import times are single runs on a machine short of memory; the code between
  them differs only in when `ANALYZE` runs. Read them as "one to two minutes".
- **Importing again changes nothing, after a fix.** The first measurement found the database
  8,192 bytes larger after every repeated import: the importer analyzed the two summary tables
  each time, and PostgreSQL wrote new statistics rows. It now analyzes only when it rebuilt
  them (`04ff171`). Six repeated imports then left every table's row count, content hash,
  write counters and size identical.
- The migration's backfill and the importer write the same rows: 0 of 19,810 differ, the
  largest difference in an average is 5.68e-14.
### What the frontend must change

Stage 3b is built from this list. It covers every endpoint: each request and response field
that was removed, added, renamed or became nullable, and each value whose meaning changed.
Anything not listed is unchanged. Types are JSON types; `number | null` means the key is always
present and may be null.

**Everywhere**

- No response holds a `date`, `event` or `patch`, and no request accepts one.
- `meta.coverage` is now `"VCT professional matches, seasons 2021–2026"` (was `"Historical
  professional esports, 2020–2022"`). Same key, same type.
- "Newest first" and "latest" mean the order of play (`map_sequence`), not a date.
- Errors keep their shape: `{error: {message, fields?}}`.

**The `game` object** (`GET /api/matches` items, `GET /api/matches/{game_id}`, and `game` inside
every performance)

| Field | Change | Type | Meaning |
|---|---|---|---|
| `date` | removed | | |
| `event` | removed | | Use `tournament_name`. |
| `patch` | removed | | Nothing replaces it. |
| `season` | added | integer | Year of the season, 2021 to 2026. |
| `tournament_id` | added | integer | For the `tournament_id` filter and `GET /api/tournaments`. |
| `tournament_name` | added | string | Such as "VCT 2025: EMEA Stage 1". |
| `stage` | added | string | Stage of the tournament, such as "Group Stage" or "Qualifier". |
| `round_name` | added | string | The series' round within the stage, such as "Week 5" or "Round of 256". |
| `map_number` | added | integer | Place of the map in its series: 1 for the first map played. |
| `series_sequence` | added | integer | Place of the series in the order of play, 1 for the first series of the dataset. Later series have higher numbers. |
| `map_sequence` | added | integer | Place of the map in the order of play, 1 for the first map of the dataset. Unique per map. |

Unchanged: `id`, `match_id`, `map`, `split`, `team1_name`, `team2_name`, `team1_score`,
`team2_score`, `num_rounds`, `outcome_reliable`.

**The `impact` object** (inside every performance)

| Field | Change | Type | Meaning |
|---|---|---|---|
| `components` | fewer keys possible | object | Holds only the components the map's scoreboard could give: any subset of Combat, Openings, Damage, Assists, Objectives, Clutches. Do not index a fixed list of six. |
| `missing_components` | added | string[] | The components left out of `components`. Empty when all six are present. |
| `missing_inputs` | added | string[] | Model inputs the scoreboard lacked, such as `ADR` or `ClutchRate`. |
| `unseen_categories` | added | string[] | Inputs whose value the model never saw in training: `Agent`, `Map` or both. |

Unchanged: `game_id`, `player_id`, `model_version`, `score`, `percentile`, `peer_count`,
`peer_level`, `exact_context_count`, `association_probability`, `explanation`.

**The performance object** (`GET /api/matches/{game_id}/players` items,
`GET /api/players/{player_id}/matches` items, `GET /api/players/{player_id}/impact`)

| Field | Change | Type |
|---|---|---|
| `acs` | became nullable | number \| null |
| `adr` | became nullable | number \| null |
| `first_kills` | became nullable | number \| null |
| `first_deaths` | became nullable | number \| null |
| `game` | see the `game` object | |
| `impact` | see the `impact` object | |

Unchanged: `player_id`, `player_name`, `agent`, `team_side`, `team`, `team_won`, `kills`,
`deaths`, `assists`, `hs_percent` (already nullable).

**`GET /api/overview`**

| Field | Change | Type | Meaning |
|---|---|---|---|
| `trends` | removed | | Was `[{month, games}]`. |
| `coverage_start`, `coverage_end` | removed | | Were date strings. |
| `seasons` | added | object[] | One per season, earliest first: `{season: integer, series: integer, maps: integer, rounds: integer, split: string}`. `split` is `train`, `validation` or `test` (`mixed` only if a season's series were ever in two splits; none is). |
| `first_season`, `last_season` | added | integer \| null | Null only when the database holds no series. |

Unchanged: `games`, `series`, `players`, `rounds`, `player_records`, `agents`, `distribution`,
`maps`, `round_model`, `player_model`, `warnings`. `round_model` and `player_model` are now
names such as `xgboost_depth5__economy_routed__2021-2024`.

**`GET /api/matches`**

| Parameter | Change | Type | Meaning |
|---|---|---|---|
| `event` | removed | | Answered with 422, not ignored. |
| `date_from`, `date_to` | removed | | Answered with 422, not ignored. |
| `season` | added | integer, 1–9999 | Maps of that season. |
| `tournament_id` | added | integer | Maps of that tournament. |
| `tournament` | added | string, at most 150 characters | Case-insensitive search of the tournament name. `%` and `_` are literal. Takes the place of `event`. |

Unchanged parameters: `page`, `page_size`, `map`, `agent`, `player`. Items are `game` objects,
newest first by `map_sequence`. `meta` keeps `total`, `page`, `page_size`.

**`GET /api/tournaments`** (new)

Optional parameter `season` (integer, 1–9999). `data` is a list of
`{id: integer, season: integer, name: string, series: integer, maps: integer}`, newest first by
each tournament's first series; `meta.total` is its length. Not paginated: 255 tournaments in all,
at most 142 in one season. Only tournaments with at least one map are listed.

**`GET /api/matches/{game_id}`**: a `game` object.

**`GET /api/matches/{game_id}/players`**: performance objects, as above.

**`GET /api/matches/{game_id}/rounds`**

| Field | Change | Type | Meaning |
|---|---|---|---|
| `team1_side` | no longer nullable | string | Always `attack` or `defend`, in overtime too. |
| `team1_loadout_value`, `team2_loadout_value` | added | integer \| null | Credits each team bought with. |
| `team1_remaining_credits`, `team2_remaining_credits` | added | integer \| null | Credits each team kept. |
| `team1_buy_class`, `team2_buy_class` | added | string \| null | `eco`, `semi-eco`, `semi-buy` or `full-buy`. |
| `meta.unknown_overtime_side` | removed | | |

A round has all six economy values or none. Null means the dataset has no economy for the
round; it must not be shown as 0. Unchanged: `number`, `team1_pre_score`, `team2_pre_score`,
`team1_won`, `win_type`, `probability`, `meta.split`, `meta.prediction_timing`.

**`GET /api/players`**

| Field | Change | Type | Meaning |
|---|---|---|---|
| `season` (parameter) | added | integer, 1–9999 | Only players who played in that season. `games`, `acs`, `adr`, `kills`, `deaths` and `score` are then totals and averages over that season's maps, and `meta.total` counts those players. |
| `acs`, `adr` | became nullable | number \| null | Null when none of the player's maps (in the season, if given) has the statistic. |
| `meta.season` | added | integer \| null | The season asked for. |

Unchanged: parameters `q`, `map`, `agent`, `page`, `page_size`; fields `id`, `name`, `games`,
`kills`, `deaths`, `score`. Without `season` the listing is all time, as before.

**`GET /api/players/{player_id}`**: `acs` and `adr` became `number | null`. All time; takes no
`season`. Unchanged: `id`, `name`, `games`, `kills`, `deaths`, `score`, `agents`,
`historical_team_ids`.

**`GET /api/players/{player_id}/matches`**: performance objects, newest first by
`map_sequence`. Parameters unchanged.

**`GET /api/players/{player_id}/impact`**: a performance object. Without `game_id` it is the
player's latest map in order of play.

**`GET /api/players/{player_id}/peer-ranges`**: shape unchanged. For this build every answer has
`available: false`, `components: {}` and a `reason`; the frontend should expect never to see
ranges until a research run exists for the build.

**`GET /api/players/{player_id}/trends`**

| Field | Change | Type | Meaning |
|---|---|---|---|
| `date` | removed | | |
| `map_sequence` | added | integer | Use as the x position; points come in ascending order. |
| `season` | added | integer | Label. |
| `tournament_id`, `tournament_name` | added | integer, string | Label. |
| `acs`, `adr` | became nullable | number \| null | |
| `meta.window` | value changed | string | `"latest 200 maps"` (was `"latest 200 games"`). |
| `meta.order` | added | string | `"order of play"`. |

Unchanged: `game_id`, `map`, `agent`, `score`.

**`GET /api/agents`**: `adr`, `fkpr` and `fdpr` became `number | null`. Unchanged: `name`,
`selections`, `score`, `min_score`, `max_score`, `distribution`, the `map` parameter. Answers
are at most 120 seconds old.

**`GET /api/models`**: the keys of `data` are unchanged (`version`, `round`, `player`,
`feature_schema`, `manifest`); their contents are the new version's.

| Field | Change |
|---|---|
| `feature_schema.round_features`, `feature_schema.player_primary_features` | No `Patch`. Round features now include the four economy inputs and three differences; player features include `HS_Percent`. |
| `feature_schema.source_revision`, `round_selected`, `round_model_inputs`, `round_request`, `player_selected`, `player_feature_sets` | added |
| `manifest.source_hashes` | removed |
| `manifest.source_revision`, `manifest.selection_record_sha256` | added |

`feature_schema.round_request` is the contract of `POST /api/analysis/round`.

**`GET /api/models/metrics`**: every key the old report had is still there, at the top level
and under `round` and `player`, with the same metric shape (`n`, `log_loss`, `brier`, `roc_auc`,
`accuracy`, `calibration`).

| Field | Change |
|---|---|
| `round.slices`, `player.slices` | No `Patch` group. Round groups: `Map`, `Team1_Side` (`attack`, `defend`; no `unknown`), `Phase`, `Economy`. Player groups: `Map`, `Agent`, `Inputs`. |
| `round.selected`, `player.selected`, and the keys of `validation_selection` and `test_predeclared_models_uncalibrated` | Names carry the economy treatment and training seasons, such as `xgboost_depth5__economy_routed__2021-2024`. 19 round and 21 player candidates (were 5 and 11). |
| `environment`, `source_revision`, `selection_record`, `splits` | added at the top level |
| `round.ranking`, `round.rows_by_split`, `round.validation_selection_with_economy`, `round.validation_selection_without_economy`, `player.ranking`, `player.rows_by_split` | added |

**`GET /api/analysis/global-features`**: keys unchanged (`selected_model`, `method`,
`xgboost_shap`, `sample_n`). The feature names are the new model's: 47 entries (were 59), none
for a patch.

**`POST /api/analysis/round`**

| Field | Change | Type | Meaning |
|---|---|---|---|
| `patch` (request) | removed | | Sending it is a 422: unknown fields are refused. |
| `team1_loadout_value`, `team2_loadout_value`, `team1_remaining_credits`, `team2_remaining_credits` (request) | added, optional | number ≥ 0, or null | Credits. Send all four or none. Some but not all is a 422 whose message names the missing ones. Never send 0 for an unknown value. |
| `team1_side` (request) | rule removed | `attack`, `defend` or `unknown` | A round after 24 no longer has to be `unknown`; send the real side. |
| `data.data_quality.economy_used` | meaning changed | boolean | True when the four values were sent and the model that reads them answered. Was always false. |
| `data.data_quality.economy_sent` | added | boolean | |
| `data.data_quality.map_in_training` | added | boolean \| null | False for a map of the dataset the model was not fitted on (Corrode, Summit). |
| `data.context` | changed | object | Echo of the request: no `patch`; the four economy fields, null when not sent. |

Unchanged: `map`, `round_number`, `team1_pre_score`, `team2_pre_score`, `previous_win` (0.5 in
round one, otherwise 0 or 1) in the request; `team1_probability`, `team2_probability`,
`data_quality.side_known`, `data_quality.map_in_dataset`, `data_quality.historical_only` in the
response.

**`POST /api/analysis/coach`**: request unchanged.

| Field | Change | Type | Meaning |
|---|---|---|---|
| `missing_components` | added | string[] | Components this performance lacks. They are not assessed. |
| `evidence[].prior_missing` | added | integer | Earlier games left out of this component's pattern because they lack it. |
| `evidence` | fewer items possible | | Only components the performance has. |
| `coach_version` | value changed | string | `patterns-v3` (was `patterns-v2`). |
| `assessment`, `limitations`, `evidence[].statement` | wording changed | string | New sentences when components are missing; no mention of 2020–2022. |

`history_game_ids` are the player's maps on the same agent from strictly earlier series, newest
first, at most nine, as before; "earlier" is now `series_sequence`.

**`GET /health`**: unchanged. **`GET /ready`**: `data.counts` gains
`player_season_summary_games`.

**Where the frontend reads what was removed** (found by searching `frontend/`; nothing there was
changed):

| File | Uses |
|---|---|
| `types/api.ts` | `Game.date`, `event`, `patch`; `Overview.trends`, `coverage_start`, `coverage_end`; `Round.team1_side` nullable; `acs`, `adr`, `first_kills`, `first_deaths`, `fkpr`, `fdpr` typed as numbers |
| `app/page.tsx`, `components/archive-activity.tsx` | `Overview.trends` by month, and a link to `/matches?date_from=…&date_to=…` |
| `app/matches/page.tsx` | sends `event`, `date_from`, `date_to` |
| `app/matches/[id]/page.tsx` | `game.event`, `game.date`, `game.patch` |
| `components/match-list.tsx` | `game.event`, `game.date` |
| `app/players/[id]/page.tsx` | trend `date`; `game.date` |
| `app/coach/page.tsx` | groups a player's maps by the month of `game.date` |
| `components/round-review.tsx` | shows "Unknown (overtime)" when `team1_side` is null |
| `components/ui.tsx` | formats `acs`, `adr`, `first_kills`, `first_deaths` as numbers |
| `lib/format.ts` | the `date` formatter |
| `tests/fixture-server.mjs`, `tests/dashboard-controls.spec.ts`, `tests/improvements.spec.ts` | fixtures and tests of the month picker and the date and event filters |

The frontend does not call `GET /api/tournaments`, `GET /api/models`,
`GET /api/analysis/global-features` or `POST /api/analysis/round` today.

### Setup

| Item | Value |
|---|---|
| Commit | `4e38a5b` for every measured run, no uncommitted changes. Import measurements at `04ff171` and `1808658`, as marked |
| Session | 2026-12-08. Footprint run 10:35:21 UTC; benchmark runs 10:35:42–10:37:31, 10:37:33–10:39:22, 10:39:24–10:41:12; container run 10:44:17–10:46:24 |
| Commands | `python -m scripts.api_footprint --port 8123 --keep-running`, then three times `python -m scripts.bench_api --base-url http://127.0.0.1:8123 --database … --server …`, then `python -m scripts.api_footprint --memory PID` |
| Raw results | [`bench/results/`](../bench/results/): `2026-12-08T103542Z`, `T103733Z` and `T103924Z` (native), `footprint-2026-12-08T103521Z`, and `2026-12-08T104417Z` (the limited container, labelled in the file) |
| Hardware | Apple M2, 8 cores, 8 GiB, macOS 27.0. AC power throughout, Low Power Mode off, `suspended_seconds` 0.0 in every run |
| API | uvicorn 0.37.0, one worker, Python 3.12.11, FastAPI 0.137.1, SQLAlchemy 2.0.43 with its default pool (5 + 10 overflow), started on the macOS host |
| Database | PostgreSQL 17.11 in a throwaway `postgres:17` container, published on `127.0.0.1:55432`, `/dev/shm` 256 MB, default settings (`shared_buffers` 128MB, `work_mem` 4MB, `max_parallel_workers_per_gather` 2). Docker Engine 29.8.0; VM with 8 CPUs and 4,106,604,544 bytes |
| Model pointer | `ARTIFACT_DIR` named a directory outside the repository holding its own `current.json` and a link to `ml/artifacts/v1-4755c6c4a49d`. `ml/artifacts/current.json` was not changed and still names `v1-1c8c8207cf73` |
| Data | Build `f79f87ff5c34`: 27,380 maps, 273,800 player records, 559,386 rounds, 12,757 series, 255 tournaments, 15,452 players; one prediction per record and round |
| Load | As M1: 20 warmup and 500 timed requests per endpoint and concurrency, concurrency 1 then 8, closed loop, nearest-rank percentiles |

**Every difference from M1's setup:**

- **The API ran natively on macOS,** not as the Compose `api` service in Docker's Linux VM.
- **The database was a throwaway container,** not the Compose `db` service. It has 256 MB of
  `/dev/shm`, as Compose has had since M2; M1 had 64 MB.
- **The network paths are swapped.** Here the client reaches the API over the host's loopback
  and the API reaches the database through Docker's port forward. In M1 the client crossed the
  port forward and the API and database shared a Compose network.
- **The data is about twice the size** (27,380 maps against 13,228; 273,800 records against
  132,280; 559,386 rounds against 273,163) **and a different dataset.**
- **The model is another version,** with two round estimators and economy inputs.
- **The endpoint list is longer** (23 against 13) and every ID is different.
- **Three runs with medians,** as in M2; M1 was one run.
- **The machine was short of memory:** about 9.8 GB of swap was in use before the runs. A
  macOS background malware scan was running earlier; the runs started after it had been idle
  for 20 seconds. During runs 2 and 3 a few short commands that read files ran on the laptop;
  nothing heavier did.

### Evidence

- **Status codes on the real import**
  ([perf/stage3a_status_codes.txt](perf/stage3a_status_codes.txt)). All 20 routes were
  requested, 41 requests in all with their filters and variants: every one 200. They include a
  performance with four missing components through impact and coach (player 175, game 16453),
  a player with no ACS or ADR on any map (64849), an overtime round with a real side, and a map
  the model never trained on (Corrode). 17 documented refusals answered as designed: 12 with
  422 (the removed `event`, `date_from` and `date_to` filters, `patch`, a partial economy, a
  post-round field) and 5 with 404. The limited container gave the same codes for the 53
  requests of the sweep.
- **Counts add up.** The overview's six seasons sum to 12,757 series, 27,380 maps and 559,386
  rounds. `/ready` reports 273,800 for both summary tables.
- **Tests.** CI's first command: 476 passed on SQLite and 476 on PostgreSQL 17 (365 passed and
  3 expected failures after stage 4). The second command: 1 passed on each. Both ruff commands
  pass. 33 `dataset`-marked tests pass on the real build with `--require-dataset`: 26 in
  `backend/tests/test_api.py` and 7 in `ml/tests/test_integrity.py`.

| Test file | Tests | What it covers |
|---|---:|---|
| `backend/tests/test_order_of_play.py` (new) | 34 | Newest first by sequence in matches, tournaments, player matches, trends and the default game for impact, with IDs that run against the order; season and tournament filters; the removed filters |
| `backend/tests/test_round_request.py` (new) | 22 | The round endpoint with economy, without, with each partial set, with zero, in overtime on both sides, team swap, `patch` refused |
| `backend/tests/test_missing_values.py` (new) | 9 | Null scoreboard values, player and agent averages, null economy, a prediction with missing components through impact and coach, the agents cache |
| `backend/tests/test_served_build.py` (new) | 18 | The artificial build imported by the real importer and served through the real start-up, on SQLite and PostgreSQL: every endpoint, the season listings against a live aggregation, repeated import, peer ranges |
| `backend/tests/test_contracts.py` | 60, some new | Season listings, readiness with both summaries, the migration backfill, wildcards as literal text in the tournament search |
| `backend/tests/test_coach_patterns.py` | 10, some new | Strictly earlier series by sequence; fewer than six components |
| `backend/tests/test_peer_ranges.py` | 15, some new | Unavailable unless a run names the build; no date or patch matching |
| `scripts/tests/` | `test_api_footprint.py` 6 (new), `test_explain_players.py` 6 and `test_import_data.py` 16, some new | The footprint script; NULL averages in the live comparison; per-season totals and an import that writes nothing the second time |
| `backend/tests/test_api.py` (`dataset`) | 26 (20 before) | The 20 cases moved to the VCT build, and 6 more |

**The dataset tests no longer need a local database.** They used to copy one game out of
`data/impactai.db`. They now read `data/normalized` and the newest model version trained on
that build, and copy the tournament of game 207219 (42 series, 102 maps, 1,020 records, 2,178
rounds) into a temporary SQLite file. `data/impactai.db` was not renamed, opened or changed; it
still holds the old dataset.

### Not working until stage 3b, and not done here

- **The frontend** still sends and reads the old fields. Nothing under `frontend/` changed.
- **`ml/artifacts/current.json` still names the old version.** An API started with the default
  `ARTIFACT_DIR` against a VCT database would answer 503: the old version has no predictions
  there (read from the code, not run). Activating in place is one command (see Reproduce) and
  was left for a deliberate decision.
- **Docker Compose was not run.** `docker compose config --quiet` passes and the API image
  builds from `backend/Dockerfile`. The `api` service still sets `DATA_DIR` and mounts
  `data/source`, which nothing reads now, and a Compose database volume from before the rebuild
  holds the old dataset. `make bench` and `make explain-players` go through Compose and were
  not used. `docker compose build` itself was not run in this stage.
- **`.env.example`** still lists `DATA_DIR`, a SQLite path named `data/impactai.db` and a
  `PEER_INTERVAL_DIR` that points at research on the old dataset. The API answers
  "unavailable" for that directory.
- **Peer ranges stay unavailable** by decision; the research scripts were not ported and do
  not record a build revision.
- **The full VCT import into SQLite was not run.** SQLite is covered by the suite on the
  artificial build only.
- **The README** was not changed, by instruction, and still describes the old dataset.

### Limits

- **A new baseline on one laptop.** One worker, one client machine, three runs. Nothing here
  measures a deployed host.
- **p99 from 500 requests is the sixth-slowest request.** At concurrency 8 its range across
  three runs is wide for several endpoints. A possible cause was seen and not proven: a run at
  concurrency 8 opened 16 new database sessions where a run at concurrency 1 opened none (the
  pool keeps 5), and opening one took 5.9 ms at the median and up to 87.4 ms.
- **The footprint is macOS accounting on arm64;** the container check is Linux on arm64. A
  512 MB x86-64 host was not measured. Neither run lasted longer than a few minutes, so slow
  growth would not show.
- **Two answers can be up to 120 seconds old:** the overview and the agent totals. Observations
  do not change after import and a version's predictions are fixed, so only a rebuild of the
  database under a running process could make them wrong.
- **A season listing with an agent or map filter aggregates live.** It was not benchmarked.
- **`GET /api/tournaments` is not paginated:** 255 rows, 21 ms alone and 32 ms at concurrency 8.
- **Import times are single runs** and moved by half a minute between two of them.
- **`map_in_training` is read from the fitted model's encoder.** If a later model is built
  another way the field is null, not wrong.

### Reproduce

```bash
git checkout 4e38a5b
# data/normalized holds build f79f87ff5c34 and ml/artifacts/v1-4755c6c4a49d exists (stages 2, 4).
docker run -d --name impactai-pg --shm-size 256m -e POSTGRES_DB=impactai \
  -e POSTGRES_USER=impactai -e POSTGRES_PASSWORD=change-me -p 127.0.0.1:55432:5432 postgres:17
export DATABASE_URL=postgresql+psycopg://impactai:change-me@127.0.0.1:55432/impactai

# Serve the version without moving ml/artifacts/current.json:
mkdir -p /tmp/impactai-artifacts && ln -s "$PWD/ml/artifacts/v1-4755c6c4a49d" /tmp/impactai-artifacts/
export ARTIFACT_DIR=/tmp/impactai-artifacts

alembic upgrade head
python -I -m scripts.import_data --observations data/normalized
python -I -m scripts.import_data --version v1-4755c6c4a49d --activate

python -m scripts.api_footprint --port 8123 --keep-running      # prints the server's PID
python -m scripts.bench_api --base-url http://127.0.0.1:8123 \
  --database "PostgreSQL 17.11 (throwaway postgres:17 container)" --server "native uvicorn, 1 worker"
python -m scripts.api_footprint --memory PID
python -m scripts.explain_players --compare-live --output docs/perf/stage3a_players.txt

pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py
pytest -q scripts/tests/test_model_release.py
python -I -m pytest -q -m dataset --require-dataset
docker rm -f -v impactai-pg
```

To activate in place instead, leave `ARTIFACT_DIR` unset: the same import command then writes
`ml/artifacts/current.json`.

### What changed and why

**Problem.** After stages 2 and 4 the database and the model described one dataset and the API
described another. It read dates, events and patches that no longer exist, required numbers
where the new data has gaps, did arithmetic on six components where a record may have two, and
called the round model without the economy it was trained on while reporting
`economy_used: false`.

**What was added.**
- Migration `f3a9c2d41b77` and `player_season_summaries`, written by
  [`scripts/import_data.py`](../scripts/import_data.py) through
  [`rebuild_player_summaries`](../backend/app/repositories/analytics.py).
- Seasons, tournaments and order of play in every response; `GET /api/tournaments`
  ([`backend/app/main.py`](../backend/app/main.py),
  [`backend/app/schemas/__init__.py`](../backend/app/schemas/__init__.py)).
- The stage 4 round request contract in `POST /api/analysis/round`.
- Nullable statistics, and missing components through `ImpactOut`,
  [`coach.py`](../backend/app/services/coach.py) and
  [`peer_ranges.py`](../backend/app/services/peer_ranges.py).
- [`scripts/api_footprint.py`](../scripts/api_footprint.py), a new `bench/endpoints.toml`, and
  a rewritten [development guide](development.md) and [API reference](api.md).

**Decisions and alternatives.**
- **A second summary table, one row per version, season and player.**
  - "Only players who played in the season, exactly" is then a property of the table: the
    row exists or it does not. Totals in the row are that season's, so the listing is not an
    all-time row with a season label.
  - Written in the transaction that writes the predictions, so a reader never sees
    predictions without summaries, and `/ready` checks both.
  - A nullable season column on `player_summaries` would have put two meanings in one table and
    needed partial unique indexes. A materialized view exists only in PostgreSQL and is
    refreshed outside the import's transaction. Aggregating per request is what M2 removed:
    the two statements took 130.5 and 163.9 ms on this data (stage 4).
  - Cost: 19,810 rows and 3.9 MB per version, and one more thing the importer must keep true.
- **Order is `sequence`, and nothing else.** The map sequence is unique, so pages are stable
  without a tie-breaker. The coach's "strictly earlier series" compares series sequences, so
  two maps of one series are never each other's history.
- **The removed filters are refused with 422.** An ignored `date_from` would return every map
  as if it had matched, and a stale client would show wrong results without an error.
- **A partial economy is a 422, not a fallback.** The model treats "some of four" as "none".
  The endpoint could have done the same and said `economy_used: false`, but a caller that sent
  three values meant to send economy. `economy_used` is true only when the four values were
  sent and the version's contract says the selected model reads them.
- **Missing stays missing, end to end.** Response fields became nullable. The coach assesses
  the components a performance has and names the rest; an earlier game without a component is
  left out of that component's pattern and counted in `prior_missing`. Treating a missing
  component as zero would have reported an average performance nobody measured.
- **Peer ranges are guarded by the build's revision, not by matching dates.** A research run
  is read only if its `results.json` names the build the active model was trained on. Game and
  player IDs of the old dataset can collide with this one's, so a lookup by ID alone could
  return another player's range.
- **Agent totals are cached, not precomputed.** A table written at import, like the player
  summaries, would make the first request fast too. The cache was a few lines and the endpoint
  has one free parameter; the first request after a start or an expiry still takes about
  0.3 s.
- **The version's note about "the endpoint today" is not served.** The files of a version are
  checksummed and fixed. The note described the endpoint before this stage, so `GET
  /api/models` leaves that one key out.
- **Memory is reported as physical footprint, and checked under a hard limit.** Resident
  memory fell to 23.5 MiB while the process held 192 MiB. A number that depends on how busy
  the rest of the laptop is cannot answer whether a host is large enough.
- **The dataset tests build their own small database** from the build and the trained version,
  so they need no 900 MB local import and cannot touch the old SQLite file.

**Failure modes.**
- **A version imported before the new table existed:** `/ready` answers 503 until the
  migration's backfill or a repeated import fills it; the repeated import does not reload
  predictions.
- **A client still sends dates, events or `patch`:** 422 with the names of the replacements.
- **A caller sends 0 for economy it does not know:** the economy model answers as if a team
  bought nothing. The contract forbids it and nothing can detect it.
- **A map or agent the model never saw:** the answer comes from the other inputs;
  `map_in_training` is false and the prediction record lists `unseen_categories`.
- **A performance with no component at all:** the coach says none could be computed and lists
  no weakness.
- **A research run for another build is configured:** every answer is "unavailable" with the
  reason. The run's rows are never read.
- **The process restarts:** both caches are empty; the first overview and agents requests take
  0.15 and 0.3 s.
- **Eight clients ask for round predictions at once:** about 131 requests per second and 60 ms
  each, bounded by one worker's CPU. More workers need more memory than a 512 MB host has.
- **An import is run on the 512 MB host itself:** it needs 1.9 to 2.7 GB and would be killed.

**Interview questions you should be able to answer**

1. *How does the API list only the players of one season without the slow query coming back?*
   - The slow query was an aggregation of every player record on each request. M2 replaced it
     with one row per player, written at import. A season filter on that table cannot work: the
     row is an all-time total.
   - So the importer writes a second table with one row per player and season, in the same
     transaction as the predictions, with a rank per season and an index on it. The listing is
     an index scan of 20 rows: 0.125 ms for the largest season.
   - It is exact because membership is the existence of a row, and it is checked: a script
     compares every served row with a fresh aggregation, for all time and for each season.
   - What it does not cover: a season combined with an agent or map filter still aggregates.
2. *The round endpoint used to say `economy_used: false`. How do you know the field is true
   now?*
   - The model version carries its own request contract, including whether the selected model
     reads economy. The endpoint reports true only when all four values were sent and the
     contract says so.
   - A partial set is refused with 422, so there is no request for which the caller believes
     economy was used and it was not.
   - It is tested with stand-in estimators that record which of the two was called and with
     what, and on the real model: with economy the answer for the same round is 0.754, without
     it 0.574.
   - What it cannot show: that the values a caller sends are real. Zero is a valid loadout.
3. *You say the API fits a 512 MB host. How did you measure that, and what would make it
   wrong?*
   - Natively, the kernel's physical footprint of the process: 188.6 MiB when ready and
     192.3 MiB at its highest across the three benchmark runs. Resident memory was not usable; it fell
     to 23.5 MiB when the system compressed the process's pages.
   - Then the same code in a Linux container with a hard 512 MiB limit and no swap: the
     process peaked at 268.2 MiB, the memory controller at 321.1 MiB including page cache, and
     the limit was never hit.
   - It would be wrong with a second worker, a second model loaded, a much longer run that
     leaks, or another architecture. And the importer does not fit: its footprint peaks
     near 2.7 GB.

## Rebuild stage 3b: the frontend on the VCT API (2026-12-08)

This stage has few numbers. The result is what was checked, what was looked at on real data,
and what is still wrong.

### Result

Every page renders the stage 3a API with no date, event or patch anywhere in the app code or
on screen.

| Check | Result |
|---|---|
| `npm run lint` | Passes |
| `npm run typecheck` | Passes |
| `npm run build` | Passes; 9 routes |
| `npm run test:e2e` | 76 passed: 38 tests, each on the desktop and the mobile project. Run as `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` with the installed Chrome 158.0.8127.108. Playwright's own Chromium is not installed on this machine, so the plain command was not run to completion here |
| `pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py` | 477 passed, 33 deselected, on SQLite |
| `pytest -q scripts/tests/test_model_release.py` | 1 passed, on SQLite |
| `ruff check`, `ruff format --check` | Pass |
| `docker compose config --quiet`, `docker compose build` | Pass. The stack was not started |

The only Python change is in `scripts/api_footprint.py`, so the two pytest commands were not
repeated on PostgreSQL.

#### Pages loaded on real data

One PostgreSQL 17 container held build `f79f87ff5c34` with `v1-4755c6c4a49d` active. The API
ran natively on port 8123 and a production build of the frontend on port 3100. Eighteen page
states were loaded at 1440×900 and at iPhone 13 size, 36 loads, each waited to network idle.

| Page | Looked for | Seen |
|---|---|---|
| `/` | Six season bars, counts from the API | 27,380 maps in 6 seasons; bars 13,944 / 8,651 / 830 / 1,101 / 1,267 / 1,587 |
| `/players`, `/players?season=2026` | Season filter, no error panel | Both render |
| `/players/9801` (572 maps) | Trend in order of play | Axis labelled 380 to 572, under "Latest 200 maps, oldest to newest" |
| `/players/64849` (no ACS or ADR on any map) | Dash, not 0 | "—" for average ACS and ADR; "Not scored for this map: damage, objectives, and clutches" |
| `/players/31753?game=278612` (2026, agent and map newer than training) | The one-line notice | "…this map’s scoreboard has no clutches or plants and defuses; the agent is newer than the seasons the model was trained on; the map is newer…" |
| `/matches`, `/matches?season=2025&tournament_id=2380` | Tournament, season, stage and round name per row; filters from the URL | Render; 27,380 results unfiltered |
| `/matches/207219` (48 rounds, economy in regulation only) | Buys on round 3; a real side and no buy on round 27 | Round 3: "Full buy" against "Semi-buy" with loadout and credits. Round 27: side "Attack", no buy shown |
| `/matches/278662` (32 rounds, no economy at all) | Nothing where the buy would be | Four facts, no buy, side shown |
| `/matches/16453?player=175` (2021, four parts missing) | Parts named, two meters | "Not scored for this map: openings, damage, objectives, and clutches"; two meters; dashes in the scoreboard and the peer table |
| `/agents` | Dashes and chart with gaps left out | Renders |
| `/models`, both tabs | Seasons and counts from the response | Training 2021–2024, validation 2025, test 2026; "8,404 of 33,697 test rounds" scored without economy |
| `/coach` for players 64849 and 9801, report requested | Missing parts named; history grouped by season and tournament | "3 parts" not assessed, with three evidence cards, for 64849; a report for 9801. The grouped list is closed in a screenshot, so the grouping itself is checked by the fixture test only |

Across the 36 loads: no failed request, no response of 400 or above to a request the pages
made, no page error, no horizontal overflow, and no error panel. One console error, on the
first load of the desktop session: a resource answered 404. `/favicon.ico` answers 404, because
the app has no icon file, and no request made by a page did. The API log for the session has
no 5xx.

### Setup

| Item | Value |
|---|---|
| Commits | `fc0fcb6` (app), `c3470c6` (tests and fixtures), `785b235` (fixes from the real data), `141c9c2` (footprint path), `038aab3` (Compose, `.env.example`, Makefile), `dbc1368` (one chart label). The screenshots were taken from the tree that became `785b235`; the four npm checks were run again at `dbc1368` |
| Machine | Apple M2, 8 GiB, macOS 27.0 |
| Versions | Node 22.11.0, Next.js 16.4.6, React 19.3.1, Recharts 3.10.1, Playwright 1.64.1, TypeScript 5.9.3 |
| Browser tests | Fixture API on port 18001 (`frontend/tests/fixture-server.mjs`), `next dev` on port 3100 |
| Real stack | `postgres:17` on port 55432; observations imported in 58.8 s; model imported and activated with a scratch `ARTIFACT_DIR`; `uvicorn` on 8123; `BACKEND_URL=http://127.0.0.1:8123 npm run build`, then `PORT=3100 npm run start` |
| Screenshots | 36 full-page images, kept outside the repository and not committed |

The container, its volume and the scratch model directory were removed afterwards.
`ml/artifacts/current.json` and the Compose database were not touched.

### Still wrong or unfinished

- **The live-data mode of the browser tests does not work.** `E2E_DATASET=1` uses game IDs
  60894 and 60895 from the old dataset; neither exists in the VCT build. Its two overview
  counts were updated to 27,380 and 15,452, but the mode was not run.
- **Buys are shown for the selected round only**, in the round inspector, and in the hover title
  of each round button. The row of round buttons itself does not mark them.
- **The coach page names missing parts three times**: in the API's assessment, in the page's
  "Not assessed" figure, and in the API's limitations.
- **Model candidates are printed by their identifiers**, so the models page reads "economy nan"
  where the candidate treats missing economy as missing. The limitations list prints the API's
  sentences as they come, with counts such as "129393 of 559386" unformatted.
- **The tournament filter is one list**: 255 options when no season is chosen.
- **No icon file**, hence the 404 above.
- **On a phone the scoreboard scrolls sideways inside its card**, as before; first kills and the
  index are off screen until it is scrolled.
- **Peer ranges are unavailable for every map** of this build. The page shows the API's reason.
- **`Settings.data_dir` is still declared** in `backend/app/core/config.py` and read by nothing.
  No backend file changed in this stage.
- **The Compose stack has not been started** with its new mounts or on VCT data.
- **Chart tooltips were checked on fixtures at desktop size only.**
- **One label changed after the screenshots.** The estimate chart called the model's flag for an
  absent input "missingindicator FKPR"; it now reads "FKPR missing". The saved images of match
  16453 still show the old label, and the new one was checked on fixtures only.

### Reproduce

```bash
cd frontend && npm ci
npm run lint && npm run typecheck && npm run build
npx playwright install chromium && npm run test:e2e   # or PLAYWRIGHT_CHANNEL=chrome npm run test:e2e
```

For the real stack, follow "Setup" in the [development guide](development.md) with a throwaway
database, then build the frontend with `BACKEND_URL` set to the API's address and start it on a
free port.

### What changed and why

**Problem.** After stage 3a the API spoke seasons, tournaments and order of play, and returned
null where the dataset has nothing. The frontend still asked for dates and events, which the
API rejects, read a patch that is not there, and formatted every statistic as a number.

**What was added.**
- [`frontend/types/api.ts`](../frontend/types/api.ts) rewritten from
  [`backend/app/schemas`](../backend/app/schemas/__init__.py), nullable fields included.
- [`frontend/lib/format.ts`](../frontend/lib/format.ts): `number` and `percent` return a dash
  for a missing value; `date` is gone.
- Maps per season on the home page
  ([`season-activity.tsx`](../frontend/components/season-activity.tsx)); season, tournament and
  search filters in the URL ([`matches/page.tsx`](../frontend/app/matches/page.tsx)); buys in
  the round inspector ([`round-review.tsx`](../frontend/components/round-review.tsx)); the
  wording for unscored parts and thinner estimates
  ([`impact.tsx`](../frontend/components/impact.tsx)); the data credit in the footer
  ([`shell.tsx`](../frontend/components/shell.tsx)).
- [`frontend/tests/dataset.spec.ts`](../frontend/tests/dataset.spec.ts), nine tests, and a
  fixture API that carries the dataset's gaps.
- Compose mounts, `.env.example` and the Makefile brought in line with what the API reads.

**Decisions and alternatives.**
- **The formatter takes the null, not each page.**
  - `number(value)` accepts `number | null` and prints "—". A page cannot forget the check,
    and TypeScript refuses arithmetic on the raw field.
  - The alternative was `value ?? 0` at each use. It is shorter and it is the bug this stage
    exists to prevent: a player with no recorded damage would show 0 ADR.
  - It would be the wrong choice if a caller needed to tell "missing" from "not a number";
    none does.
- **Only filters in use are sent.**
  - The old page sent `map=&event=` on every request. The API now answers 422 to a parameter
    it does not know, so an empty leftover would break the list.
  - The fixture API rejects `event`, `date_from` and `date_to` the same way, so a page that
    still sends one fails its test.
- **The trend is numbered by the map's place in the player's history.**
  - The API returns the latest 200 maps in order of play. The page numbers them from
    `maps played − points + 1`, so the last maps of a 572-map career are numbered up to 572,
    and the tooltip names the season, tournament, map and agent.
  - `map_sequence` is not shown. It is a position among all maps of the dataset and means
    nothing to a reader.
  - This rests on the player's map count and the trend counting the same maps. If they ever
    differ, the numbers shift; the order stays right.
- **The validation comparison is a table.**
  - On real data the bar chart of the best eight of 19 candidates had long names that
    overlapped, and bars from 0.633 to 0.640 that looked equal. The table shows the same eight
    and each one's distance from the best.
- **Compose mounts the model directory read-only.**
  - The API reads `ml/artifacts` and never writes it; the importer writes `current.json` and
    runs on the host. Read-only says so. It is wrong if someone runs the importer inside the
    container with `--activate`; that is not a documented flow.

**What can fail.**
- **The fixture drifts from the API.** The types and the fixture are both written by hand from
  the schemas. Nothing generates them, so a new field can be right in one and wrong in the
  other. Loading the real stack is the only check, and it is manual.
- **A class name collision.** The first real load showed tournament and stage side by side:
  the new class name already had a rule in `globals.css` from an older design. All 76 tests
  passed with it, because they assert text, not layout. The class was renamed.
- **A split the page has no word for.** The season caption knows train, validation and test. A
  new split name is left out of the caption, not shown wrongly.
- **API wording.** The coach page prints the API's assessment and limitations as they come. A
  change of wording there changes the page with no frontend change.

**Interview questions you should be able to answer**

1. *Why is a missing statistic a dash and not 0, and how is that enforced?*
   - 0 is a real value: a player can deal no damage. Null means the scoreboard has no such
     column for that map, which is true of 3,590 player records for ADR in this build.
   - It is enforced in two places. The type is `number | null`, so `p.adr / rounds` does not
     compile. The formatter prints "—" for null, so no page chooses.
   - Averages and charts leave the gap out: the agents chart drops an agent with no recorded
     damage, and the index is made from the parts that exist, with the missing ones named.
   - What is not enforced: a new nullable field added to the API but typed `number` here would
     print "NaN" or crash. Only the real-stack check would show it.
2. *The browser tests run against a fixture. How do you know the pages work on the real API?*
   - The fixture follows the response schemas and has the dataset's gaps on purpose: a player
     with four parts missing, an unseen agent, an overtime map with two rounds without
     economy, an agent with no damage. It also rejects the removed filters with 422.
   - Then the real stack was loaded once: 18 page states at two sizes, with console errors,
     failed requests and status codes recorded. It found five problems the fixtures did not,
     among them the class collision and the unreadable chart.
   - The honest limit is that this second step is manual and was done once. A contract test
     generated from the API's OpenAPI document would close the gap; it does not exist.
3. *The dataset has no dates. What replaced "performance over time"?*
   - Order of play. Stage 2 built a sequence from tournament, stage and round names, with the
     match ID as tie-break, and the API returns a player's maps in that order.
   - The chart's x axis is the map's place in the player's own history and the tooltip gives
     the season and tournament. Lists show tournament, stage and round name where the date
     was, and filters use season and tournament.
   - The limit is stated on the models page: the order of two series from different regions in
     the same league phase is not reliable, so two neighbouring points may be swapped.

### Note added later on 2026-12-08: items closed after this entry

The entry above is left as written. Four items on its "Still wrong or unfinished" list changed
afterwards, with the docs brought in line in the same round of work:

- **Candidate names.** The models page prints each part of an identifier in words, for example
  "XGBoost, depth 5 · separate fallback without economy · trained on 2021–2024" (`8ad085f`). On
  a phone a long name wraps to as many as nine lines in the narrow column. The limitations list
  still prints the API's sentences as they come.
- **The live-data mode of the browser tests** is removed, not repaired (`8ad085f`). The browser
  tests run against the fixture API only.
- **`Settings.data_dir`** is removed (`fbf41c8`).
- **The tournament filter** was described too briefly. It is one select of 255 options, and
  since `fc0fcb6` they sit under a heading for each season when no season is chosen, which a
  fixture test checks. Nothing changed there.

Also changed: a player's header names the three most-played agents and counts the rest, and the
three unused `.match-context` rules are gone from `globals.css`.

| Check | Result |
|---|---|
| `npm run lint`, `npm run typecheck`, `npm run build` | Pass; 9 routes |
| `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` | 80 passed: 40 tests, each on the desktop and the mobile project, with the installed Chrome |
| `pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py` | 477 passed, 33 deselected, on SQLite |
| `pytest -q scripts/tests/test_model_release.py` | 1 passed, on SQLite |
| `ruff check`, `ruff format --check` | Pass |

These changes were checked on fixtures only; the real stack was not started again. The other
items on the list are unchanged.

---

## Deployment preparation (2026-12-08)

The repository is made ready for three free hosts: the dashboard on Vercel, the API on Render
and the database on Neon. **Nothing was deployed and no account was used.** This entry records
what was changed and what was proved on the development machine. Docker stopped working part of
the way through, so the proofs that need a container were made later the same day; they are in
[their own section](#in-a-container-the-image-512-mb-and-a-tenth-of-a-cpu), with one change to
the image that they led to. The steps for the owner are in the [deployment guide](deploy.md).

### Result

**The hosted API needs 7.7 MB of model files, not 390 MB.** At every start the API used to
verify a whole model version, including two prediction files it never reads. It now verifies
the four files it serves from. Those are committed in [`deploy/model/`](../deploy/model/README.md).

| What | Before | After |
|---|---|---|
| Files the API must have to start | The whole version directory, with `player-predictions.jsonl` (377,689,041 bytes) and `round-predictions.parquet` (4,305,940 bytes) | `bundle.joblib`, `metrics.json`, `audit.json`, `feature-schema.json` and `manifest.json`: 7,724,839 bytes |
| Loading and checking the version, same directory, files already in the system's cache | 0.242 s and 0.241 s | 0.067 s, three times |
| API start until `/ready` answers 200, median of five | 1.70 s. The first of the five, with the files not yet in the cache, took 7.67 s | 1.52 s from the same directory; 1.55 s from `deploy/model` |

With the files in the cache the saving is small. The gain that matters is that a host which
has only the repository can start the API at all.

**The API as the host will run it**, natively: the image's command with the loopback address,
`PORT=10000`, `ARTIFACT_DIR=deploy/model`, `CDN_CACHE_SECONDS=86400`,
`STORE_COACH_REPORTS=false`, against PostgreSQL 17.11 holding build `f79f87ff5c34` and
`v1-4755c6c4a49d`.

| Proof | Result |
|---|---|
| `/ready` | 200 on port 10000, 3.53 s after starting in this run (the database had been restarted shortly before). It names `v1-4755c6c4a49d` and all seven counts |
| Cache headers on `GET /api/overview`, `/api/players?season=2026`, `/api/matches/207219/players` | `Cache-Control: public, max-age=60` and `CDN-Cache-Control: max-age=86400` on each |
| Cache headers on `GET /api/matches/999999999` (404), `GET /health`, `GET /ready`, `POST /api/analysis/coach`, `POST /api/analysis/round` | Neither header on any of them |
| Coach with storage off | `coaching_reports` had 0 rows. A request answered 200 with a 3,273-byte report; a second identical request answered the same bytes. 0 rows afterwards |
| The same after a benchmark run | 1,040 more coach requests, 1,000 of them measured and none failed. Still 0 rows |
| Database restarted under the running API | Six pooled connections were open. PostgreSQL was restarted (`pg_ctl restart -m fast`; its start time changed). The next request answered 200 in 0.015 s, then 16 concurrent requests all answered 200, and `/health` and `/ready` 200 |
| The same restart at the engine | A plain SQLAlchemy engine with a pooled connection raised `OperationalError` (the server had terminated the connection). The project's engine, with `pool_pre_ping` and `pool_recycle=240`, returned the row |
| One benchmark run | 23,000 measured requests over the 23 endpoints at concurrency 1 and 8, no error |
| Memory after that run | Physical footprint 198.1 MiB, which was also its peak; resident 216.9 MiB. macOS, not a container |
| Only the files the image copies | A copy holding `backend`, `ml` without its ignored directories, `deploy/model`, `pyproject.toml` and `requirements.lock` (88 files, 8,324 KB), with no `.env` and only the blueprint's settings: `scripts` could not be imported, `/ready` answered 200 and each of the 23 endpoints answered 200 |
| `VERCEL=1 npm run build` | Passes in 11.55 s and writes no `.next/standalone`. A build without `VERCEL` writes it |
| The waiting line, in a browser test | With a held response: no line at 3 s; the line at 4.5 s, beside the page's own loading state; no error 60 s later; no line once the data arrives. Passes at desktop and phone size |

**How the importer writes rows.** Batched inserts: one-row `INSERT … ON CONFLICT DO NOTHING`
statements, sent with the driver's `executemany`, 5,000 parameter sets per call. Not `COPY`,
and not one round trip per row. A probe of 12,000 rows in a scratch table made three calls
(5,000, 5,000 and 2,000 sets) of a 106-character statement. The driver is psycopg 3.2.10 with
libpq 17.5, which reports pipeline mode as supported. Each import is one transaction, and the
model import reads the whole 377 MB prediction file into memory before it sends anything. No
time for an import across the internet was measured or estimated.

**Checks.**

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` | Pass |
| `pytest -q -m 'not dataset' --ignore=scripts/tests/test_model_release.py` | 491 passed, 33 deselected, on SQLite and on PostgreSQL 17.11 |
| `pytest -q scripts/tests/test_model_release.py` | 1 passed, on SQLite and on PostgreSQL 17.11 |
| `npm run lint`, `npm run typecheck`, `npm run build` | Pass; 9 routes |
| `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` | 82 passed: 41 tests, each at desktop and phone size |
| `docker compose config --quiet` | Passes |
| `docker compose build` | Not run with the checks above. Run later at `eab0f13` and at `6cbfa69`: both images build. See below |
| `python -I -m ml.train` | `Verified existing candidate: v1-4755c6c4a49d`. No file the version name depends on changed |

### In a container: the image, 512 MB, and a tenth of a CPU

The plan was to run the built image as the host would: 512 MB of memory and no swap, a
`postgres:17` container beside it, and a restart of that container under the API. The first
attempt started that way. During the model import the laptop's disk, 98% full to begin with,
ran out; Docker Desktop's virtual machine logged "no space left on device" and the Docker
engine stopped answering. The proofs above were then made natively, against a PostgreSQL 17.11
installed with Homebrew, on port 55432.

Later the same day, with about 10 GB free and Docker Desktop restarted, the container proofs
were made twice: at `eab0f13`, where only documentation differs from the commit of the native
proofs, and at `6cbfa69`, which changes the image as described under "A tenth of a CPU"
below. Each time `docker compose build` built both images, and the API ran with
`--memory=512m --memory-swap=512m`, the blueprint's settings and `PORT=10000`, on a Docker
network with a `postgres:17` container that held build `f79f87ff5c34` and `v1-4755c6c4a49d`
(880,080,563 bytes).

| Proof | `eab0f13` | `6cbfa69`, with the blueprint's two thread settings |
|---|---|---|
| Image size | 1,467,965,076 bytes | 1,485,300,064 bytes |
| What the image holds under `/app` | `backend`, `ml` with an empty `artifacts` directory, `deploy/model` with its 7 files, `pyproject.toml`, `requirements.lock`. No `docs`, `frontend`, `bench`, `scripts`, `data`, `.env` or `.git` | The same, and 76 compiled files for the app's 76 Python files |
| `/ready` 200, counted from the `docker run` call | 6.32 s. This was the first container started after Docker's restart | 1.67 s |
| What listens | Process 1 is `uvicorn backend.app.main:app --host 0.0.0.0 --port 10000`. A connection to the container's own network address is accepted | The same |
| Every benchmark endpoint, once | 23 of 23 answered 200 | 23 of 23 |
| Cache headers, on the eight requests of the native proof | The same as natively: both headers on the three successful `GET /api` requests, neither on the other five | The same |
| Coach with storage off | 0 rows before and after. Two requests returned the same 3,273 bytes | The same |
| One benchmark run | 23,000 measured requests, no error | 23,000, no error |
| Peak resident memory of the process (`VmHWM`): at ready, after the 23 requests, after the benchmark, at the end | 261,996 kB, 265,460 kB, 273,588 kB, 273,832 kB (267.4 MiB) | 259,064 kB, 263,364 kB, 271,260 kB, 271,548 kB (265.2 MiB) |
| Anonymous memory at the end | 190,730,240 bytes (181.9 MiB) | 190,296,064 bytes (181.5 MiB) |
| Peak the memory controller recorded, page cache included | 508,035,072 bytes (484.5 MiB), of which 300,048,384 were file pages at the end | 200,466,432 bytes (191.2 MiB), of which 1,249,280 were file pages at the end |
| Times the limit was hit; processes killed for memory | 0; 0 | 0; 0 |
| Database container restarted under the API | Five pooled connections were open. The first request afterwards answered 200 in 0.046 s, then 16 concurrent requests all answered 200, and `/health` and `/ready` 200 | Five connections. 200 in 0.030 s, then 16 of 16, and both 200 |
| Database container stopped, then started | While it was stopped a data request answered 503 in 0.07 s, and so did `/health` and `/ready`. After the start the next request answered 200 in 0.010 s | 503 in 0.04 s. Afterwards 200 in 0.013 s |

- **The API fits.** What it cannot give back without swap is its anonymous memory, about
  182 MiB of the 512. The process's peak resident memory, 265 to 267 MiB, also counts the
  library files it has mapped.
- **The memory controller's peak depends on who read the files first, and says little here.**
  It was 484.5 MiB in the first run and 191.2 MiB in the second, and the difference is file
  pages: 300 MB against 1 MB. The first container was the first to read the image's files after
  Docker restarted, so the kernel charged those pages to it. Later containers found them in the
  cache already; one started between the two runs was charged 11,526,144 bytes of file pages.
  The 321.1 MiB recorded in stage 3a is the same effect at another point. The kernel gives file
  pages back before it kills anything, and the limit was never hit (`max 0`, `oom_kill 0`).
- A host that has just started an instance is in the first state, with the files unread. What
  its own memory meter shows then, and what it does about it, was not seen.
- The 6.32 s and the 1.67 s differ mostly for the same reason and are not a before and after:
  the first start read every file from disk.
- The two benchmark files were kept outside the repository, as before: the runs were made to
  load the API before its memory was read.

#### A tenth of a CPU

Render's free plan gives a service a tenth of a CPU. The same container was started with
`--cpus=0.1` added, and the time until `/ready` answered 200 was counted from the `docker run`
call. Each number is one start of a new container:

| Image and settings | Seconds until `/ready` |
|---|---|
| `eab0f13` | 98.40, 59.39, 57.69 |
| `eab0f13` with `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1` | 59.92, 55.54 |
| Compiled Python files in the image (the Dockerfile of `6cbfa69`) | 46.15, 50.63, 49.78 |
| Compiled files and the two thread settings: what the blueprint deploys | 43.10, 42.73, 46.17, 46.79 |

So a start that takes 1.5 s natively took about a minute at a tenth of a CPU, and takes about
45 s after two changes (`6cbfa69`).

- **Where the minute went.** Timed inside the process at `--cpus=0.1`, one run on the `eab0f13`
  image: importing the app 40.0 s, the application's startup, which loads the model, 21.1 s,
  and the first `/ready` 1.6 s. That is 6.3 s of CPU. uvicorn's own start is not in those
  figures.
- **Compiled files.** The base image ships Python's standard library with no compiled files (0
  were found), and the image sets `PYTHONDONTWRITEBYTECODE`, so Python kept none either. Every
  start compiled the standard-library modules it imports, and the app's 76 files, from source.
  The installed packages were already compiled (6,714 compiled files for 7,125 sources). The
  image now compiles the standard library and the app when it is built: 518 and 76 files,
  17,334,988 bytes more.
- **Threads.** NumPy and SciPy each start a thread per CPU the machine reports, which is 8 here
  whatever the limit. The API had 16 threads at ready, and 2 with the two settings.
- **CPU used by a start with no limit**, timed inside the process over the import, the startup
  and three requests: 2.55 to 2.98 s as built (four runs); 2.24 to 2.28 s with compiled files
  (four); 1.30 to 1.38 s with the thread settings alone (two); 0.98 to 1.12 s with both (three).
- **The thread settings did less under the limit than those figures suggest.** On the
  uncompiled image two runs showed no gain. On the compiled image the ranges touch: 42.7 to
  46.8 s with the settings, 46.2 to 50.6 s without. Why CPU time and time under the limit
  disagree was not found. The settings stay because the API predicts one row at a time and has
  no use for the threads.

Requests at a tenth of a CPU, one client, on the image and settings the blueprint deploys.
Each row is 11 requests: the first, then the median and the slowest of the other ten.

| Request | First | Median | Slowest |
|---|---:|---:|---:|
| `GET /health` | 0.071 s | 0.097 s | 0.109 s |
| `GET /api/overview` (cached in the process after the first) | 0.144 s | 0.002 s | 0.049 s |
| `GET /api/players?season=2026` | 0.091 s | 0.102 s | 0.183 s |
| `GET /api/matches/207219/players` | 0.399 s | 0.095 s | 4.104 s |
| `POST /api/analysis/round` | 0.891 s | 0.496 s | 0.788 s |
| `POST /api/analysis/coach` | 0.298 s | 0.158 s | 0.296 s |

Without the thread settings the same probe gave a median of 0.503 s for the round estimate, so
one thread does not slow a prediction. The 4.1 s on the match request appeared in both probes
and was not looked into.

What these figures are not:

- They are Docker's CPU limit on an Apple M2 core. Render's processor, and how it enforces a
  tenth of one, are different. The time Render needs to start an instance comes on top.
- The first run took 98.40 s and the next two under 60 s on the same image. The cause was not
  found, so a start can take much longer than the typical figure.
- The dashboard gives up on a request after 90 seconds and Vercel after 120. A start of 45 s
  leaves room under both; a start like the 98 s one does not.

#### The import, and a correction to the importer's memory

The import into the container, from the laptop through a published port: migrations 1.29 s,
the observations 59.19 s, the model version 73.92 s.

The importer's memory in earlier entries is its peak *resident* memory, and that understates
it on this machine, for the reason the stage 3a entry gives for the API: the system compresses
pages when it is short of memory. `/usr/bin/time -l` reports both figures:

| Import | Peak resident memory | Peak physical footprint |
|---|---:|---:|
| Observations, stage 3a | 1,151,090,688 bytes | 1,904,511,280 bytes |
| Model version, stage 3a, first run | 1,266,909,184 bytes | 2,730,707,752 bytes |
| Observations, this run | 663,289,856 bytes | 1,820,870,936 bytes |
| Model version, this run | 1,114,963,968 bytes | 2,724,629,264 bytes |

Size the machine that runs an import by the footprint: about 1.9 GB for the observations and
2.7 GB for a model version. The footprint of the other import runs in this log is NOT FOUND;
their logs were not kept. Training's figure is resident too: the final run of stage 4 has
1,284,734,976 bytes resident and a footprint of 2,238,581,376.

This is part of why the disk filled. The two imports took about 3.6 GB of free space while
they ran, and the database with its write-ahead log is about 1.4 GB of that. Where the rest
went was not measured. Swap is the likely place: the laptop had about 9 GB of swap in use, and
swap is stored on the same disk.

#### Still not done

- **The Compose flow on this dataset.** Both images build. `docker compose up` was not run: the
  local Compose database still holds the previous dataset.
- **Anything on the hosts.** See Limits.
- **A suspend.** A restarted or stopped database container closes or refuses connections. It is
  not Neon suspending a database.

### Setup

| Item | Value |
|---|---|
| Commits | `b60fc3f` (serving loader, export command, `deploy/model`), `c4640f8` (cache headers, coach storage, connection recycling), `0339d24` (image, `.dockerignore`, `render.yaml`), `d3fa3d3` (frontend). The proofs ran from `d3fa3d3` with a clean tree |
| Machine | Apple M2, 8 cores, 8 GiB, macOS 27.0, on AC power |
| Database | PostgreSQL 17.11 (Homebrew), native, port 55432, default settings except `max_wal_size=512MB`. 880,088,755 bytes after the import; the observations took 38.9 s to import |
| API | uvicorn, one worker, Python 3.12.11 |
| Benchmark | `python -m scripts.bench_api`, 20 warm-up and 500 measured requests per endpoint and concurrency. Its result file was kept outside the repository: the run was made to load the API before reading its memory, not to compare latency |
| Frontend | Node 22.11.0, Next.js 16.4.6; browser tests against the fixture API with the installed Chrome |
| Container proofs | Docker Desktop, engine 29.8.0, its virtual machine with 8 CPUs and 4,106,604,544 bytes of memory. Database: `postgres:17` (PostgreSQL 17.11) with `shm_size` 256 MB and `max_wal_size=512MB`. The API's port was published on `127.0.0.1`, and the benchmark and the probes ran on the laptop |

The scratch database and its files were removed afterwards, and so were the containers, the
volume, the network and the images of the container proofs. `ml/artifacts/current.json` was not
touched.

### What the hosts' documentation says

Four things were read in the hosts' own documentation on 2026-12-08, and each changed the
guide:

- **Neon's pooler supports the prepared statements a driver makes.** It is PgBouncer in
  transaction mode, and it supports protocol-level prepared statements; SQL-level `PREPARE` is
  what it does not support. So psycopg's prepared statements are not by themselves a reason to
  avoid the pooled address. The guide still says to use the direct one: Neon's documentation
  recommends it for migrations, session settings do not survive a transaction behind the
  pooler, and one API process has no need for it.
- **Neon's free plan meters compute as well:** 100 CU-hours per project per month, given as 400
  hours of its smallest compute. `/health` queries the database, so Render's health check keeps
  the database awake for as long as the API is awake.
- **Vercel keeps answers per deployment**, and a project's cache can be purged from the
  dashboard with `*`. That is the step after a model release.
- **Render deploys the branch the Blueprint was created from** when `render.yaml` names none,
  and a service's region cannot be changed after it is created.

### Limits

- **No host was used.** Every dashboard step in the guide is from documentation.
- **A tenth of a CPU.** Start-up took 1.5 s here on a whole M2 core and 43 to 47 s in a
  container limited to a tenth of one. Render's own figure is not known, and neither is whether
  its health check waits that long without help.
- **Storage is tight.** 880,088,755 bytes of a 1 GB allowance, as PostgreSQL counts it here.
  How Neon counts the same database, and how it counts the changes an import of that size
  makes, has not been tested. A second model version does not fit.
- **A restart is not a suspend.** The recovery test closes connections cleanly. If Neon's proxy
  leaves a connection hanging instead of closing it, the pre-ping would wait, and that case was
  not produced.
- **Transfer was not measured.** The guide says the day-long copies at Vercel protect Neon's
  5 GB a month. No figure for the bytes a page pulls from the database was taken.

### Reproduce

```bash
# The serving files, from a version trained on this machine
python -m scripts.export_serving_model --version v1-4755c6c4a49d --output deploy/model

# The API as the host runs it, against a database that holds the build and the version
export DATABASE_URL=postgresql+psycopg://impactai@127.0.0.1:55432/impactai
ARTIFACT_DIR=deploy/model CDN_CACHE_SECONDS=86400 STORE_COACH_REPORTS=false PORT=10000 \
  sh -c 'exec uvicorn backend.app.main:app --host 127.0.0.1 --port ${PORT:-8000}'
curl -s -o /dev/null -D - http://127.0.0.1:10000/api/overview    # both cache headers
curl -s -o /dev/null -D - http://127.0.0.1:10000/health          # neither

# The frontend as Vercel builds it
cd frontend && VERCEL=1 npm run build && ls .next/standalone     # no such directory
PLAYWRIGHT_CHANNEL=chrome npm run test:e2e
cd ..

# The image as the host runs it. Check free disk space first: the import needs about 2 GB.
docker compose build
docker network create check
docker run -d --name check-db --network check --shm-size 256m -p 127.0.0.1:55433:5432 \
  -e POSTGRES_DB=impactai -e POSTGRES_USER=impactai -e POSTGRES_PASSWORD=check \
  postgres:17 -c max_wal_size=512MB
export DATABASE_URL=postgresql+psycopg://impactai:check@127.0.0.1:55433/impactai
alembic upgrade head
python -m scripts.import_data --observations data/normalized
python -m scripts.import_data --version v1-4755c6c4a49d
docker run -d --name check-api --network check --memory=512m --memory-swap=512m --cpus=0.1 \
  -e PORT=10000 -e ARTIFACT_DIR=/app/deploy/model -e CDN_CACHE_SECONDS=86400 \
  -e STORE_COACH_REPORTS=false -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 \
  -e DATABASE_URL=postgresql+psycopg://impactai:check@check-db:5432/impactai \
  -p 127.0.0.1:10000:10000 impactai-api
until curl -sf http://127.0.0.1:10000/ready >/dev/null; do sleep 1; done   # time this
docker exec check-api sh -c 'grep VmHWM /proc/1/status; cat /sys/fs/cgroup/memory.peak \
  /sys/fs/cgroup/memory.events; grep -E "^(anon|file) " /sys/fs/cgroup/memory.stat'
docker rm -f -v check-api check-db && docker network rm check
```

### What changed and why

**Problem.** The project ran on one machine only. Three things stood between it and a free
host. The API refused to start without 382 MB of prediction files that it never reads. A free
API host sleeps, and the dashboard gave up on a request after 15 seconds, long before a
sleeping API could answer. And nothing limited what a public site would write to, or pull
from, a database with a 1 GB and 5 GB allowance.

**What was added.**
- [`backend/app/services/artifacts.py`](../backend/app/services/artifacts.py): the loader the
  API uses. [`scripts/export_serving_model.py`](../scripts/export_serving_model.py) and
  [`deploy/model/`](../deploy/model/README.md): the files it serves on a host.
- Two settings in [`backend/app/core/config.py`](../backend/app/core/config.py):
  `CDN_CACHE_SECONDS` and `STORE_COACH_REPORTS`. Connections are recycled after 240 seconds in
  [`database.py`](../backend/app/core/database.py).
- [`backend/Dockerfile`](../backend/Dockerfile) listens on `$PORT`, copies `deploy/model` and
  compiles the standard library and the app when it is built;
  [`render.yaml`](../render.yaml) describes the service and gives the math libraries one
  thread.
- The dashboard builds on Vercel without the standalone output
  ([`next.config.ts`](../frontend/next.config.ts)), waits 90 seconds for an answer
  ([`lib/api.ts`](../frontend/lib/api.ts)) and says so after four
  ([`shell.tsx`](../frontend/components/shell.tsx)).
- Tests: [`test_serving_artifacts.py`](../backend/tests/test_serving_artifacts.py), two tests
  in [`test_served_build.py`](../backend/tests/test_served_build.py), and one browser test in
  [`reliability.spec.ts`](../frontend/tests/reliability.spec.ts).
- [`docs/deploy.md`](deploy.md).

**Decisions and alternatives.**
- **A second loader in `backend/`, not a change to the training loader.**
  - The training loader requires and hashes every file of a version. It is one of the files the
    version name is computed from, so making the prediction files optional there would have
    renamed the released version without changing a single weight.
  - The serving loader keeps the checks that matter to a server: a file whose hash differs is
    refused before it is opened, and so are a version that does not match its directory and a
    manifest that names a path outside it. The importer still runs the full check, because it
    is the one that reads the predictions.
  - It verifies `feature-schema.json` although the API takes the schema from the bundle and
    never opens that file. It is small, and it is the readable copy of what the bundle holds.
  - It would be the wrong design if the API began reading another file of the version. That
    file would be read unchecked unless it is added to the list.
- **The model files are committed.**
  - A free host builds from the repository and keeps no disk. The alternatives were a download
    at build time from some storage, which needs an account, an address and its own check, or
    Git LFS, which adds a quota. 7.7 MB in Git needs neither.
  - Every later release adds its bundle to the repository's history for good. That is
    acceptable at this size and would not be at ten times it.
- **The API sets the cache headers, and sets two.**
  - `CDN-Cache-Control` is for the CDN, a day. `Cache-Control` is for the browser, a minute, so
    that after a release and a purge no visitor keeps an old answer for long.
  - Only a 200 to a `GET` under `/api` gets them. An error, `/health`, `/ready` and every
    `POST` do not, so a failure is never kept.
  - The alternative was to set headers in Vercel's configuration. That ties the rule to one
    host and cannot tell a 200 from a 503.
  - It is wrong the moment an answer depends on who asks. Nothing does today: there are no
    accounts.
- **Coach reports are not stored on the host, instead of being capped.**
  - The table grows by one row per performance asked for, and there are 273,800 performances.
    A cap or an expiry would need a job to enforce it. Not storing needs nothing.
  - The price is computing each report again. In the benchmark run here that was a p50 of
    6.4 ms alone and 23.1 ms with eight clients, on a laptop core.
  - It would be the wrong choice with the optional language model turned on, where a report
    costs a paid request. The setting stays on by default for that reason.
- **Recycle connections, and keep testing them.**
  - `pool_pre_ping` was already on and is what repairs a dead connection. Recycling at 240
    seconds, under Neon's five minutes, means the API rarely holds one that old in the first
    place.
  - The alternative, a new connection per request, pays for a new TLS connection to the
    database on every request.
- **One line, in the shared layer, after four seconds.**
  - Every page fetches through one function. It counts requests that have been pending for
    four seconds, and the page frame shows the line while the count is above zero. No page was
    changed, and no page can forget it.
  - The timeout went from 15 to 90 seconds. Retrying every 15 seconds instead would have sent
    a waking API several copies of each request.
  - The cost is that a request which is truly stuck now takes 90 seconds to say so.
- **A release goes to a new database.**
  - One version's predictions and summaries are 573 MB of the 880. Two do not fit in 1 GB, and
    the importer cannot remove a version. Neon's free plan allows many projects, so the guide
    imports the new version into a second one and switches the address.
- **The image compiles its Python files when it is built, and the host runs one math thread.**
  - The start was measured at the host's share of a CPU before anything was changed: about a
    minute, of which 40 s was importing code. Two causes were found by counting compiled files
    in the image and threads in the process, and each change was timed alone and with the
    other.
  - Compiling at build time keeps `PYTHONDONTWRITEBYTECODE`. Dropping that setting instead
    would let Python write the files at the first start, but a free host does not keep its
    disk, so every new instance would compile them again.
  - Importing pandas and SciPy only when first needed was not tried. The model bundle needs
    them to load, and loading happens at start.
  - A service that pings the site to keep it awake would hide the start instead of shortening
    it, and it would use more of Neon's compute hours than the free plan has.
  - The thread settings are in `render.yaml` and not in the image, so a machine with whole
    CPUs is not held to one thread by default.
  - What is not known: 45 s is Docker's limit on this laptop. On the host the figure can be
    better or worse, and the first measurement to take after deploying is this one.

**What can fail.**
- **The image.** It builds and runs on this machine, which is arm64. Render builds it for its
  own machines, and that build has not been seen. The repository's CI builds it on every push.
- **A slow start.** One start of three took 98 s at a tenth of a CPU. The dashboard gives up on
  a request after 90 s and shows its retry control, and the retry finds the API awake.
- **Stale answers after a release.** Vercel serves the old version's numbers for up to a day
  unless its cache is purged. Nothing does that automatically. The guide lists it as a step.
- **Traffic that skips Vercel.** The API's address is public. A script that calls it directly
  gets no copies and pulls every byte from Neon. There is no rate limit and no secret between
  Vercel and the API.
- **The database and the image out of step.** If the image names a version the database does
  not hold, every data endpoint answers 503 and says which import is missing. That is the
  intended failure, and it is the state of the site for the minutes between the two deploys of
  a release.
- **Keeping the site awake.** `/health` queries the database. A monitor that pings the site
  all month would keep both awake and use more compute hours than Neon's free plan includes.
- **A changed file in `deploy/model`.** The API refuses to start. The hashes catch corruption
  and a swapped file. They are not signatures: someone who can change the bundle in the
  repository can change the manifest beside it.

**Interview questions you should be able to answer**

1. *The API used to verify every file of a model version and now verifies four. What was
   given up?*
   - Nothing the API relies on. It reads the bundle and two reports from disk; the predictions
     reach it through the database, and the importer, which reads those files, still checks
     every hash and that the version was trained on the imported build.
   - What is gone is a second check of the prediction files at every API start. It cost a read
     of 382 MB each time. With those files out of the system's cache the API took 7.67 s to
     become ready here, against 1.7 s with them in it. It also made the files a requirement of
     a process that never opens them.
   - The check that remains is tested: a changed bundle, a changed report, a missing hash, a
     version in the wrong directory and a path outside the directory are each refused before
     anything is deserialized.
   - The limit: the hashes come from a manifest stored beside the files. They detect an
     accident, not an attacker with write access to the repository.
2. *How does a page load without waking the API, and what goes wrong with that?*
   - The dashboard's host forwards `/api/*` to the API. A successful `GET` comes back with
     `CDN-Cache-Control: max-age=86400`, so the host keeps it for a day and answers the next
     visitor itself. The data only changes when a new build or model is imported, so a day is
     safe between releases.
   - What goes wrong is the release. The old answers stay for up to a day, so the release
     steps end with a purge. A browser keeps an answer for a minute.
   - What it does not cover: the two `POST` endpoints, an address nobody has asked for yet, and
     anyone who calls the API directly.
   - What was proved is the header logic, by tests and against a running API. That Vercel
     honours it was read in its documentation, not observed.
3. *A visitor arrives when the API and the database are both asleep. What happens, step by
   step, and what of that have you seen?*
   - The page frame comes from the dashboard's host at once. A request for data that the host
     has no copy of is forwarded to the API's host, which starts the container; the API loads
     7.7 MB of model files; its first query opens a connection, which wakes the database.
   - After four seconds the page shows one line saying the API is starting. It keeps waiting
     up to 90 seconds, under the 120 the dashboard's host allows.
   - Seen here: the line, in a browser test with a held response; the API starting from
     `deploy/model` in 1.5 s natively and in 43 to 47 s in a 512 MB container held to a tenth
     of a CPU; and the API answering 200 on the first request after its database was restarted
     with open connections, where an engine without the pre-ping raised an error.
   - That start was about a minute before two changes. The image compiled Python's standard
     library from source at every start, and the math libraries started 14 threads the API
     never uses.
   - Not seen: any of it on the hosts. The minute it takes Render to start a container, its
     processor, and Neon's wake-up are from documentation.

---

## Deployed: Vercel, Render and Neon (2026-12-09)

The project runs at <https://impactai-hazel.vercel.app>. The dashboard is on Vercel, the API on
Render at <https://impactai-api.onrender.com>, and the database on Neon, all on free plans. This
entry records what was measured on the hosts, and the request limits added the same day. The
steps are in the [deployment guide](deploy.md).

### Setup

| | |
|---|---|
| Git SHA | `e5ee9711fbe8`, deployed on both hosts, no uncommitted changes to tracked files |
| Date | 2026-12-09 (US Eastern); the benchmark ran 2026-12-10, 01:11 UTC |
| Database | **PostgreSQL 18.7**, Neon free plan, AWS us-east-1. Local development and CI use PostgreSQL 17 |
| API | Render free web service, region `virginia`, a tenth of a CPU and 512 MB, uvicorn, 1 worker, built from [`backend/Dockerfile`](../backend/Dockerfile) |
| Dashboard | Vercel, built from `frontend/`, forwarding `/api/*` to the API |
| Client | The development machine (Apple M2, 8 GiB, macOS 27.0, on battery) over a home internet connection. Every latency below includes that connection |
| Raw result | [`bench/results/2026-12-10T011155Z-e5ee9711fbe8.json`](../bench/results/2026-12-10T011155Z-e5ee9711fbe8.json) |

### Result

**The import.** Sent from the development machine to Neon, the dataset import took 86.2 s
(45.8 s to a database on the same machine). The model version's import was not timed. The
database then measured 880,238,592 bytes, against Neon's limit of 1 GB.

**Waking from sleep: 47.3 s.** After the API had gone more than 15 minutes without a request,
one `GET /health` took 47.26 s, nearly all of it waiting for the first byte. The `/ready` that
followed took 3.07 s and a players listing after that 0.16 s. This is one wake-up, not a
distribution. The local container held to a tenth of a CPU had taken 43 to 47 s to become
ready, so the estimate held. The dashboard waits 90 s.

**Latency, awake.** 50 measured requests per endpoint after 3 warmup requests, one client,
sent straight to the API's address, with the request limits switched off for the run. No
request failed.

| Endpoint | p50 ms | p95 ms | max ms |
|---|---:|---:|---:|
| GET /api/overview (cached) | 48.5 | 65.4 | 82.8 |
| GET /api/matches | 54.8 | 69.5 | 80.2 |
| GET /api/matches?season=2021&tournament=challengers | 74.5 | 85.2 | 103.2 |
| GET /api/tournaments | 74.4 | 90.8 | 107.4 |
| GET /api/matches/207219 | 49.7 | 1068.0 | 1664.8 |
| GET /api/matches/207219/players | 64.2 | 75.7 | 90.1 |
| GET /api/matches/207219/rounds | 56.1 | 75.8 | 89.2 |
| GET /api/players | 55.8 | 71.8 | 79.2 |
| GET /api/players?season=2021 | 54.2 | 66.2 | 67.6 |
| GET /api/players?season=2026 | 55.0 | 82.8 | 134.7 |
| GET /api/players/9801 | 65.3 | 84.0 | 152.4 |
| GET /api/players/9801/matches | 88.3 | 108.8 | 118.9 |
| GET /api/players/9801/impact | 68.5 | 89.4 | 818.0 |
| GET /api/players/9801/trends | 70.1 | 81.0 | 86.0 |
| GET /api/players/1139/peer-ranges | 48.1 | 56.3 | 79.1 |
| GET /api/players/41694 | 58.6 | 66.1 | 80.8 |
| GET /api/agents | 48.6 | 62.9 | 70.7 |
| GET /api/models | 45.0 | 57.4 | 62.1 |
| GET /api/models/metrics | 65.3 | 96.4 | 107.1 |
| GET /api/analysis/global-features | 48.9 | 64.0 | 82.3 |
| POST /api/analysis/round | 199.3 | 212.3 | 383.3 |
| POST /api/analysis/round (with economy) | 198.8 | 289.5 | 347.7 |
| POST /api/analysis/coach | 71.0 | 86.2 | 102.0 |

With 50 requests, the p99 the script prints is the slowest request, so the table gives it as
the maximum. Endpoints that read no data answer in about 45 to 50 ms, which is the floor the
connection and the hosts' proxies set. A round estimate takes about 200 ms; in the local
container at a tenth of a CPU it had taken about 500 ms. `GET /api/matches/207219` had a few
slow requests, up to 1.66 s, with a median like its neighbours'; the cause was not looked for.

**Request limits, on the live API.** With the limits on (20 compute requests per caller in 60
seconds), 22 coaching requests sent in a row to the API's address got 200 twenty times and then
429 twice, with `Retry-After: 54` and `Cache-Control: no-store`. Two more sent from the same
machine through the dashboard's address were also refused, so the API counts a visitor under
the same address either way. During that minute `/health` and a `GET` under `/api` answered
200. A request sent to the API's address with a made-up `X-Forwarded-For` was accepted.

**The site.** Each page of the dashboard, one player, one match and one coaching report
answered through the dashboard's address, and a repeated `GET /api/overview` came back with
`x-vercel-cache: HIT`.

### What this does not show

- **Load.** One client, 1,219 requests. The 69,000-request benchmark with 8 clients was not
  run against the hosts: it would use the database's transfer allowance to measure a tenth of
  a CPU, and the limits exist so that the hosted API never sees that load.
- **A visitor's latency.** These requests skipped Vercel. A page served from Vercel's copies
  is faster, and a visitor far from Virginia is slower.
- **The wake-up's spread.** One measurement. A local start took 98 s once in three.
- **Neon's own sleep.** Whether the database was asleep at the wake-up was not checked.
- **Render's automatic deploys.** The push of `e5ee971` did not start a deploy on Render; the
  deploy was started through Render's API. The service was created through that API without
  Render's GitHub connection, which is the likely cause and was not confirmed.

### Reproduce

```bash
# Wake-up: after 15 minutes without a request to the API
curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" https://impactai-api.onrender.com/health

# Latency. Set the four RATE_LIMIT_* values to 0 on the host and redeploy first, and set them
# back afterwards: the run sends more requests than the limits allow.
python -m scripts.bench_api --base-url https://impactai-api.onrender.com \
  --warmup 3 --requests 50 --concurrency 1 --timeout 60 --database "..." --server "..."

# The limits: the 21st request in a minute answers 429
for i in $(seq 1 22); do curl -s -o /dev/null -w "%{http_code} " -X POST \
  https://impactai-api.onrender.com/api/analysis/coach -H 'content-type: application/json' \
  -d '{"player_id": 9801, "game_id": 283296}'; done
```

### What changed and why

**Problem.** A public address with a tenth of a CPU behind it. One script in a loop could keep
the two model endpoints busy, and every request it sent would pull rows from a database with a
monthly transfer allowance.

**What was added.**
- [`backend/app/core/rate_limit.py`](../backend/app/core/rate_limit.py): counts requests in
  windows of 60 seconds, per caller address and for all callers together.
- A middleware in [`backend/app/main.py`](../backend/app/main.py) that answers 429 with
  `Retry-After` before any query runs, and four `RATE_LIMIT_*` settings, off by default.
- Tests in [`test_rate_limit.py`](../backend/tests/test_rate_limit.py).
- The hosted values in [`render.yaml`](../render.yaml): 120 reads and 20 compute requests per
  caller, 300 and 60 in total.

**Decisions and alternatives.**
- **Counted in the API's memory, not in Redis or the database.** The hosted API is one
  process, so one dictionary sees every request. A shared store would be needed with a second
  process, and it would be another free service with its own limits. The cost: the counts
  start again whenever the service restarts or wakes.
- **A total as well as a per-caller limit.** The caller's address is the first entry of
  `X-Forwarded-For`, and a caller who reaches the API directly can write that header. The
  total does not depend on the header, so it holds against that caller and against many
  callers at once.
- **Fixed windows, not a sliding window or a token bucket.** A window is two numbers per
  caller. A caller can send up to twice the limit across the boundary between two windows; the
  totals leave room for that.
- **A library was not used.** The need was two counters and a header; the code is about a
  hundred lines, and adds no dependency to an image that starts on a tenth of
  a CPU.
- **Memory is bounded.** At most 10,000 callers are remembered. Past that, finished windows
  are dropped, and then every per-caller window, while the totals are kept.
- **The totals were set from the local container**, about 0.5 s for a round estimate at a
  tenth of a CPU, so 60 a minute is half of what the API could finish. The hosted API measured
  about 0.2 s, so the totals are more cautious than they need to be. They were left as set.

**What can fail.**
- **One caller can use up the total.** With made-up addresses sent straight to the API, a
  caller is held only by the total, and while it uses the total other visitors are refused.
  A secret that only the dashboard's host sends closes this; it was added later the same day
  (see the note below).
- **Visitors behind one address share a limit.** A campus or an office counts as one caller.
- **A restart forgets the counts.**

**Interview questions you should be able to answer**

1. *Where does the limiter get the caller's address, and why is that not enough by itself?*
   - From the first entry of `X-Forwarded-For`. Through the dashboard's host that is the
     visitor: requests sent directly and through the dashboard from one machine were counted
     together on the live API.
   - A caller who skips the dashboard writes the header itself. A forged address was accepted
     on the live API.
   - So a second limit counts everyone together and does not read the header. It protects the
     API's processor; it does not protect one visitor from another.
2. *Why is counting in memory acceptable here, and when does it stop being so?*
   - There is one process on one machine, so its memory sees every request, and losing the
     counts at a restart only opens a window of at most a minute.
   - With two processes each would count on its own, and a caller would get twice the limit.
     Then the counts belong in a store all of them share.
3. *You measured the hosted API with its limits switched off. What does that make of the
   numbers?*
   - They are the API's latency for one client at a time, 50 requests an endpoint, from one
     laptop over a home connection. They are not what a visitor sees through the dashboard's
     host, and not behaviour under load.
   - The limiter adds a dictionary lookup to a request, which a 45 ms floor hides. That it
     refuses the 21st request was tested separately, with the limits on.

### Note added later on 2026-12-09: an origin secret

Commit `aa65800` makes the API refuse a request under `/api` that does not carry a secret
header, and [`frontend/vercel.json`](../frontend/vercel.json) makes Vercel send it. With the
secret set on both hosts:

| Request | Answer |
|---|---|
| `GET` and `POST` to the API's address, no header | 403 |
| `GET` to the API's address, wrong header | 403 |
| `/health` at the API's address | 200 |
| `GET` (not yet copied by Vercel) and `POST` through the dashboard | 200 |
| `POST` through the dashboard, visitor sends a wrong `X-Origin-Secret` | 200: Vercel replaces it |
| 21 `POST`s through the dashboard in a minute | 200 eighteen times after two earlier ones, then 429 |
| A further `POST` through the dashboard with a made-up `X-Forwarded-For` | 429: Vercel writes that header itself |

So the forged address that was accepted earlier in this entry is now refused both ways: sent
directly it has no secret, and sent through the dashboard it is overwritten. The latency table
above was measured before this, straight at the API's address; the same run now needs the
header or the check switched off. The steps and the order to set the two values in are in the
[deployment guide](deploy.md#origin-secret).

### Note added later on 2026-12-09: the API is kept awake

Commit `2831633` adds a scheduled workflow that requests `/health` every 10 minutes
(`.github/workflows/keep-awake.yml`, since removed; see the end of this note), so a visitor normally does not meet
the 47 s wake-up measured above. `/health` no longer queries the database, so the ping leaves
Neon free to sleep; `/ready` is the check that reads it.

| What | Result |
|---|---|
| The workflow, started by hand | `/health` answered 200 in 0.137 s |
| Neon's state with the API awake and Render's health check running, no data request for six minutes | `active`, then `idle` (asleep) |
| `/health` with the database asleep | 200 in 0.22 s, and the database stayed `idle` |
| First data request through the dashboard with the database asleep | 200 in 1.37 s |
| The next two, different pages | 0.25 s and 0.25 s |

So a visitor who arrives after a quiet period waits about a second longer for the first data,
where a sleeping API cost 47 s. This is one wake-up of the database. Not seen yet: the schedule
running by itself (no scheduled run had started 15 minutes after the workflow was pushed), how
late GitHub runs it, and Neon's compute hours at the end of a month. Render gives a workspace
750 free instance hours a month, and a month has at most 744.

**Later the same night the workflow was replaced by an uptime monitor.** GitHub started no
scheduled run in the 60 minutes after the workflow was pushed, and a request 35 minutes after
the push took 42.3 s: the API had slept. An UptimeRobot monitor on `/health`, every five
minutes, was set up by the owner. With no other request sent for 24 minutes, `/health` then
answered in 0.16 s, GitHub had still run nothing, and Neon reported the database `idle`, last
active 42 minutes earlier. The workflow file was removed.

### Note added later on 2026-12-11: what search engines are told

Read from the hosted site on 2026-12-11, before any change:

| What | Found |
|---|---|
| `/robots.txt`, `/sitemap.xml`, `/favicon.ico` | 404 each |
| The title of the home page, the five sections and one player's page | the same on all seven: "ImpactAI — Performance Intelligence" |
| The description of the home page, two sections and one player's page | the same on all four |
| A canonical address, link-preview tags, structured data | none |
| The project's other two Vercel addresses | a redirect to Vercel's sign-in, with `X-Robots-Tag: noindex` |

So a search engine was given one title for every page, with no word in it naming the game,
and no list of the site's pages.

Commit `d761aa6` gives each page its own title, description and canonical address in the HTML
the server sends, and adds `robots.txt`, a sitemap of the six sections, an icon and the site's
name as structured data. Next.js takes a page's metadata from a server file only, so each
route's `page.tsx` became a small server file and the page itself moved, unchanged, to
`view.tsx` beside it. Earlier entries in this log name `page.tsx` for code that is now in
`view.tsx`. What is served, and the two settings, are in the
[deployment guide](deploy.md#search-engines).

| Check, on the development machine | Result |
|---|---|
| [`search-engines.spec.ts`](../frontend/tests/search-engines.spec.ts): six tests, each on the desktop and the phone project | 12 passed |
| The whole browser suite, `PLAYWRIGHT_CHANNEL=chrome npm run test:e2e` | 94 passed in 1.5 minutes |
| Five mistakes planted one at a time: a player's page naming the list as its address; `robots.txt` closing `/api`; a section left out of the sitemap; an address written out where `SITE_URL` belongs; the ownership code not passed on | each made a test fail (the fourth made three fail), and the file was put back |
| A production build made and started with `SITE_URL=https://example.org/` and an ownership code | `robots.txt`, the six sitemap addresses, the canonical address of five pages and the structured data all gave `https://example.org`, and each of the five pages carried the code |

The tests start the server with an address of their own, `https://site.test`, and not the
hosted one. A pass therefore shows that every address a page gives comes from the setting.
It does not show the hosted site's default; the three commands under **Check** in the
deployment guide do, once the commit is deployed.

**On the hosts, after the commit was deployed the same day.** `robots.txt` allowed everything
and named the sitemap, and the sitemap listed the six addresses under the hosted one. The home
page, the five sections, one player's page and one map's page each gave a title of their own
and their own canonical address; `/players?agent=jett` gave the title and the address of
`/players`. An address with no page answered 404 with `noindex`, `/icon.svg` answered 200, the
home page answered without an `X-Robots-Tag`, and a data request through the site answered 200.

**What this does not show.** Whether any search engine lists the site, or where. On this date
the owner began registering the site with Google Search Console, and the file Google gave to
prove ownership was added to `frontend/public` with this paragraph, with a seventh test that
the file is served as it was given (the whole suite: 96 passed). Nothing here records whether
Google accepted it, and nothing measures a position in the results or how many visitors
arrive from a search. The titles and descriptions say what each page contains; where
a page appears also depends on which other sites link to it.

### Note added later on 2026-12-11: a browser test that failed now and then

CI failed on commit `7ac7b7e` in one browser test, "coaching rejects an unexpected successful
response". The same test had failed once before, on `1b83bc2`, and passed when run again.

The trace CI kept for the failed test shows why. The test opens the coach page and clicks
"Analyze performance" at once. The request that click sent was aborted 2 ms after it started,
before the page had sent its own first two data requests, and the page then showed
"Preparing evidence…" until the test gave up.

The cause was in the page, and only in development, which is how the tests run it. In
development React mounts a component, runs its effects, runs their cleanups and runs the
effects again, to expose an effect that cannot be repeated. The coach page had one: it did
nothing when it ran and aborted the request in flight when it was cleaned up. A click that
React handled after the page was drawn but before its first effects ran started a request,
the cleanup then aborted it, and because the page was still there nothing ever cleared its
waiting state. A production build does not repeat effects. The same forced order was tried on
one, and the page showed the answer, so a visitor to the hosted site could not meet this.

The abort now waits a microtask and happens only if the component has not been set up again by
then ([`coach/view.tsx`](../frontend/app/coach/view.tsx)). It was checked with a throwaway
test that slowed React's scheduler and clicked the button the moment it was drawn: without the
change the request was aborted and the page stayed waiting, and with it the page showed the
answer. That test read React's private fields, so it was not kept. What is kept is a test that
the request is still aborted when its page really goes away, "choosing another player aborts
the coaching request still in flight", which fails when the abort is taken out. The whole
suite: 98 passed.

Not done: the other tests were not searched for clicks made before a page has settled. This
was the only effect in the frontend whose cleanup undid something a click had started.
