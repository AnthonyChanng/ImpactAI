"""Request limits: per caller and for everyone together, off unless a host sets them."""

import logging
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient

from backend.app import main
from backend.app.core.config import settings
from backend.app.core.rate_limit import WINDOW_SECONDS, RateLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_a_caller_is_refused_after_its_limit_and_allowed_in_the_next_window():
    clock = Clock()
    limiter = RateLimiter(clock)
    assert [limiter.retry_after("reads", "a", 3, 0) for _ in range(3)] == [0, 0, 0]
    clock.now += 20
    assert limiter.retry_after("reads", "a", 3, 0) == WINDOW_SECONDS - 20
    # Another caller, and the same caller's other kind of request, have their own counts.
    assert limiter.retry_after("reads", "b", 3, 0) == 0
    assert limiter.retry_after("compute", "a", 3, 0) == 0
    clock.now += 40
    assert limiter.retry_after("reads", "a", 3, 0) == 0


def test_the_total_limit_holds_across_callers_and_a_refusal_is_not_counted():
    clock = Clock()
    limiter = RateLimiter(clock)
    assert [limiter.retry_after("compute", name, 2, 3) for name in "abc"] == [0, 0, 0]
    assert limiter.retry_after("compute", "d", 2, 3) > 0
    # "a" was refused by its own limit before, so those refusals used none of the total.
    limiter = RateLimiter(clock)
    assert [limiter.retry_after("compute", "a", 1, 3) > 0 for _ in range(5)] == [False] + [True] * 4
    assert [limiter.retry_after("compute", name, 1, 3) for name in "bc"] == [0, 0]


def test_zero_is_no_limit():
    limiter = RateLimiter(Clock())
    assert all(limiter.retry_after("reads", "a", 0, 0) == 0 for _ in range(1000))
    assert limiter.counter.windows == {}


def test_made_up_callers_do_not_grow_memory_or_escape_the_total():
    clock = Clock()
    limiter = RateLimiter(clock, max_keys=50)
    refused = sum(limiter.retry_after("reads", f"caller-{n}", 5, 200) > 0 for n in range(1000))
    assert refused == 800
    assert len(limiter.counter.windows) <= 50


@pytest.fixture
def client(monkeypatch, tmp_path):
    # No release pointer in this directory, so the application starts without a model.
    monkeypatch.setattr(settings, "artifact_dir", tmp_path)
    monkeypatch.setattr(main, "rate_limiter", RateLimiter())
    with TestClient(main.app) as client:
        yield client


def test_requests_are_not_limited_unless_a_host_sets_limits(client):
    assert {client.get("/api/unknown").status_code for _ in range(50)} == {404}


def test_the_api_answers_429_with_the_time_to_wait(client, monkeypatch, caplog):
    monkeypatch.setattr(settings, "rate_limit_client_reads", 2)
    caller = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}
    assert [client.get("/api/unknown", headers=caller).status_code for _ in range(2)] == [404, 404]
    with caplog.at_level(logging.WARNING, logger="backend.app.main"):
        response = client.get("/api/unknown", headers=caller)
    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= WINDOW_SECONDS
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["error"]["message"].startswith("Too many requests. Try again in ")
    assert "refused for 203.0.113.7" in caplog.text
    # The first address in the header is the caller: another one is not held back.
    other = {"X-Forwarded-For": "203.0.113.8, 10.0.0.1"}
    assert client.get("/api/unknown", headers=other).status_code == 404


def test_reads_and_compute_are_limited_separately_and_health_never(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_client_compute", 1)
    monkeypatch.setattr(settings, "rate_limit_total_reads", 1)
    assert client.post("/api/analysis/unknown", json={}).status_code == 404
    assert client.post("/api/analysis/unknown", json={}).status_code == 429
    assert client.get("/api/unknown").status_code == 404
    assert client.get("/api/unknown").status_code == 429
    assert {client.get("/health").status_code for _ in range(5)} == {200}


def test_with_an_origin_secret_only_the_proxy_reaches_the_api(client, monkeypatch):
    monkeypatch.setattr(settings, "origin_secret", "s3cret")
    monkeypatch.setattr(settings, "rate_limit_client_reads", 1)
    refused = [
        client.get("/api/unknown"),
        client.get("/api/unknown", headers={"X-Origin-Secret": "no"}),
    ]
    assert [r.status_code for r in refused] == [403, 403]
    assert (
        refused[0].json()["error"]["message"] == "This API answers requests made through the site."
    )
    assert refused[0].headers["Cache-Control"] == "no-store"
    # A refused request used none of the caller's limit, and the health check needs no secret.
    proxy = {"X-Origin-Secret": "s3cret"}
    assert client.get("/api/unknown", headers=proxy).status_code == 404
    assert client.get("/api/unknown", headers=proxy).status_code == 429
    assert client.get("/health").status_code == 200
