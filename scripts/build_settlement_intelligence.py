from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_settlement_intelligence import build_settlement_intelligence_outputs  # noqa: E402


def main() -> None:
    outputs = build_settlement_intelligence_outputs(REPO_ROOT)
    print(outputs["map_path"])
    print(outputs["profile_csv_path"])
    print(outputs["registry_path"])
    print(outputs["risk_buckets_path"])


if __name__ == "__main__":
    main()
