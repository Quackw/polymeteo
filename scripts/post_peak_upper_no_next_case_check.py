#!/usr/bin/env python3
"""Build the next-case checklist for post_peak_upper_NO strict.

Read-only. This report explains what has to happen before the branch can move
from evidence collection to manual micro-live review.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.post_peak_upper_no_strict_readiness import (  # noqa: E402
    MIN_STRICT_CAP_CLOSED,
    OUTPUT_JSON as READINESS_JSON,
    TARGET_LABEL,
    build_payload as build_readiness_payload,
    safe_float,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "post_peak_upper_NO_next_case_check.json"
OUTPUT_MD = ANALYSIS_DIR / "post_peak_upper_NO_next_case_check.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def readiness_payload(path: Path) -> Mapping[str, Any]:
    payload = read_json(path, {})
    if isinstance(payload, Mapping) and payload.get("mode") == "post_peak_upper_NO_strict_readiness":
        return payload
    return build_readiness_payload()


def build_payload(
    *,
    readiness_json: Path = READINESS_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    readiness = readiness_payload(readiness_json)
    summary = readiness.get("summary") if isinstance(readiness.get("summary"), Mapping) else {}
    cap = (
        summary.get("cap_0_08_strict_fresh_post_peak")
        if isinstance(summary.get("cap_0_08_strict_fresh_post_peak"), Mapping)
        else {}
    )
    current_rows = readiness.get("current_rows") if isinstance(readiness.get("current_rows"), list) else []
    allowed_rows = readiness.get("allowed_rows") if isinstance(readiness.get("allowed_rows"), list) else []
    closed = int(cap.get("closed") or 0)
    losses = int(cap.get("losses_or_flat") or 0)
    wins = int(cap.get("wins") or 0)
    remaining = max(0, MIN_STRICT_CAP_CLOSED - closed)
    has_clean_current_candidate = bool(allowed_rows)

    next_required_case = {
        "label": TARGET_LABEL,
        "side": "NO",
        "entry_no_price_max": 0.08,
        "source": "fresh and not critical",
        "city": "not degraded and not blocklisted",
        "timing": "mature post-peak window",
        "topology": "fresh NO token and open child market",
        "outcome": "closed strict-fresh case without loss-flat",
        "manual_live": "still disabled; this is evidence collection only",
    }
    next_action = (
        "wait_for_clean_current_candidate"
        if not has_clean_current_candidate
        else "operator_shadow_watch_until_closeout"
    )
    if closed >= MIN_STRICT_CAP_CLOSED and losses == 0 and has_clean_current_candidate:
        next_action = "prepare_manual_micro_live_review_package"
    elif closed >= MIN_STRICT_CAP_CLOSED and losses == 0:
        next_action = "class_ready_wait_for_current_candidate"

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "post_peak_upper_NO_next_case_check",
        "read_only": True,
        "real_money_enabled": False,
        "micro_live_enabled": False,
        "label": TARGET_LABEL,
        "readiness_verdict": readiness.get("readiness_verdict"),
        "current_signal_status": readiness.get("current_signal_status"),
        "closed_needed": MIN_STRICT_CAP_CLOSED,
        "current_cap0.08_strict_fresh": {
            "closed": closed,
            "wins": wins,
            "losses_or_flat": losses,
            "pending": int(cap.get("pending") or 0),
            "win_rate_closed": safe_float(cap.get("win_rate_closed")),
        },
        "remaining_clean_closed_cases": remaining,
        "has_clean_current_candidate": has_clean_current_candidate,
        "current_rows": len(current_rows),
        "allowed_rows": len(allowed_rows),
        "next_required_case": next_required_case,
        "next_action": next_action,
        "blockers": list(readiness.get("hard_blockers") or []),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    cap = payload.get("current_cap0.08_strict_fresh") if isinstance(payload.get("current_cap0.08_strict_fresh"), Mapping) else {}
    required = payload.get("next_required_case") if isinstance(payload.get("next_required_case"), Mapping) else {}
    lines = [
        "# post_peak_upper_NO Next Case Check",
        "",
        "Read-only checklist. No live flags, no orders.",
        "",
        "## Status",
        "",
        f"- Readiness verdict: **{payload.get('readiness_verdict')}**",
        f"- Current signal status: **{payload.get('current_signal_status')}**",
        f"- Cap 0.08 strict fresh: **{cap.get('wins')} / {cap.get('losses_or_flat')} / {cap.get('pending')}**",
        f"- Closed sample: **{cap.get('closed')} / {payload.get('closed_needed')}**",
        f"- Remaining clean closed cases: **{payload.get('remaining_clean_closed_cases')}**",
        f"- Clean current candidate: **{payload.get('has_clean_current_candidate')}**",
        f"- Next action: **{payload.get('next_action')}**",
        f"- Blockers: `{payload.get('blockers')}`",
        "",
        "## Required Next Case",
        "",
    ]
    for key, value in required.items():
        lines.append(f"- {key}: `{value}`")
    return "\n".join(lines) + "\n"


def run_post_peak_upper_no_next_case_check(
    *,
    readiness_json: Path = READINESS_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_payload(readiness_json=readiness_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_post_peak_upper_no_next_case_check()
    cap = payload["current_cap0.08_strict_fresh"]
    print(
        "post_peak_upper_NO_next_case_check "
        f"cap0.08_strict_fresh={cap['wins']}/{cap['losses_or_flat']} "
        f"remaining={payload['remaining_clean_closed_cases']} "
        f"next_action={payload['next_action']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
