from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_operator_console_product import build_operator_console_product_outputs  # noqa: E402


def main() -> None:
    outputs = build_operator_console_product_outputs(REPO_ROOT)
    print(outputs["summary_path"])
    print(outputs["edge_ranking_path"])
    print(outputs["trend_path"])
    print(outputs["repair_queue_path"])
    print(outputs["why_not_trade_path"])
    print(outputs["state_path"])


if __name__ == "__main__":
    main()
