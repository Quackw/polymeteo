from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_operator_dashboard import build_operator_dashboard_outputs  # noqa: E402


def main() -> None:
    outputs = build_operator_dashboard_outputs(REPO_ROOT)
    print(outputs["spec_path"])
    print(outputs["panel_path"])
    print(outputs["queue_path"])
    print(outputs["health_path"])


if __name__ == "__main__":
    main()
