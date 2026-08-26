import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_nightly_decision import build_nightly_decision_outputs


def main() -> None:
    result = build_nightly_decision_outputs(REPO_ROOT)
    for key, path in result.items():
        print(f"{key}: {path}")


if __name__ == "__main__":
    main()

