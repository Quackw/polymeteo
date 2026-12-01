from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_backtest_runtime_guard import build_backtest_runtime_guard_outputs  # noqa: E402


def main() -> None:
    outputs = build_backtest_runtime_guard_outputs(REPO_ROOT)
    print(outputs["report_path"])
    print(outputs["csv_path"])
    print(outputs["json_path"])


if __name__ == "__main__":
    main()
