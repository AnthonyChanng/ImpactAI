"""Start the API, time it to /ready, and record its memory as each endpoint is first used.

    python -m scripts.api_footprint --port 8123 --keep-running

The server is a child process: uvicorn with one worker, started with this process's
environment (DATABASE_URL, ARTIFACT_DIR). The script polls /ready until it answers 200. It then
sends one request to /health, /ready and every endpoint of bench/endpoints.toml, and reads the
server's resident memory after each. `--repeat` more requests to each give a median latency for
one client. The result goes to bench/results/footprint-<UTC time>-<git SHA>.json.

With --keep-running the server stays up, so a benchmark can follow. Read its memory again
afterwards with `python -m scripts.api_footprint --memory PID`.

Two readings are taken. Resident memory is what `ps -o rss=` reports: the pages of the process
that are in physical memory at that moment. A system short of memory compresses or swaps idle
pages, and resident memory then falls although the process holds as much as before. So on macOS
the physical footprint and its lifetime peak are read too, from the kernel's accounting for the
process (proc_pid_rusage, the figure Activity Monitor shows): they count compressed pages. On
Linux the peak resident size is read from /proc. Size a host by the footprint or the peak, not
by a low resident reading.
"""

import argparse
import ctypes
import json
import re
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from scripts.bench_api import ROOT, Endpoint, git_state, hardware, load_endpoints, request_once

PROBES = [
    Endpoint(name="GET /health", method="GET", path="/health"),
    Endpoint(name="GET /ready", method="GET", path="/ready"),
]


def _output(command):
    try:
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def resident_bytes(pid):
    """Resident memory of a process in bytes, or None if it is not running."""
    out = (_output(["ps", "-o", "rss=", "-p", str(pid)]) or "").strip()
    return int(out) * 1024 if out.isdigit() else None


class _RusageInfoV4(ctypes.Structure):
    """macOS `struct rusage_info_v4` (sys/resource.h): a UUID, then 35 64-bit counters."""

    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64)
        for name in (
            "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size "
            "resident_size phys_footprint proc_start_abstime proc_exit_abstime "
            "child_user_time child_system_time child_pkg_idle_wkups child_interrupt_wkups "
            "child_pageins child_elapsed_abstime diskio_bytesread diskio_byteswritten "
            "cpu_time_qos_default cpu_time_qos_maintenance cpu_time_qos_background "
            "cpu_time_qos_utility cpu_time_qos_legacy cpu_time_qos_user_initiated "
            "cpu_time_qos_user_interactive billed_system_time serviced_system_time "
            "logical_writes lifetime_max_phys_footprint instructions cycles billed_energy "
            "serviced_energy interval_max_phys_footprint runnable_time"
        ).split()
    ]


def footprint_bytes(pid):
    """(physical footprint, its lifetime peak) of a macOS process, or (None, None).

    Reading it does not stop the process, unlike `vmmap`, so it is safe during a benchmark.
    """
    try:
        info = _RusageInfoV4()
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
        if libproc.proc_pid_rusage(int(pid), 4, ctypes.byref(info)) != 0:
            return None, None
    except (OSError, AttributeError):
        return None, None
    return info.phys_footprint, info.lifetime_max_phys_footprint


def memory(pid):
    """The readings described at the top of this file, or None if the process is gone."""
    resident = resident_bytes(pid)
    if resident is None:
        return None
    reading = {"rss_bytes": resident}
    if sys.platform == "darwin":
        current, peak = footprint_bytes(pid)
        reading.update(footprint_bytes=current, footprint_peak_bytes=peak)
    else:
        status = Path(f"/proc/{pid}/status")
        found = re.search(r"^VmHWM:\s+(\d+) kB", status.read_text(), re.MULTILINE)
        reading["rss_peak_bytes"] = int(found[1]) * 1024 if found else None
    return reading


def wait_until_ready(base_url, started, alive=lambda: True, timeout=120.0, interval=0.02):
    """Seconds from `started` (a perf_counter reading) to the first 200 from /ready."""
    with httpx.Client(base_url=base_url, timeout=5.0) as client:
        while time.perf_counter() - started < timeout:
            if not alive():
                raise RuntimeError("The API process exited before it was ready")
            try:
                if client.get("/ready").status_code == 200:
                    return time.perf_counter() - started
            except httpx.HTTPError:
                pass
            time.sleep(interval)
    raise TimeoutError(f"The API was not ready after {timeout:.0f} s")


def first_requests(base_url, endpoints, pid, repeat):
    """One request per endpoint with the memory after it, then `repeat` more for a median."""
    rows = []
    with httpx.Client(base_url=base_url, timeout=60.0) as client:
        for endpoint in endpoints:
            first_ms, status = request_once(client, endpoint)
            row = {
                "endpoint": endpoint.name,
                "method": endpoint.method,
                "path": endpoint.path,
                "status": status,
                "first_ms": round(first_ms, 3),
                "memory_after": memory(pid),
            }
            if repeat:
                samples = [request_once(client, endpoint) for _ in range(repeat)]
                row["repeat_median_ms"] = round(statistics.median(ms for ms, _ in samples), 3)
                row["repeat_statuses"] = sorted({str(outcome) for _, outcome in samples})
            rows.append(row)
    return rows


def mib(reading):
    """A reading in MiB, such as 'rss 201.4, footprint 190.2, footprint_peak 191.1'."""
    if reading is None:
        return "process gone"
    return ", ".join(
        f"{name.removesuffix('_bytes')} {value / 2**20:.1f}"
        for name, value in reading.items()
        if value is not None
    )


def stop(process):
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def recorded_command(command):
    """The command as the result file records it.

    The interpreter is written relative to the repository, or as its file name when it is
    outside it. Its absolute path would put the home directory of whoever ran the
    measurement into a committed file.
    """
    interpreter = Path(command[0])
    try:
        shown = interpreter.relative_to(ROOT)
    except ValueError:
        shown = Path(interpreter.name)
    return " ".join([str(shown), *command[1:]])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--memory", type=int, metavar="PID", help="Print one reading and exit")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--config", type=Path, default=ROOT / "bench" / "endpoints.toml")
    parser.add_argument("--repeat", type=int, default=20, help="Requests after the first")
    parser.add_argument("--settle", type=float, default=2.0, help="Seconds to wait when ready")
    parser.add_argument("--keep-running", action="store_true", help="Leave the server up")
    parser.add_argument("--log", type=Path, help="Server output; default: discarded")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "bench" / "results")
    args = parser.parse_args(argv)
    if args.memory is not None:
        reading = memory(args.memory)
        if reading is None:
            sys.exit(f"No process {args.memory}")
        print(json.dumps({"pid": args.memory, **reading, "mib": mib(reading)}))
        return 0

    endpoints = PROBES + load_endpoints(args.config)
    base_url = f"http://{args.host}:{args.port}"
    command = [sys.executable, "-m", "uvicorn", "backend.app.main:app"]
    command += ["--host", args.host, "--port", str(args.port)]
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
    log = args.log.open("w") if args.log else subprocess.DEVNULL
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    # Its own session, so it survives this script when --keep-running is given.
    process = subprocess.Popen(
        command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
    )
    try:
        ready_seconds = wait_until_ready(base_url, started, lambda: process.poll() is None)
        at_ready = memory(process.pid)
        time.sleep(args.settle)
        settled = memory(process.pid)
        rows = first_requests(base_url, endpoints, process.pid, args.repeat)
        meta = httpx.get(f"{base_url}/ready", timeout=30.0).json()
    except BaseException:
        stop(process)
        raise
    git = git_state()
    result = {
        "started_at": started_at.isoformat(),
        "git": git,
        "command": recorded_command(command),
        "server_pid": process.pid,
        "hardware": hardware(),
        "model_version": meta.get("meta", {}).get("model_version"),
        "data_counts": meta.get("data", {}).get("counts"),
        "seconds_to_ready": round(ready_seconds, 3),
        "memory_at_ready": at_ready,
        "memory_after_settle": settled,
        "settle_seconds": args.settle,
        "repeat": args.repeat,
        "requests": rows,
        "memory_after_requests": memory(process.pid),
    }
    stamp = started_at.strftime("%Y-%m-%dT%H%M%SZ")
    suffix = "-dirty" if git["dirty"] else ""
    path = args.output_dir / f"footprint-{stamp}-{(git['sha'] or 'nogit')[:12]}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n")

    print(f"Ready after {ready_seconds:.2f} s. MiB at ready: {mib(at_ready)}")
    print(f"MiB {args.settle:g} s later: {mib(settled)}")
    print("| Endpoint | status | first ms | median ms | MiB after |")
    print("|---|---:|---:|---:|---|")
    for row in rows:
        median = row.get("repeat_median_ms", "")
        print(
            f"| {row['endpoint']} | {row['status']} | {row['first_ms']:.1f} | {median} | "
            f"{mib(row['memory_after'])} |"
        )
    print(f"\nSaved {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    if args.keep_running:
        print(f"Server left running: PID {process.pid}, {base_url}")
    else:
        stop(process)
    return 1 if any(row["status"] != 200 for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
