"""Repeatable HTTP latency benchmark for the ImpactAI API.

Each endpoint in the config file receives warmup requests, then a fixed number of measured
requests from a closed-loop pool of keep-alive clients (each client sends its next request
only after the previous response). Results include the environment needed to reproduce them.

    python -m scripts.bench_api --database "PostgreSQL 17.x (Docker Compose, same machine)"

`make bench` starts the Docker Compose PostgreSQL stack and fills in the environment labels.
"""

import argparse
import json
import math
import os
import platform
import shlex
import subprocess
import sys
import threading
import time
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"GET", "POST"}
# Wall-clock time minus perf_counter time above this means the machine slept mid-run.
SUSPEND_TOLERANCE_SECONDS = 2.0


@dataclass(frozen=True)
class Endpoint:
    name: str
    method: str
    path: str
    json: dict | None = None


def load_endpoints(path):
    data = tomllib.loads(Path(path).read_text())
    endpoints = []
    for item in data.get("endpoints", []):
        method = item.get("method", "GET").upper()
        if method not in METHODS:
            raise ValueError(f"Unsupported method {method!r} for {item.get('path')}")
        if not str(item.get("path", "")).startswith("/"):
            raise ValueError(f"Endpoint path must start with '/': {item.get('path')!r}")
        endpoints.append(
            Endpoint(
                name=item.get("name", f"{method} {item['path']}"),
                method=method,
                path=item["path"],
                json=item.get("json"),
            )
        )
    if not endpoints:
        raise ValueError(f"No endpoints configured in {path}")
    return endpoints


def percentile(ordered, q):
    """Nearest-rank percentile of an ascending sequence: an observed value, never interpolated."""
    if not ordered:
        raise ValueError("No observations")
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def is_success(outcome):
    return isinstance(outcome, int) and 200 <= outcome < 300


def summarize(samples, wall_seconds):
    """samples: (latency_ms, outcome) pairs, where outcome is an HTTP status code or the name of
    the transport exception. Non-2xx outcomes count as errors and still contribute latency."""
    ordered = sorted(latency for latency, _ in samples)
    failures = Counter(str(outcome) for _, outcome in samples if not is_success(outcome))
    return {
        "requests": len(samples),
        "errors": sum(failures.values()),
        "error_breakdown": dict(sorted(failures.items())),
        "p50_ms": round(percentile(ordered, 50), 3),
        "p95_ms": round(percentile(ordered, 95), 3),
        "p99_ms": round(percentile(ordered, 99), 3),
        "max_ms": round(ordered[-1], 3),
        "throughput_rps": round(len(samples) / wall_seconds, 1) if wall_seconds > 0 else None,
    }


def request_once(client, endpoint):
    start = time.perf_counter()
    try:
        outcome = client.request(endpoint.method, endpoint.path, json=endpoint.json).status_code
    except httpx.HTTPError as error:
        outcome = type(error).__name__
    return (time.perf_counter() - start) * 1000, outcome


def drive(clients, endpoint, count):
    """Send `count` requests spread across the clients, one in flight per client."""
    remaining = count
    lock = threading.Lock()

    def worker(client):
        nonlocal remaining
        samples = []
        while True:
            with lock:
                if remaining == 0:
                    return samples
                remaining -= 1
            samples.append(request_once(client, endpoint))

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        batches = list(pool.map(worker, clients))
    wall = time.perf_counter() - start
    return [sample for batch in batches for sample in batch], wall


def measure(base_url, endpoint, warmup, requests, concurrency, timeout=30.0):
    clients = [httpx.Client(base_url=base_url, timeout=timeout) for _ in range(concurrency)]
    try:
        # Every client sends at least one warmup request, so measured requests reuse open
        # connections instead of including TCP setup.
        drive(clients, endpoint, max(warmup, concurrency))
        samples, wall = drive(clients, endpoint, requests)
    finally:
        for client in clients:
            client.close()
    return summarize(samples, wall)


def _command(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def git_state():
    sha = _command(["git", "-C", str(ROOT), "rev-parse", "HEAD"])
    changes = _command(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"])
    return {"sha": sha, "dirty": bool(changes)}


def hardware():
    info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "logical_cpus": os.cpu_count(),
    }
    if sys.platform == "darwin":
        info["cpu"] = _command(["sysctl", "-n", "machdep.cpu.brand_string"])
        memory = _command(["sysctl", "-n", "hw.memsize"])
        info["memory_bytes"] = int(memory) if memory and memory.isdigit() else None
        # Battery power and Low Power Mode can change CPU speed, so compare like with like.
        source = _command(["pmset", "-g", "ps"])
        if source:
            info["power_source"] = source.splitlines()[0].removeprefix("Now drawing from ")
            info["power_source"] = info["power_source"].strip("'")
        settings = _command(["pmset", "-g"]) or ""
        for line in settings.splitlines():
            if line.split() and line.split()[0] == "lowpowermode":
                info["low_power_mode"] = line.split()[-1] == "1"
    elif Path("/proc/cpuinfo").exists():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                info["cpu"] = line.split(":", 1)[1].strip()
                break
    return info


def markdown_table(rows):
    lines = [
        "| Endpoint | Concurrency | p50 ms | p95 ms | p99 ms | max ms | req/s | errors |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        errors = str(row["errors"])
        if row.get("error_breakdown"):
            errors += " (" + ", ".join(f"{k}: {v}" for k, v in row["error_breakdown"].items()) + ")"
        lines.append(
            f"| {row['endpoint']} | {row['concurrency']} | {row['p50_ms']:.1f} | "
            f"{row['p95_ms']:.1f} | {row['p99_ms']:.1f} | {row['max_ms']:.1f} | "
            f"{row['throughput_rps']} | {errors} |"
        )
    return "\n".join(lines)


def suspended_seconds(wall_start, clock_start):
    """Seconds the process was suspended, such as by system sleep.

    perf_counter stops while macOS and Linux are suspended; wall-clock time does not.
    """
    return max(0.0, (time.time() - wall_start) - (time.perf_counter() - clock_start))


def result_path(output_dir, started, sha, dirty):
    stamp = started.strftime("%Y-%m-%dT%H%M%SZ")
    suffix = "-dirty" if dirty else ""
    return Path(output_dir) / f"{stamp}-{(sha or 'nogit')[:12]}{suffix}.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--config", type=Path, default=ROOT / "bench" / "endpoints.toml")
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--requests", type=int, default=500)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 8])
    parser.add_argument("--database", required=True, help="Database engine, version, hosting")
    parser.add_argument("--server", default="unspecified", help="How the API process was run")
    parser.add_argument("--docker-resources", default=None, help="Docker VM CPUs and memory")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "bench" / "results")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)
    if args.requests < 1 or args.warmup < 0 or min(args.concurrency) < 1:
        parser.error("--requests and --concurrency must be positive; --warmup non-negative")

    endpoints = load_endpoints(args.config)
    try:
        ready = httpx.get(f"{args.base_url}/ready", timeout=args.timeout)
    except httpx.HTTPError as error:
        sys.exit(f"API not reachable at {args.base_url}: {error}")
    if ready.status_code != 200:
        sys.exit(f"API not ready ({ready.status_code}): {ready.text[:300]}")

    started = datetime.now(timezone.utc)
    wall_start, clock_start = time.time(), time.perf_counter()
    git = git_state()
    rows = []
    for endpoint in endpoints:
        for concurrency in args.concurrency:
            stats = measure(
                args.base_url, endpoint, args.warmup, args.requests, concurrency, args.timeout
            )
            rows.append(
                {
                    "endpoint": endpoint.name,
                    "method": endpoint.method,
                    "path": endpoint.path,
                    "concurrency": concurrency,
                    **stats,
                }
            )
            print(
                f"{endpoint.name} c={concurrency}: p50 {stats['p50_ms']:.1f} ms, "
                f"p99 {stats['p99_ms']:.1f} ms, errors {stats['errors']}",
                file=sys.stderr,
            )

    suspended = suspended_seconds(wall_start, clock_start)
    ready_data = ready.json().get("data", {})
    result = {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "suspended_seconds": round(suspended, 1),
        "command": shlex.join(["python", "-m", "scripts.bench_api", *sys.argv[1:]])
        if argv is None
        else None,
        "git": git,
        "environment": {
            "database": args.database,
            "server": args.server,
            "docker_resources": args.docker_resources,
            "hardware": hardware(),
            "client": f"python {platform.python_version()} httpx {httpx.__version__}, "
            "closed-loop threads with keep-alive connections",
            "base_url": args.base_url,
            "model_version": ready.json().get("meta", {}).get("model_version"),
            "data_counts": ready_data.get("counts"),
        },
        "settings": {
            "warmup": args.warmup,
            "requests": args.requests,
            "concurrency": args.concurrency,
            "config": str(
                args.config.relative_to(ROOT) if args.config.is_relative_to(ROOT) else args.config
            ),
        },
        "results": rows,
    }
    path = result_path(args.output_dir, started, git["sha"], git["dirty"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(markdown_table(rows))
    print(f"\nSaved {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    if git["dirty"]:
        print(
            "Warning: tracked files have uncommitted changes; results are not reproducible "
            "from the recorded SHA.",
            file=sys.stderr,
        )
    if suspended > SUSPEND_TOLERANCE_SECONDS:
        print(
            f"Warning: the machine was suspended for {suspended:.0f} s during the run "
            "(for example, system sleep); discard these results.",
            file=sys.stderr,
        )
        return 3
    return 1 if any(row["errors"] for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
