import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_market_repricing import build_market_repricing_outputs


def main() -> None:
    repo_root = REPO_ROOT
    result = build_market_repricing_outputs(repo_root=repo_root)
    for key, path in result.items():
        print(f"{key}: {path}")


if __name__ == "__main__":
    main()
