from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_llbg_hourly_archive import END_DATE, START_DATE, build_llbg_hourly_archive_outputs  # noqa: E402


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the LLBG hourly airport-observation archive.")
    parser.add_argument("--start-date", default=START_DATE.isoformat())
    parser.add_argument("--end-date", default=END_DATE.isoformat())
    parser.add_argument("--force-download", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    outputs = build_llbg_hourly_archive_outputs(
        REPO_ROOT,
        start_date=_parse_date(args.start_date),
        end_date=_parse_date(args.end_date),
        force_download=args.force_download,
        skip_download=args.skip_download,
    )
    print(outputs["csv_path"])
    print(outputs["notes_path"])
    print(outputs["source_map_path"])
    print(outputs["quality_summary_path"])
    print(f"rows={outputs['rows']}")


if __name__ == "__main__":
    main()
