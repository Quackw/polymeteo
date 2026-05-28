#!/usr/bin/env python3
"""Explain how each city can move toward trading readiness.

Read-only. This sits above city_passport_matrix and turns the passport into
operator-focused upgrade steps: why the city is rated where it is, what must
be fixed next, and whether it can help complete Upper-NO micro-live evidence.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
EVIDENCE_GAP_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_evidence_gap.json"
OUTPUT_JSON = ANALYSIS_DIR / "city_upgrade_path.json"
OUTPUT_MD = ANALYSIS_DIR / "city_upgrade_path.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_upgrade_path.csv"

GRADE_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 4}
UPPER_NO_STRATEGY = "post_peak_upper_NO"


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


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_codes(value: Any) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return [part for part in str(value).replace(",", "|").split("|") if part]


def evidence_gap_summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    gap = payload.get("gap_summary")
    return gap if isinstance(gap, Mapping) else {}


def source_clean_enough(row: Mapping[str, Any]) -> bool:
    grade = str(row.get("source_grade") or "").upper()
    status = str(row.get("source_status") or "").lower()
    issues = "|".join(split_codes(row.get("source_issues")) + split_codes(row.get("stabilization_reasons")))
    if status == "critical" or grade in {"D", "F"}:
        return False
    if any(code in issues for code in ("source_conflict", "actual_bucket_not_scanned", "missing_actual_bucket")):
        return False
    return True


def market_clean_enough(row: Mapping[str, Any]) -> bool:
    quote_rows = int(safe_float(row.get("hub_quote_rows"), safe_float(row.get("quote_rows"), 0)) or 0)
    accepting = int(safe_float(row.get("hub_accepting_rows"), 0) or 0)
    return quote_rows > 0 and accepting > 0


def upper_no_evidence_focus(row: Mapping[str, Any]) -> str:
    strategy = str(row.get("router_strategy") or "")
    price = safe_float(row.get("router_price"))
    permission = str(row.get("router_permission") or "")
    phase = str(row.get("thermal_phase") or row.get("router_phase") or "")
    if strategy != UPPER_NO_STRATEGY:
        return "not_upper_no_focus"
    if not source_clean_enough(row):
        return "upper_no_source_blocked"
    if not market_clean_enough(row):
        return "upper_no_market_blocked"
    if price is None:
        return "upper_no_missing_price"
    if price <= 0.08 and phase in {"spent_or_plateau", "post_peak_stall", "past_peak"}:
        return "near_evidence_candidate"
    if price <= 0.12:
        return "watch_price_near_cap"
    if permission == "shadow":
        return "shadow_but_not_strict_cap"
    return "watch_only"


def next_grade(row: Mapping[str, Any]) -> str:
    rating = str(row.get("rating") or "U")
    if rating == "A":
        return "A"
    if rating == "B":
        return "A"
    if rating == "C":
        return "B"
    if rating == "D":
        return "C"
    return "C"


def blockers(row: Mapping[str, Any]) -> list[str]:
    output: list[str] = []
    if not source_clean_enough(row):
        output.append("repair_source")
    if not market_clean_enough(row):
        output.append("restore_market_quotes")
    if row.get("actual_bucket_scanned") is False:
        output.append("scan_actual_bucket")
    strategy = str(row.get("router_strategy") or "none")
    permission = str(row.get("router_permission") or "none")
    if strategy == "none":
        output.append("wait_for_current_core_candidate")
    if permission in {"none", "blocked"}:
        output.append("wait_for_corridor_or_shadow_pass")
    if "closeout_mode" in "|".join(split_codes(row.get("source_issues")) + split_codes(row.get("strategy_blockers"))):
        output.append("collect_closeout_evidence")
    if strategy in {"yes_ladder_hot", "printed_bucket_market_lag", "confirmed_bucket_lag"}:
        output.append("keep_yes_lag_shadow_until_exit_proof")
    if strategy == UPPER_NO_STRATEGY and upper_no_evidence_focus(row) != "near_evidence_candidate":
        output.append("wait_for_upper_no_strict_price_or_clean_closeout")
    return list(dict.fromkeys(output))


def upgrade_action(row: Mapping[str, Any], row_blockers: Sequence[str]) -> str:
    rating = str(row.get("rating") or "U")
    focus = upper_no_evidence_focus(row)
    if rating == "A":
        return "hold_live_candidate_and_require_manual_confirm"
    if focus == "near_evidence_candidate":
        return "prioritize_for_upper_no_clean_closeout"
    if "repair_source" in row_blockers:
        return "repair_source_before_strategy_promotion"
    if "restore_market_quotes" in row_blockers:
        return "restore_market_quote_coverage"
    if "keep_yes_lag_shadow_until_exit_proof" in row_blockers:
        return "collect_yes_lag_exit_proof"
    if rating == "B":
        return "collect_closeout_then_review_for_A"
    if rating == "C":
        return "promote_to_shadow_candidate_when_router_passes"
    return "fill_missing_passport_data"


def build_row(row: Mapping[str, Any], gap: Mapping[str, Any]) -> Dict[str, Any]:
    row_blockers = blockers(row)
    focus = upper_no_evidence_focus(row)
    needed = int(gap.get("needed_clean_closes") or 0)
    priority = 0
    if focus == "near_evidence_candidate":
        priority += 100
    if str(row.get("rating")) == "B":
        priority += 40
    if source_clean_enough(row):
        priority += 15
    if market_clean_enough(row):
        priority += 15
    price = safe_float(row.get("router_price"))
    if price is not None and price <= 0.08:
        priority += 20
    if row_blockers:
        priority -= min(len(row_blockers) * 8, 40)
    return {
        "icao": row.get("icao"),
        "city": row.get("city"),
        "rating": row.get("rating"),
        "next_rating": next_grade(row),
        "readiness": row.get("readiness"),
        "profile": row.get("profile"),
        "thermal_phase": row.get("thermal_phase"),
        "plateau_proof": row.get("plateau_proof"),
        "source_grade": row.get("source_grade"),
        "router_strategy": row.get("router_strategy"),
        "router_permission": row.get("router_permission"),
        "router_price": row.get("router_price"),
        "promotion_lane": row.get("promotion_lane"),
        "upgrade_priority": priority,
        "upgrade_action": upgrade_action(row, row_blockers),
        "upgrade_blockers": row_blockers,
        "upper_no_evidence_focus": focus,
        "upper_no_clean_closes_needed": needed,
        "why_here": explain_rating(row),
        "next_step": explain_next_step(row, row_blockers, focus),
    }


def explain_rating(row: Mapping[str, Any]) -> str:
    rating = str(row.get("rating") or "U")
    strategy = str(row.get("router_strategy") or "none")
    permission = str(row.get("router_permission") or "none")
    if rating == "B":
        return f"shadow candidate via {strategy}/{permission}, but not live-approved"
    if rating == "C":
        return "covered city with source/market visibility, waiting for stronger corridor or proof"
    if rating == "D":
        return "degraded or blocked by source/mechanics"
    if rating == "A":
        return "live candidate, still requires manual confirm"
    return "passport data incomplete"


def explain_next_step(row: Mapping[str, Any], row_blockers: Sequence[str], focus: str) -> str:
    if focus == "near_evidence_candidate":
        return "watch this city for clean Upper-NO closeout toward 8/8"
    if "repair_source" in row_blockers:
        return "clear source conflict/critical flags for repeated cycles"
    if "restore_market_quotes" in row_blockers:
        return "restore current Polymarket quote rows and token coverage"
    if "keep_yes_lag_shadow_until_exit_proof" in row_blockers:
        return "keep strategy in shadow until target/stop exit proof exists"
    if "wait_for_corridor_or_shadow_pass" in row_blockers:
        return "wait for router/corridor pass in the correct local time window"
    return "continue collecting passport and closeout evidence"


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    evidence_gap_json: Path = EVIDENCE_GAP_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    passport_payload = read_json(passport_json, {})
    gap_payload = read_json(evidence_gap_json, {})
    gap = evidence_gap_summary(gap_payload if isinstance(gap_payload, Mapping) else {})
    upgrade_rows = [build_row(row, gap) for row in rows(passport_payload)]
    upgrade_rows.sort(
        key=lambda row: (
            -int(row.get("upgrade_priority") or 0),
            GRADE_ORDER.get(str(row.get("rating") or "U"), 9),
            str(row.get("icao") or ""),
        )
    )
    focus_counts = Counter(str(row.get("upper_no_evidence_focus")) for row in upgrade_rows)
    action_counts = Counter(str(row.get("upgrade_action")) for row in upgrade_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_upgrade_path",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "city_passport_matrix": str(passport_json),
            "upper_no_micro_live_evidence_gap": str(evidence_gap_json),
        },
        "summary": {
            "cities": len(upgrade_rows),
            "by_rating": dict(Counter(str(row.get("rating")) for row in upgrade_rows)),
            "by_upgrade_action": dict(action_counts),
            "upper_no_focus": dict(focus_counts),
            "upper_no_clean_closes_needed": int(gap.get("needed_clean_closes") or 0),
            "nearest_upper_no_evidence_candidates": [
                row.get("icao")
                for row in upgrade_rows
                if row.get("upper_no_evidence_focus") == "near_evidence_candidate"
            ][:10],
        },
        "rows": upgrade_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# City Upgrade Path",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only upgrade path. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Ratings: `{summary.get('by_rating')}`",
        f"- Actions: `{summary.get('by_upgrade_action')}`",
        f"- Upper-NO focus: `{summary.get('upper_no_focus')}`",
        f"- Upper-NO clean closes needed: **{summary.get('upper_no_clean_closes_needed')}**",
        f"- Nearest Upper-NO evidence candidates: `{summary.get('nearest_upper_no_evidence_candidates')}`",
        "",
        "| Priority | ICAO | Rating | Next | Strategy | Price | Action | Blockers | Next step |",
        "| ---: | --- | --- | --- | --- | ---: | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        blockers_text = ",".join(str(item) for item in row.get("upgrade_blockers") or [])
        lines.append(
            f"| {row.get('upgrade_priority')} | `{row.get('icao')}` | {row.get('rating')} | "
            f"{row.get('next_rating')} | {row.get('router_strategy')} | {row.get('router_price')} | "
            f"{row.get('upgrade_action')} | {blockers_text} | {row.get('next_step')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "upgrade_priority",
    "icao",
    "city",
    "rating",
    "next_rating",
    "readiness",
    "profile",
    "thermal_phase",
    "plateau_proof",
    "source_grade",
    "router_strategy",
    "router_permission",
    "router_price",
    "promotion_lane",
    "upgrade_action",
    "upgrade_blockers",
    "upper_no_evidence_focus",
    "upper_no_clean_closes_needed",
    "why_here",
    "next_step",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, upgrade_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in upgrade_rows:
            flat = dict(row)
            if isinstance(flat.get("upgrade_blockers"), list):
                flat["upgrade_blockers"] = "|".join(str(item) for item in flat["upgrade_blockers"])
            writer.writerow(flat)


def run_city_upgrade_path(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_city_upgrade_path()
    summary = payload.get("summary") or {}
    print(
        "city_upgrade_path "
        f"cities={summary.get('cities')} "
        f"needed={summary.get('upper_no_clean_closes_needed')} "
        f"candidates={summary.get('nearest_upper_no_evidence_candidates')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
