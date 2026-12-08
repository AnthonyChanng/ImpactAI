"""Compare repeated benchmark runs across stages, such as before and after a fix.

Each stage is a label and the result files of its runs. For every endpoint and concurrency the
table shows the median across runs, the range from the fastest to the slowest run, and all errors.

    python -m scripts.bench_compare --endpoint "GET /api/players" \\
        before=bench/results/a.json,bench/results/b.json after=bench/results/c.json
"""

import argparse
import json
import sys
from pathlib import Path
from statistics import median

from scripts.bench_api import SUSPEND_TOLERANCE_SECONDS


def parse_stage(value):
    label, separator, paths = value.partition("=")
    if not separator or not label or not paths:
        raise argparse.ArgumentTypeError(f"Expected LABEL=FILE[,FILE...], got {value!r}")
    return label, [Path(path) for path in paths.split(",") if path]


def load_runs(paths):
    return [json.loads(Path(path).read_text()) for path in paths]


def collect(stages, endpoints=None):
    """Group rows by (endpoint, concurrency), keeping configuration order, then by stage."""
    groups = {}
    for label, runs in stages:
        for run in runs:
            for row in run["results"]:
                if endpoints and row["endpoint"] not in endpoints:
                    continue
                key = (row["endpoint"], row["concurrency"])
                groups.setdefault(key, {}).setdefault(label, []).append(row)
    return groups


def spread(values, digits=1):
    middle = f"{median(values):.{digits}f}"
    if len(values) == 1:
        return middle
    return f"{middle} ({min(values):.{digits}f}–{max(values):.{digits}f})"


def table(stages, endpoints=None):
    lines = [
        "| Endpoint | Concurrency | Stage | Runs | p50 ms | p95 ms | p99 ms | req/s | errors |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for (endpoint, concurrency), by_stage in collect(stages, endpoints).items():
        for label, _ in stages:
            rows = by_stage.get(label)
            if not rows:
                continue
            errors = sum(row["errors"] for row in rows)
            requests = sum(row["requests"] for row in rows)
            lines.append(
                f"| {endpoint} | {concurrency} | {label} | {len(rows)} | "
                f"{spread([r['p50_ms'] for r in rows])} | {spread([r['p95_ms'] for r in rows])} | "
                f"{spread([r['p99_ms'] for r in rows])} | "
                f"{spread([r['throughput_rps'] for r in rows])} | {errors} / {requests} |"
            )
    return "\n".join(lines)


def provenance(stages):
    lines = []
    for label, runs in stages:
        shas = sorted({(run["git"]["sha"] or "unknown")[:12] for run in runs})
        dirty = any(run["git"]["dirty"] for run in runs)
        databases = sorted({run["environment"]["database"] for run in runs})
        suspended = sum(run.get("suspended_seconds", 0) > SUSPEND_TOLERANCE_SECONDS for run in runs)
        lines.append(
            f"- {label}: {len(runs)} run(s) at {', '.join(shas)}"
            f"{' (some with uncommitted changes)' if dirty else ''}"
            f"{f'; WARNING: {suspended} run(s) suspended mid-run' if suspended else ''}"
            f"; {'; '.join(databases)}"
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("stages", nargs="+", type=parse_stage, metavar="LABEL=FILE[,FILE...]")
    parser.add_argument("--endpoint", action="append", help="Only this endpoint; repeatable")
    args = parser.parse_args(argv)
    stages = [(label, load_runs(paths)) for label, paths in args.stages]
    if len({label for label, _ in stages}) != len(stages):
        parser.error("Stage labels must be unique")
    print(table(stages, args.endpoint))
    print()
    print("Values are the median across runs, with the fastest–slowest run in parentheses.")
    print(provenance(stages))


if __name__ == "__main__":
    sys.exit(main())
