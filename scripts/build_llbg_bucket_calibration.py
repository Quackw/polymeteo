from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_bucket_calibration import build_llbg_bucket_calibration_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_bucket_calibration_outputs(REPO_ROOT)
    print(outputs["bucket_policy_path"])
    print(outputs["shadow_calibration_path"])
    print(outputs["model_comparison_path"])
    print(outputs["policy_recommendation_path"])
    print(outputs["daily_max_reconstruction_path"])
    print(f"daily_rows={outputs['daily_rows']}")
    print(f"shadow_rows={outputs['shadow_rows']}")


if __name__ == "__main__":
    main()
