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

## Start PostgreSQL and the API from the current checkout; wait until /ready passes.
bench-up:
	$(COMPOSE) up -d --build --wait --wait-timeout 600 db api

## Measure API latency against the Docker Compose PostgreSQL stack.
bench: bench-up
	$(KEEP_AWAKE) $(PYTHON) -m scripts.bench_api --base-url $(BASE_URL) \
		--database "PostgreSQL $$($(COMPOSE) exec -T db psql -U $(DB_USER) -d $(DB_NAME) -tAc 'SHOW server_version') (Docker Compose db service on the same machine as the client)" \
		--server "Docker Compose api service: uvicorn, 1 worker, same machine as the client" \
		--docker-resources "$$(docker info --format '{{.NCPU}} CPUs, {{.MemTotal}} bytes memory')"

bench-down:
	$(COMPOSE) stop api db

## Capture EXPLAIN (ANALYZE, BUFFERS) for GET /api/players on the Compose PostgreSQL database.
## Usage: make explain-players OUT=docs/perf/players_before.txt [EXPLAIN_ARGS=--compare-live]
explain-players: bench-up
	DATABASE_URL="postgresql+psycopg://$(DB_USER):$(DB_PASSWORD)@127.0.0.1:5432/$(DB_NAME)" \
		$(PYTHON) -m scripts.explain_players $(if $(OUT),--output $(OUT)) $(EXPLAIN_ARGS)
