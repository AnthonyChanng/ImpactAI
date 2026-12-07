COMPOSE ?= docker compose
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
BASE_URL ?= http://127.0.0.1:8000
DB_USER ?= $${POSTGRES_USER:-impactai}
DB_NAME ?= $${POSTGRES_DB:-impactai}

.PHONY: bench bench-up bench-down

## Start PostgreSQL and the API from the current checkout; wait until /ready passes.
bench-up:
	$(COMPOSE) up -d --build --wait --wait-timeout 600 db api

## Measure API latency against the Docker Compose PostgreSQL stack.
bench: bench-up
	$(PYTHON) -m scripts.bench_api --base-url $(BASE_URL) \
		--database "PostgreSQL $$($(COMPOSE) exec -T db psql -U $(DB_USER) -d $(DB_NAME) -tAc 'SHOW server_version' | tr -d '[:space:]') (Docker Compose db service on the same machine as the client)" \
		--server "Docker Compose api service: uvicorn, 1 worker, same machine as the client" \
		--docker-resources "$$(docker info --format '{{.NCPU}} CPUs, {{.MemTotal}} bytes memory')"

bench-down:
	$(COMPOSE) stop api db
