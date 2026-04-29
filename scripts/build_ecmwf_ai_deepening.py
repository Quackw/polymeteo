from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.project_ecmwf_ai_deepening import build_ecmwf_ai_deepening_outputs


def main() -> None:
    result = build_ecmwf_ai_deepening_outputs(REPO_ROOT)
    print(result["spec_path"])
    print(result["coverage_path"])
    print(result["scorecards_path"])
    print(result["calibration_path"])
    print(result["leadlag_path"])
    print(result["usefulness_path"])
    print(result["shadow_report_path"])


if __name__ == "__main__":
    main()
