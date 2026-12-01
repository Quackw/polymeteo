from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_nightly_quality_pack import build_llbg_nightly_quality_pack_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_nightly_quality_pack_outputs(REPO_ROOT)
    print(outputs["quality_pack_path"])
    print(outputs["quality_pack_csv_path"])
    print(outputs["delta_path"])
    print(outputs["status_json_path"])
    print(outputs["operator_card_path"])
    print(f"recommendation={outputs['recommendation']}")
    print(f"risk_classification={outputs['risk_classification']}")


if __name__ == "__main__":
    main()
