from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.project_ecmwf_ai_benchmark import build_ecmwf_ai_benchmark_outputs


def main() -> None:
    result = build_ecmwf_ai_benchmark_outputs(REPO_ROOT)
    print(result["spec_path"])
    print(result["single_csv_path"])
    print(result["ens_csv_path"])
    print(result["leadlag_report_path"])
    print(result["station_matrix_path"])
    print(result["shadow_report_path"])
    print(result["integration_notes_path"])


if __name__ == "__main__":
    main()
