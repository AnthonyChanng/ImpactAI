"""Build the normalized tables the app imports from the VCT 2021-2026 dataset.

Usage:
    python -I -m scripts.build_vct data/vct --output data/normalized \
        --report docs/vct-build-report.json

It reads the season directories under the dataset and changes nothing there. It writes eight
CSV tables and quality_report.json to --output, and a copy of the report to --report if given.
The report says, per season, what was kept, what was left out and why. The dataset is
downloaded data, so run Python isolated (-I). ml/preprocessing/vct_build.py holds the rules.
"""

import argparse
import shutil
import time
from pathlib import Path

from ml.preprocessing.vct_build import REPORT_NAME, build, write


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset", type=Path, help="directory holding vct_2021 ... vct_2026")
    parser.add_argument("--output", type=Path, default=Path("data/normalized"))
    parser.add_argument("--report", type=Path, help="also copy the quality report here")
    args = parser.parse_args()
    started = time.perf_counter()
    tables, report = build(args.dataset)
    report = write(tables, report, args.output)
    if args.report:
        shutil.copyfile(args.output / REPORT_NAME, args.report)
    for season, part in report["seasons"].items():
        left_out = {k: v for k, v in part["excluded_by_first_failed_check"].items() if v}
        print(f"{season}: kept {part['maps_kept']} of {part['maps']} maps; left out {left_out}")
    print(f"rows: {report['rows']}")
    print(f"revision: {report['revision']}")
    print(f"built in {time.perf_counter() - started:.1f} s -> {args.output}")


if __name__ == "__main__":
    main()
