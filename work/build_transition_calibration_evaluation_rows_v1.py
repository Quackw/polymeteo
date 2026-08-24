#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_calibration_evaluation_adapter_v1 import build_evaluation_rows


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).open() if line.strip()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--probability-receipts", type=Path, required=True)
    parser.add_argument("--outcomes", type=Path, required=True)
    parser.add_argument("--rows-output", type=Path, required=True)
    parser.add_argument("--report-output", type=Path, required=True)
    args = parser.parse_args()
    rows, report = build_evaluation_rows(
        read_jsonl(args.probability_receipts), read_jsonl(args.outcomes)
    )
    args.rows_output.parent.mkdir(parents=True, exist_ok=True)
    args.rows_output.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    args.report_output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

