"""Stage comparisons summarize repeated runs without hiding errors or provenance."""

import argparse
import json

import pytest

from scripts.bench_compare import main, parse_stage, spread


def run(path, sha, rows, dirty=False, suspended=0.0):
    path.write_text(
        json.dumps(
            {
                "suspended_seconds": suspended,
                "git": {"sha": sha, "dirty": dirty},
                "environment": {"database": "PostgreSQL 17.11 (test)"},
                "results": rows,
            }
        )
    )
    return path


def row(endpoint, concurrency, p50, p99, errors=0, rps=10.0):
    return {
        "endpoint": endpoint,
        "concurrency": concurrency,
        "requests": 500,
        "errors": errors,
        "p50_ms": p50,
        "p95_ms": p50 * 2,
        "p99_ms": p99,
        "throughput_rps": rps,
    }


def test_spread_reports_median_and_range():
    assert spread([3.0, 1.0, 2.0]) == "2.0 (1.0–3.0)"
    assert spread([4.25]) == "4.2"


def test_parse_stage_requires_label_and_files():
    assert parse_stage("before=a.json,b.json")[0] == "before"
    for bad in ["before", "=a.json", "before="]:
        with pytest.raises(argparse.ArgumentTypeError):
            parse_stage(bad)


def test_table_groups_runs_by_stage_and_sums_errors(tmp_path, capsys):
    a = run(
        tmp_path / "a.json",
        "a" * 40,
        [row("GET /x", 8, 100, 300, errors=2), row("GET /y", 8, 1, 2)],
    )
    b = run(
        tmp_path / "b.json",
        "a" * 40,
        [row("GET /x", 8, 120, 500, errors=1), row("GET /y", 8, 1, 2)],
    )
    c = run(tmp_path / "c.json", "b" * 40, [row("GET /x", 8, 5, 9)], dirty=True, suspended=60)
    main([f"before={a},{b}", f"after={c}", "--endpoint", "GET /x"])
    out = capsys.readouterr().out
    assert "| GET /x | 8 | before | 2 | 110.0 (100.0–120.0) | 220.0 (200.0–240.0) |" in out
    assert "| 400.0 (300.0–500.0) | 10.0 (10.0–10.0) | 3 / 1000 |" in out
    assert "| GET /x | 8 | after | 1 | 5.0 | 10.0 | 9.0 | 10.0 | 0 / 500 |" in out
    assert "GET /y" not in out
    assert f"- before: 2 run(s) at {'a' * 12}; PostgreSQL 17.11 (test)" in out
    assert "(some with uncommitted changes); WARNING: 1 run(s) suspended mid-run" in out
    assert out.count("WARNING") == 1


def test_stage_labels_must_be_unique(tmp_path):
    a = run(tmp_path / "a.json", "a" * 40, [row("GET /x", 1, 1, 1)])
    with pytest.raises(SystemExit):
        main([f"x={a}", f"x={a}"])
