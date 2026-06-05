#!/usr/bin/env python3
"""Audit whether weather brain rulebook rules affect the next decision board.

This is model-quality only. It checks the learning loop:

truth -> lesson -> rulebook -> next decision -> audit

No prices, strategy boards, PnL, execution state, live flags, or orders are used.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
RULEBOOK_JSON = ANALYSIS_DIR / "weather_brain_rulebook.json"
GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_rulebook_application_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_rulebook_application_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_rulebook_application_audit.csv"

CORE_LAW = "temperature=heating_path=time_of_day"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def listify(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def bucket_int(value: Any) -> int | None:
    try:
        return int(round(float(str(value).replace(",", "."))))
    except (TypeError, ValueError):
        return None


def visible_buckets(decision: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    primary = bucket_int(decision.get("primary_bucket"))
    if primary is not None:
        out.append(primary)
    for item in listify(decision.get("runner_up_buckets")):
        raw = item.get("bucket") if isinstance(item, Mapping) else item
        parsed = bucket_int(raw)
        if parsed is not None and parsed not in out:
            out.append(parsed)
    return out


def application_rule_rows(rulebook: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        row
        for row in rows(rulebook)
        if row.get("rule_type") in {"city_weather_brain_rule", "source_weather_reasoning"}
    ]


def issue_priority(status: str) -> str:
    if status in {"rule_not_applied", "focus_bucket_not_visible"}:
        return "P0"
    if status in {"decision_missing", "waiting_for_next_decision"}:
        return "P1"
    return "OK"


def rule_applicable_now(rule: Mapping[str, Any], decision: Mapping[str, Any]) -> bool:
    rule_id = str(rule.get("rule_id") or "")
    if rule_id != "taf_vs_observed_heating_path":
        return True
    heating_path = str(decision.get("heating_path") or "")
    weather_trust = str(decision.get("weather_trust_verdict") or "")
    if heating_path == "peak_locked" or weather_trust == "late_weather_context_only":
        return False
    return heating_path in {"building", "accelerating"}


def rule_application_row(rule: Mapping[str, Any], decision: Mapping[str, Any]) -> dict[str, Any]:
    affected = [str(item).upper() for item in listify(rule.get("affected_icaos")) if str(item)]
    icao = affected[0] if affected else ""
    rule_id = str(rule.get("rule_id") or "")
    rule_type = str(rule.get("rule_type") or "")
    focus = bucket_int(rule.get("focus_bucket"))
    applied = rule_id in {str(item) for item in listify(decision.get("applicable_rule_ids"))}
    visible = visible_buckets(decision)

    applicable_now = bool(decision) and rule_applicable_now(rule, decision)

    if not decision:
        status = "decision_missing"
    elif applied and rule_type == "city_weather_brain_rule" and focus is not None and focus not in visible:
        status = "focus_bucket_not_visible"
    elif applied:
        status = "applied_to_decision"
    elif not applicable_now:
        status = "rule_waiting_for_applicable_context"
    elif not applied:
        status = "rule_not_applied"
    else:
        status = "applied_to_decision"

    return {
        "priority": issue_priority(status),
        "icao": icao,
        "rule_id": rule_id,
        "rule_type": rule_type,
        "source_lesson_lane": rule.get("source_lesson_lane"),
        "focus_bucket": focus,
        "decision_local_date": decision.get("local_date"),
        "decision_verdict": decision.get("brain_verdict"),
        "primary_bucket": decision.get("primary_bucket"),
        "visible_buckets": visible,
        "rulebook_applied": bool(decision.get("rulebook_applied")),
        "application_status": status,
        "what_this_means_for_brain": meaning_for_status(status),
        "next_repair": repair_for_status(status),
        "core_law": CORE_LAW,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
    }


def meaning_for_status(status: str) -> str:
    if status == "applied_to_decision":
        return "rulebook is now part of the next weather-brain hypothesis"
    if status == "rule_not_applied":
        return "the head has a rule, but the next decision did not read or attach it"
    if status == "focus_bucket_not_visible":
        return "the rule was read, but the bucket it protects is still absent from the hypothesis"
    if status == "decision_missing":
        return "no next decision row exists for this city yet"
    if status == "rule_waiting_for_applicable_context":
        return "rule is wired, but the current weather phase is not one where it should apply"
    return "wait for next decision cycle"


def repair_for_status(status: str) -> str:
    if status == "applied_to_decision":
        return "validate_against_next_truth"
    if status == "rule_not_applied":
        return "wire_rulebook_rule_into_weather_brain_decision"
    if status == "focus_bucket_not_visible":
        return "keep_rule_focus_bucket_visible_in_primary_or_runner_up"
    if status == "decision_missing":
        return "wait_or_repair_city_decision_input_coverage"
    if status == "rule_waiting_for_applicable_context":
        return "wait_for_active_weather_phase_before_applying_rule"
    return "wait_for_next_cycle"


def build_payload(
    *,
    decision_json: Path = DECISION_JSON,
    rulebook_json: Path = RULEBOOK_JSON,
    gap_repair_json: Path = GAP_REPAIR_JSON,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    decisions = latest_by_icao(read_json(decision_json))
    rulebook = read_json(rulebook_json)
    gap_payload = read_json(gap_repair_json)
    truth_payload = read_json(truth_audit_json)

    out_rows = [
        rule_application_row(rule, decisions.get(str((listify(rule.get("affected_icaos")) or [""])[0]).upper(), {}))
        for rule in application_rule_rows(rulebook)
    ]
    out_rows.sort(key=lambda row: ({"P0": 0, "P1": 1, "OK": 2}.get(str(row.get("priority")), 9), str(row.get("icao"))))
    by_status = Counter(str(row.get("application_status")) for row in out_rows)
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    gap_summary = gap_payload.get("summary") if isinstance(gap_payload.get("summary"), Mapping) else {}
    truth_summary = truth_payload.get("summary") if isinstance(truth_payload.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_rulebook_application_audit",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "orders_sent": 0,
        "core_law": CORE_LAW,
        "summary": {
            "rows": len(out_rows),
            "by_application_status": dict(by_status),
            "by_priority": dict(by_priority),
            "active_p0_rule_application_icaos": [row.get("icao") for row in out_rows if row.get("priority") == "P0"],
            "active_p1_rule_application_icaos": [row.get("icao") for row in out_rows if row.get("priority") == "P1"],
            "applied_city_rule_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("application_status") == "applied_to_decision" and row.get("rule_type") == "city_weather_brain_rule"
            ],
            "applied_reasoning_rule_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("application_status") == "applied_to_decision" and row.get("rule_type") == "source_weather_reasoning"
            ],
            "active_gap_p0_icaos": gap_summary.get("p0_icaos") or [],
            "active_gap_p1_icaos": gap_summary.get("p1_icaos") or [],
            "truth_rows": truth_summary.get("rows") or len(rows(truth_payload)),
            "learning_cycle": "truth -> lesson -> rulebook -> next decision -> audit",
        },
        "rows": out_rows,
        "source_paths": {
            "decision_json": str(decision_json),
            "rulebook_json": str(rulebook_json),
            "gap_repair_json": str(gap_repair_json),
            "truth_audit_json": str(truth_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Rulebook Application Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-brain quality only**. No trading or execution state.",
        "",
        f"Core law: **{payload.get('core_law')}**",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_application_status')}`",
        f"- Active rule-application P0: `{summary.get('active_p0_rule_application_icaos')}`",
        f"- Active quality-gap P0: `{summary.get('active_gap_p0_icaos')}`",
        "",
        "| Priority | ICAO | Rule | Focus | Status | Decision | Visible buckets | Next repair |",
        "|---|---:|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {priority} | `{icao}` | `{rule}` | {focus} | {status} | {decision} | {visible} | {repair} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                rule=row.get("rule_id"),
                focus=row.get("focus_bucket"),
                status=row.get("application_status"),
                decision=row.get("decision_verdict"),
                visible=", ".join(str(item) for item in row.get("visible_buckets") or []),
                repair=row.get("next_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "icao",
    "rule_id",
    "rule_type",
    "source_lesson_lane",
    "focus_bucket",
    "decision_local_date",
    "decision_verdict",
    "primary_bucket",
    "visible_buckets",
    "rulebook_applied",
    "application_status",
    "what_this_means_for_brain",
    "next_repair",
    "core_law",
    "model_quality_only",
    "market_inputs_used",
    "strategy_inputs_used",
    "orders_sent",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["visible_buckets"] = ";".join(str(item) for item in row.get("visible_buckets") or [])
            writer.writerow(flat)


def run_weather_brain_rulebook_application_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_rulebook_application_audit()
    summary = payload["summary"]
    print(
        "weather_brain_rulebook_application_audit "
        f"rows={summary['rows']} status={summary['by_application_status']} "
        f"p0={summary['active_p0_rule_application_icaos']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
