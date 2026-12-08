"""The API benchmark harness reports observed latencies, counts errors, and records its setup."""

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts import bench_api
from scripts.bench_api import (
    ROOT,
    Endpoint,
    load_endpoints,
    markdown_table,
    measure,
    percentile,
    result_path,
    summarize,
)


def test_percentile_uses_nearest_rank_and_returns_observed_values():
    ordered = list(range(1, 101))
    assert percentile(ordered, 50) == 50
    assert percentile(ordered, 95) == 95
    assert percentile(ordered, 99) == 99
    assert percentile(ordered, 100) == 100
    assert percentile([7.5], 99) == 7.5
    assert percentile([1, 2, 3], 50) == 2
    with pytest.raises(ValueError):
        percentile([], 50)


def test_summarize_counts_failures_as_errors_and_keeps_their_latency():
    samples = [(1.0, 200), (2.0, 204), (3.0, 503), (4.0, 503), (100.0, "ReadTimeout")]
    stats = summarize(samples, wall_seconds=2.5)
    assert stats["requests"] == 5
    assert stats["errors"] == 3
    assert stats["error_breakdown"] == {"503": 2, "ReadTimeout": 1}
    assert stats["max_ms"] == 100.0
    assert stats["throughput_rps"] == 2.0


def test_load_endpoints_reads_methods_paths_and_json_bodies(tmp_path):
    config = tmp_path / "endpoints.toml"
    config.write_text(
        '[[endpoints]]\npath = "/api/players"\n\n'
        '[[endpoints]]\nname = "round"\nmethod = "post"\npath = "/api/analysis/round"\n'
        'json = { map = "Ascent", round_number = 13 }\n'
    )
    endpoints = load_endpoints(config)
    assert endpoints == [
        Endpoint(name="GET /api/players", method="GET", path="/api/players"),
        Endpoint(
            name="round",
            method="POST",
            path="/api/analysis/round",
            json={"map": "Ascent", "round_number": 13},
        ),
    ]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('[[endpoints]]\nmethod = "DELETE"\npath = "/api/players"\n', "Unsupported method"),
        ('[[endpoints]]\npath = "api/players"\n', "must start with"),
        ("", "No endpoints"),
    ],
)
def test_load_endpoints_rejects_invalid_configs(tmp_path, body, message):
    config = tmp_path / "endpoints.toml"
    config.write_text(body)
    with pytest.raises(ValueError, match=message):
        load_endpoints(config)


def test_committed_endpoint_config_parses():
    endpoints = load_endpoints(ROOT / "bench" / "endpoints.toml")
    assert {endpoint.method for endpoint in endpoints} == {"GET", "POST"}
    assert len({endpoint.name for endpoint in endpoints}) == len(endpoints)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    paths = []
    lock = threading.Lock()

    def _reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        with self.lock:
            self.paths.append((self.command, self.path, body))
        status = 500 if self.path == "/fail" else 200
        payload = b'{"ok": true}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _reply
    do_POST = _reply

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Handler.paths = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.parametrize("concurrency", [1, 4])
def test_measure_sends_warmup_plus_measured_requests(server, concurrency):
    endpoint = Endpoint(name="ok", method="POST", path="/ok", json={"a": 1})
    stats = measure(server, endpoint, warmup=3, requests=20, concurrency=concurrency)
    assert stats["requests"] == 20
    assert stats["errors"] == 0
    assert 0 < stats["p50_ms"] <= stats["p95_ms"] <= stats["p99_ms"] <= stats["max_ms"]
    # Warmup is at least one request per client, so every connection is open before timing.
    assert len(_Handler.paths) == 20 + max(3, concurrency)
    assert all(
        command == "POST" and json.loads(body) == {"a": 1} for command, _, body in _Handler.paths
    )


def test_measure_counts_server_errors(server):
    endpoint = Endpoint(name="fail", method="GET", path="/fail")
    stats = measure(server, endpoint, warmup=0, requests=5, concurrency=2)
    assert stats["errors"] == 5
    assert stats["error_breakdown"] == {"500": 5}


def test_measure_counts_connection_failures_as_errors():
    endpoint = Endpoint(name="down", method="GET", path="/")
    stats = measure("http://127.0.0.1:9", endpoint, warmup=0, requests=3, concurrency=1, timeout=1)
    assert stats["requests"] == 3
    assert stats["errors"] == 3
    assert stats["error_breakdown"] == {"ConnectError": 3}


def test_markdown_table_has_one_row_per_result():
    row = {
        "endpoint": "GET /api/players",
        "concurrency": 8,
        "p50_ms": 1.234,
        "p95_ms": 2.0,
        "p99_ms": 3.0,
        "max_ms": 4.0,
        "throughput_rps": 512.3,
        "errors": 0,
    }
    failing = {**row, "concurrency": 1, "errors": 3, "error_breakdown": {"503": 3}}
    lines = markdown_table([row, failing]).splitlines()
    assert len(lines) == 4
    assert lines[2] == "| GET /api/players | 8 | 1.2 | 2.0 | 3.0 | 4.0 | 512.3 | 0 |"
    assert lines[3].endswith("| 512.3 | 3 (503: 3) |")


def test_result_path_names_runs_by_time_and_commit(tmp_path):
    started = datetime(2026, 12, 7, 15, 4, 5, tzinfo=timezone.utc)
    clean = result_path(tmp_path, started, "abcdef0123456789", dirty=False)
    assert clean == tmp_path / "2026-12-07T150405Z-abcdef012345.json"
    dirty = result_path(tmp_path, started, None, dirty=True)
    assert dirty.name == "2026-12-07T150405Z-nogit-dirty.json"


def test_main_writes_reproducible_result_file(server, tmp_path, monkeypatch, capsys):
    config = tmp_path / "endpoints.toml"
    config.write_text('[[endpoints]]\npath = "/ok"\n\n[[endpoints]]\npath = "/fail"\n')
    monkeypatch.setattr(bench_api, "git_state", lambda: {"sha": "a" * 40, "dirty": False})
    code = bench_api.main(
        [
            "--base-url",
            server,
            "--config",
            str(config),
            "--warmup",
            "1",
            "--requests",
            "4",
            "--concurrency",
            "1",
            "2",
            "--database",
            "stub",
            "--output-dir",
            str(tmp_path / "results"),
        ]
    )
    assert code == 1  # /fail returned errors
    [saved] = (tmp_path / "results").glob("*.json")
    result = json.loads(saved.read_text())
    assert result["git"] == {"sha": "a" * 40, "dirty": False}
    assert result["environment"]["database"] == "stub"
    assert result["settings"] == {
        "warmup": 1,
        "requests": 4,
        "concurrency": [1, 2],
        "config": str(config),
    }
    assert [(row["path"], row["concurrency"], row["errors"]) for row in result["results"]] == [
        ("/ok", 1, 0),
        ("/ok", 2, 0),
        ("/fail", 1, 4),
        ("/fail", 2, 4),
    ]
    assert result["results"][2]["error_breakdown"] == {"500": 4}
    assert "| GET /ok | 1 |" in capsys.readouterr().out


def test_suspended_seconds_is_wall_clock_time_the_monotonic_clock_missed(monkeypatch):
    monkeypatch.setattr(bench_api.time, "time", lambda: 1_000.0 + 125.0)
    monkeypatch.setattr(bench_api.time, "perf_counter", lambda: 50.0 + 5.0)
    assert bench_api.suspended_seconds(1_000.0, 50.0) == 120.0
    monkeypatch.setattr(bench_api.time, "perf_counter", lambda: 50.0 + 126.0)
    assert bench_api.suspended_seconds(1_000.0, 50.0) == 0.0


def test_main_rejects_runs_interrupted_by_system_sleep(server, tmp_path, monkeypatch, capsys):
    config = tmp_path / "endpoints.toml"
    config.write_text('[[endpoints]]\npath = "/ok"\n')
    monkeypatch.setattr(bench_api, "suspended_seconds", lambda *_: 600.0)
    code = bench_api.main(
        [
            "--base-url",
            server,
            "--config",
            str(config),
            "--warmup",
            "0",
            "--requests",
            "2",
            "--concurrency",
            "1",
            "--database",
            "stub",
            "--output-dir",
            str(tmp_path / "out"),
        ]
    )
    assert code == 3
    [saved] = (tmp_path / "out").glob("*.json")
    assert json.loads(saved.read_text())["suspended_seconds"] == 600.0
    assert "suspended for 600 s" in capsys.readouterr().err
