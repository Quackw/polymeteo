from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_green_cities_night_sweep import build_green_cities_night_sweep_outputs


def main() -> None:
    outputs = build_green_cities_night_sweep_outputs(REPO_ROOT)
    print(outputs["status_md_path"])
    print(outputs["status_csv_path"])
    print(outputs["drift_csv_path"])
    print(outputs["support_readiness_path"])
    print(outputs["exceptions_path"])


if __name__ == "__main__":
    main()
