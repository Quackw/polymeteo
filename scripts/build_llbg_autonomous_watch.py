from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.project_llbg_autonomous_watch import build_llbg_autonomous_watch_outputs  # noqa: E402


def main() -> None:
    outputs = build_llbg_autonomous_watch_outputs(REPO_ROOT)
    print(outputs["watch_md_path"])
    print(outputs["watch_csv_path"])
    print(outputs["bucket_rank_path"])
    print(outputs["source_trust_refresh_path"])
    print(outputs["timing_lag_audit_path"])
    print(outputs["consensus_refresh_path"])
    print(f"state={outputs['state']}")


if __name__ == "__main__":
    main()
