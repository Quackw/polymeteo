from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from gates.project_shadow_action_guardrails import build_guardrail_outputs


def main() -> None:
    result = build_guardrail_outputs(REPO_ROOT)
    print(result["guardrails_path"])
    print(result["decision_gate_path"])
    print(result["promotion_criteria_path"])
    print(result["shadow_mode_policy_path"])
    print(result["canary_entry_conditions_path"])
    print(result["blocked_action_log_path"])


if __name__ == "__main__":
    main()
