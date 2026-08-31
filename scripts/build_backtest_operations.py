from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_backtest_operations import build_backtest_operations_outputs  # noqa: E402


def main() -> None:
    outputs = build_backtest_operations_outputs(REPO_ROOT)
    print(outputs["report_path"])
    print(outputs["lineage_csv_path"])
    print(outputs["closeout_csv_path"])
    print(outputs["promotion_csv_path"])
    print(outputs["dashboard_csv_path"])
    print(outputs["closeout_json_path"])


if __name__ == "__main__":
    main()
