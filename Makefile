COMPOSE ?= docker compose
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
BASE_URL ?= http://127.0.0.1:8000
DB_USER ?= $${POSTGRES_USER:-impactai}
DB_NAME ?= $${POSTGRES_DB:-impactai}
DB_PASSWORD ?= $${POSTGRES_PASSWORD:-impactai}
# On macOS, keep the machine awake while measuring (-s needs AC power; a closed lid on battery
# still sleeps, which bench_api detects and reports).
KEEP_AWAKE ?= $(if $(shell command -v caffeinate 2>/dev/null),caffeinate -is)

.PHONY: bench bench-up bench-down explain-players

# These targets measure the Docker Compose stack. They need two things that `make` does not do:
#   1. The Compose database holds an import of the VCT build and of a model version:
#        export DATABASE_URL=postgresql+psycopg://$(DB_USER):$(DB_PASSWORD)@127.0.0.1:5432/$(DB_NAME)
#        python -m scripts.import_data --observations data/normalized
#        python -m scripts.import_data --version VERSION --activate
#      A database volume made for the earlier dataset is refused by the migration; the api
#      service then never becomes ready and `bench-up` fails.
#   2. ml/artifacts/current.json names that model version. `--activate` writes it, and the api
#      service reads ./ml/artifacts.
# bench/endpoints.toml holds IDs of the VCT build, so a run against any other data fails its
# requests. To measure an API started without Compose, call scripts.bench_api and
# scripts.api_footprint directly: docs/development.md, "API latency and footprint".
define BENCH_NEEDS

The Compose api service did not become ready. `make bench` and `make explain-players` need the
Compose database to hold a VCT import and ml/artifacts/current.json to name the model version
imported into it. See the comment at the top of the Makefile and docs/development.md, "Setup".
Server output: $(COMPOSE) logs api

endef
export BENCH_NEEDS

## Start PostgreSQL and the API from the current checkout; wait until /ready passes.
bench-up:
	$(COMPOSE) up -d --build --wait --wait-timeout 600 db api || { echo "$$BENCH_NEEDS" >&2; exit 1; }

## Measure API latency against the Docker Compose PostgreSQL stack.
bench: bench-up
	$(KEEP_AWAKE) $(PYTHON) -m scripts.bench_api --base-url $(BASE_URL) \
		--database "PostgreSQL $$($(COMPOSE) exec -T db psql -U $(DB_USER) -d $(DB_NAME) -tAc 'SHOW server_version') (Docker Compose db service on the same machine as the client)" \
		--server "Docker Compose api service: uvicorn, 1 worker, same machine as the client" \
		--docker-resources "$$(docker info --format '{{.NCPU}} CPUs, {{.MemTotal}} bytes memory')"

bench-down:
	$(COMPOSE) stop api db

## Capture EXPLAIN (ANALYZE, BUFFERS) for GET /api/players on the Compose PostgreSQL database,
## for the model version named in ml/artifacts/current.json.
## Usage: make explain-players OUT=docs/perf/players.txt [EXPLAIN_ARGS="--season 2021"]
##        make explain-players EXPLAIN_ARGS=--compare-live   # served rows against a fresh aggregation
explain-players: bench-up
	DATABASE_URL="postgresql+psycopg://$(DB_USER):$(DB_PASSWORD)@127.0.0.1:5432/$(DB_NAME)" \
		$(PYTHON) -m scripts.explain_players $(if $(OUT),--output $(OUT)) $(EXPLAIN_ARGS)
