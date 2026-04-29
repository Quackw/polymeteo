from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_llbg_source_reliability import build_llbg_source_reliability_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_source_reliability_outputs(REPO_ROOT)
    print(outputs["source_reliability_scores_path"])
    print(outputs["source_reliability_report_path"])
    print(outputs["settlement_crosscheck_path"])
    print(outputs["divergence_map_path"])
    print(outputs["operational_recommendation_path"])
    print(f"score_rows={outputs['score_rows']}")
    print(f"settlement_rows={outputs['settlement_rows']}")


if __name__ == "__main__":
    main()
