> **Corrections verified against this repo on 2026-12-07. Read the one for a milestone before starting it.**
>
> - **M1:** sound as written. Endpoints are configured in TOML (`bench/endpoints.toml`, read with Python's built-in `tomllib`) instead of YAML, to avoid adding PyYAML.
> - **M2:** `GET /api/players` already paginates (`page`, `page_size` default 20, max 100; `backend/app/main.py`). Each request aggregates all 132,280 player-game rows twice (total count, then the page) and sorts by an aggregate, so keyset pagination alone will not fix it. Confirm with `EXPLAIN` before choosing a fix.
> - **M3:** a logistic-regression baseline already exists (test log loss 0.6637, `docs/evaluation.json`). The training base rate is exactly 0.5, because every training round appears from both teams' perspectives. The unbalanced Team1 win rate is 0.5819. Define B0 explicitly.
> - **M3:** buy-type difference alone (full-buy vs eco) gives held-out ROC-AUC 0.694, above the current model's 0.665. It tracks the previous round's winner (AUC 0.773) more than the current one (0.685), which fits buy-phase data rather than outcome leakage. Bank values are weak (0.519) and contain outliers (500,000). Decide whether "pre-round" includes the buy phase before building B1.
> - **M3:** keep the existing series-level bootstrap. Maps within a series are correlated, so resampling by map-game understates uncertainty.
> - **M3:** the round model has no economy or player-form features. Ablation groups that exist: score state, previous-round winner, round number/phase, map, patch, side. Run ablations on validation, since `docs/verification.md` forbids tuning on the test period.
> - **M4:** the README says redistribution rights for the dataset have not been established, and a public API redistributes it. Resolve the rights before deploying. Deployment also needs your hosting accounts.
> - **M5:** the repo has no upstream source. The data was a one-time supplied ZIP ending 2022-01-08, with no API or scraper.
> - **M6:** checked. `rounds_normalized.csv` has no per-round event timelines (no kills, plant times or players alive), so this is not feasible with this data.

# ImpactAI: Improvement Spec

Goal: turn ImpactAI from a local project into a deployed, measurable system, with results I can put on my resume and defend in an interview.

## Ground rules (read first)

1. **Work milestone by milestone, in order.** Each milestone ends with passing tests, a commit, and an entry in `docs/results.md`.
2. **Never invent numbers.** Every metric in `docs/results.md` must come from a script committed to the repo. Record the exact command, git SHA, date, hardware, and database (PostgreSQL vs SQLite).
3. **Measure before you change.** For any performance work, commit the benchmark first, record the "before" number, then make the fix and record the "after" on the same machine and data.
4. **PostgreSQL is the source of truth for performance numbers.** SQLite numbers may be recorded but must be labeled as SQLite.
5. **Teach me as you go.** After each milestone, write a short "What changed and why" section in `docs/results.md`: the problem, the alternatives considered, why this one, and 3 interview questions I should be able to answer about it. Stop and let me read it before starting the next milestone.
6. Don't break existing tests. CI must stay green on both PostgreSQL and SQLite.

---

## M1: Benchmark harness (prerequisite for everything else)

**Why:** current latency numbers are one-off `ab` runs on SQLite. I need a repeatable harness on PostgreSQL.

**Requirements**
- Add `scripts/bench_api.py` (or a `k6` script in `bench/`) that:
  - Starts against a configurable base URL.
  - Hits each endpoint in a list (config file `bench/endpoints.yaml`) with N warmup requests and M measured requests at concurrency C (defaults: 20 warmup, 500 measured, concurrency 1 and 8).
  - Reports p50 / p95 / p99 / max latency and error count per endpoint.
  - Writes JSON results to `bench/results/<date>-<sha>.json` and prints a Markdown table.
- Add `make bench` (or equivalent) that spins up the Docker Compose PostgreSQL stack, waits for health, and runs the benchmark.
- Record the baseline in `docs/results.md`.

**Done when:** one command produces a latency table against PostgreSQL, and the baseline is committed.

---

## M2: Fix the slow `GET /api/players` endpoint

**Why:** it is the one slow endpoint (p50 ≈ 522 ms, p99 ≈ 1.3 s locally on SQLite). A measured before/after fix on PostgreSQL makes a strong resume bullet.

**Requirements**
1. Run `EXPLAIN (ANALYZE, BUFFERS)` on the query behind `/api/players` in PostgreSQL. Save the plan to `docs/perf/players_before.txt`.
2. Identify the cause (full aggregation over 132K rows per request? missing index? unbounded result set?). Write it down in one paragraph.
3. Pick a fix and justify it. Candidates, roughly in order of preference:
   - **Pagination:** keyset (cursor) pagination with a `limit` (default 50, max 200) instead of returning every player. Keep the response shape backward compatible, or version it and update the frontend.
   - **Precomputed aggregates:** a `player_summary` table (or PostgreSQL materialized view) rebuilt at the end of each data import, with an index matching the default sort.
   - **Covering index** for the sort and filter columns.
4. Save the new plan to `docs/perf/players_after.txt`.
5. Re-run the M1 benchmark. **Target:** p99 < 50 ms at concurrency 8 on PostgreSQL.
6. Add a regression test asserting that the endpoint returns ≤ `limit` rows and that the query uses the intended index (an `EXPLAIN` check on PostgreSQL in CI is acceptable).

**Resume bullet this enables:** "Cut `/api/players` p99 latency from X ms to Y ms on PostgreSQL by [fix], verified with EXPLAIN ANALYZE and a committed load benchmark."

---

## M3: Honest model evaluation with real baselines

**Why:** today the model is compared only to a base-rate (≈ coin-flip) predictor, so "8.3% better log loss" sounds weak. Stronger baselines and uncertainty make the result credible.

**Requirements**
1. Create `ml/evaluate.py`, which loads the existing chronological train/test split. **Do not change the split.** Record the train and test date ranges in the output.
2. Evaluate on the 39,585-round held-out set:
   - **B0 Base rate:** constant prior from the training set.
   - **B1 Economy heuristic:** the team with the higher pre-round loadout/credits wins (probability fitted by logistic regression on that one feature).
   - **B2 Logistic regression:** on the same features as XGBoost (standardized).
   - **M Current XGBoost:** calibrated, as it exists now.
3. For every model, report log loss, Brier score, ROC-AUC, accuracy, and expected calibration error (10 bins).
4. Report 95% bootstrap confidence intervals (1,000 resamples, resampling by **map-game**, not by round, because rounds in one game are correlated) for each metric and for the difference M − B1 and M − B2.
5. Save a reliability diagram (`docs/figures/calibration.png`) and a table in `docs/results.md`.
6. Ablation: retrain with each feature group removed (economy, player form, map/side, etc.) and report the change in log loss. Save the top-5 mean |SHAP| features.
7. If XGBoost does **not** beat B2 with a CI excluding zero, say so plainly in the results. That is still a valid finding.

**Resume bullet this enables:** "Beat an economy-only baseline by X log loss (95% CI [a, b]) on 39,585 chronologically held-out rounds; top drivers were …"

---

## M4: Deploy it

**Why:** "deployed at a URL" with real usage beats any local-only number. The README currently says it is not deployed.

**Requirements**
- **Database:** a managed PostgreSQL instance (Neon, Supabase, or Railway free/hobby tier). Run Alembic migrations in the deploy step, never by hand.
- **Backend:** containerize FastAPI (multi-stage Dockerfile, non-root user, `uvicorn` with `--workers` from an env var). Deploy to Fly.io, Render, or Railway.
- **Frontend:** deploy Next.js to Vercel. API base URL comes from an env var.
- **Data load:** a one-shot job that imports the dataset into the managed DB, idempotent (safe to re-run).
- **Hardening:**
  - CORS restricted to the frontend domain.
  - Rate limiting on the `POST /api/analysis/*` endpoints (e.g. 30 req/min per IP).
  - `GET /healthz` that checks DB connectivity.
  - Secrets only in platform env vars; nothing in git.
  - Set a spending cap or alert on every paid service.
- **Observability:** structured JSON request logs with latency, and privacy-friendly analytics (Plausible, Umami, or Vercel Analytics) to count visitors.
- **CI/CD:** deploy on merge to `main` after tests pass.
- Re-run the M1 benchmark against the deployed URL and record it separately as "production, [region], [instance size]."
- Update the README with the live URL and an architecture diagram.

**Done when:** a stranger can open the URL, browse players and matches, and get a coaching report.

---

## M5 (stretch): Data freshness pipeline

**Requirements**
- Scheduled job (GitHub Actions cron or platform cron) that ingests new professional matches daily.
- Idempotent upserts keyed on natural IDs. Re-running a day must not create duplicates (add a test).
- Validation before insert: schema checks, row-count sanity checks, and rejecting matches with missing rounds. Log rejected records.
- Retrain/recalibrate weekly, and promote the new model **only** if held-out log loss doesn't regress. Record each model version's metrics in a `model_versions` table.
- **Respect the data source's terms of service and rate limits.** If the source forbids automated scraping, stop and tell me.

**Resume bullet this enables:** "Automated daily ingestion of N new matches with idempotent upserts and validation, retraining weekly behind a log-loss regression gate."

---

## M6 (stretch): Live in-round win probability

Only if the data has per-round event timelines (kills, plant time, etc.). Check first and report back before building.

- Model win probability as a function of round state (players alive per side, spike planted, time remaining, economy).
- Evaluate with the same rigor as M3 (by-game bootstrap CIs, calibration).
- Add a win-probability chart per round to the match page.
