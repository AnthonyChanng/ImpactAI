"""The footprint script times readiness, reads a process's memory, and records first requests."""

import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.api_footprint import (
    first_requests,
    footprint_bytes,
    main,
    memory,
    mib,
    resident_bytes,
    wait_until_ready,
)
from scripts.bench_api import Endpoint


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    not_ready = 0
    seen = []

    def _reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        type(self).seen.append((self.command, self.path))
        status = 200
        if self.path == "/ready" and type(self).not_ready > 0:
            type(self).not_ready -= 1
            status = 503
        elif self.path == "/missing":
            status = 404
        payload = b"{}"
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = _reply
    do_POST = _reply

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Handler.seen, _Handler.not_ready = [], 0
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_resident_memory_is_read_for_a_live_process_only(capsys):
    assert resident_bytes(os.getpid()) > 2**20
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    assert resident_bytes(finished.pid) is None and memory(finished.pid) is None
    reading = memory(os.getpid())
    assert reading["rss_bytes"] > 2**20
    # The second reading counts memory the system has compressed or swapped out.
    peak = reading["footprint_peak_bytes" if sys.platform == "darwin" else "rss_peak_bytes"]
    assert peak > 2**20
    assert main(["--memory", str(os.getpid())]) == 0
    assert '"rss_bytes"' in capsys.readouterr().out
    with pytest.raises(SystemExit, match="No process"):
        main(["--memory", str(finished.pid)])


@pytest.mark.skipif(sys.platform != "darwin", reason="the footprint is macOS accounting")
def test_footprint_counts_memory_the_process_holds_and_keeps_its_peak():
    before, _ = footprint_bytes(os.getpid())
    held = bytearray(64 * 2**20)
    for start in range(0, len(held), 4096):
        held[start] = 1
    current, peak = footprint_bytes(os.getpid())
    assert current - before > 48 * 2**20
    assert peak >= current
    assert footprint_bytes(2**31 - 1) == (None, None)


def test_a_reading_is_printed_in_mib_without_the_values_it_lacks():
    assert mib({"rss_bytes": 12 * 2**20, "footprint_bytes": None}) == "rss 12.0"
    assert mib({"rss_bytes": 2**20, "footprint_peak_bytes": 3 * 2**19}) == (
        "rss 1.0, footprint_peak 1.5"
    )
    assert mib(None) == "process gone"


def test_readiness_is_the_first_200_not_the_first_answer(server):
    _Handler.not_ready = 3
    started = time.perf_counter()
    elapsed = wait_until_ready(server, started, interval=0.001)
    assert 0 < elapsed <= time.perf_counter() - started
    assert _Handler.seen == [("GET", "/ready")] * 4


def test_waiting_stops_when_the_server_died_or_never_answers(server):
    with pytest.raises(RuntimeError, match="exited before it was ready"):
        wait_until_ready(server, time.perf_counter(), alive=lambda: False)
    _Handler.not_ready = 10**6
    with pytest.raises(TimeoutError):
        wait_until_ready(server, time.perf_counter(), timeout=0.05, interval=0.001)


def test_first_requests_record_status_latency_and_memory(server):
    endpoints = [
        Endpoint(name="list", method="GET", path="/api/players?season=2024"),
        Endpoint(name="round", method="POST", path="/api/analysis/round", json={"map": "Ascent"}),
        Endpoint(name="gone", method="GET", path="/missing"),
    ]
    rows = first_requests(server, endpoints, os.getpid(), repeat=3)
    assert [(row["endpoint"], row["status"]) for row in rows] == [
        ("list", 200),
        ("round", 200),
        ("gone", 404),
    ]
    assert all(row["first_ms"] > 0 and row["repeat_median_ms"] > 0 for row in rows)
    assert all(row["memory_after"]["rss_bytes"] > 2**20 for row in rows)
    assert rows[2]["repeat_statuses"] == ["404"]
    assert len(_Handler.seen) == 3 * 4
    assert "repeat_median_ms" not in first_requests(server, endpoints[:1], os.getpid(), 0)[0]


def test_the_recorded_command_never_holds_an_absolute_interpreter_path():
    from scripts.api_footprint import ROOT, recorded_command

    arguments = ["-m", "uvicorn", "backend.app.main:app", "--port", "8123"]
    inside = recorded_command([str(ROOT / ".venv" / "bin" / "python"), *arguments])
    assert inside == ".venv/bin/python -m uvicorn backend.app.main:app --port 8123"
    outside = recorded_command(["/home/someone/tools/python3.12", *arguments])
    assert outside == "python3.12 -m uvicorn backend.app.main:app --port 8123"
    # The interpreter that runs this test, whatever it is, is recorded without its directory.
    assert not recorded_command([sys.executable, *arguments]).startswith("/")
