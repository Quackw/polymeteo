from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_consensus_benchmark import build_llbg_consensus_benchmark_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_consensus_benchmark_outputs(REPO_ROOT)
    print(outputs["panel_path"])
    print(outputs["report_path"])
    print(outputs["scorecard_path"])
    print(outputs["timing_path"])
    print(outputs["recommendation_path"])
    print(f"panel_rows={outputs['panel_rows']}")
    print(f"score_rows={outputs['score_rows']}")
    print(f"timing_rows={outputs['timing_rows']}")


if __name__ == "__main__":
    main()
