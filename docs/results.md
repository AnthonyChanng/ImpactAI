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
