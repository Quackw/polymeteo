import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_threshold_policy import build_threshold_positioning_outputs


def main() -> None:
    result = build_threshold_positioning_outputs(REPO_ROOT)
    print(result["policy_path"])
    print(result["threshold_matrix_path"])
    print(result["current_positioning_path"])
    print(result["conservative_mode_path"])


if __name__ == "__main__":
    main()
