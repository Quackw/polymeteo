from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_trading_console import build_trading_console_outputs  # noqa: E402


def main() -> None:
    outputs = build_trading_console_outputs(REPO_ROOT)
    print(outputs["spec_path"])
    print(outputs["matrix_path"])
    print(outputs["recommendation_path"])
    print(outputs["priority_path"])


if __name__ == "__main__":
    main()
