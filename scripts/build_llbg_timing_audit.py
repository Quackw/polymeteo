from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_timing_audit import build_llbg_timing_audit_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_timing_audit_outputs(REPO_ROOT)
    print(outputs["timeline_path"])
    print(outputs["metrics_path"])
    print(outputs["audit_path"])
    print(outputs["boundary_review_path"])
    print(outputs["recommendation_path"])
    print(f"timeline_rows={outputs['timeline_rows']}")
    print(f"metric_rows={outputs['metric_rows']}")


if __name__ == "__main__":
    main()
