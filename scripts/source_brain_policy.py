#!/usr/bin/env python3
"""Shared source-brain policy helpers.

This module keeps the source-role, conflict, and brain-gate policy in one
place so the weather brain does not re-interpret the same runtime source state
in multiple scripts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"
SOURCE_REGISTRY_JSON = CONFIG_DIR / "weather_source_registry.json"
SOURCE_CONFLICT_POLICY_JSON = CONFIG_DIR / "source_conflict_policy.json"
SETTLEMENT_ADAPTER_REGISTRY_JSON = CONFIG_DIR / "settlement_adapter_registry.json"


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item).strip() for item in value if str(item).strip()}
    return {item.strip() for item in str(value or "").replace(";", "|").split("|") if item.strip()}


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if value in (None, ""):
        return []
    return [item.strip() for item in str(value).replace(";", "|").split("|") if item.strip()]


def _merged_entry(payload: Mapping[str, Any], icao: str) -> dict[str, Any]:
    defaults = payload.get("defaults") if isinstance(payload.get("defaults"), Mapping) else {}
    overrides = payload.get("icaos") if isinstance(payload.get("icaos"), Mapping) else {}
    merged = dict(defaults)
    city_override = overrides.get(icao.upper()) if isinstance(overrides.get(icao.upper()), Mapping) else {}
    merged.update(city_override)
    merged["icao"] = icao.upper()
    return merged


def source_registry_entry(icao: str, source_registry_json: Path = SOURCE_REGISTRY_JSON) -> dict[str, Any]:
    return _merged_entry(read_json(source_registry_json, {}), icao)


def settlement_registry_entry(icao: str, settlement_adapter_json: Path = SETTLEMENT_ADAPTER_REGISTRY_JSON) -> dict[str, Any]:
    return _merged_entry(read_json(settlement_adapter_json, {}), icao)


def conflict_policy(policy_json: Path = SOURCE_CONFLICT_POLICY_JSON) -> dict[str, Any]:
    payload = read_json(policy_json, {})
    return payload if isinstance(payload, dict) else {}


def normalized_conflict_class(issues: Any) -> str:
    issue_set = split_flags(issues)
    if "late_context_conflict_advisory" in issue_set:
        return "late_context_conflict_watch"
    if "source_conflict" in issue_set or "weak_source_grade_D_live_block" in issue_set:
        return "hard_source_conflict"
    if "taf_conflict_advisory" in issue_set:
        return "advisory_taf_mapping_conflict"
    if "nowcast_conflict_advisory" in issue_set:
        return "advisory_nowcast_conflict"
    if "weak_source_grade_D_obs_support_advisory" in issue_set:
        return "candidate_for_advisory_downgrade"
    if "weak_source_grade_D_intraday_pending" in issue_set:
        return "grade_only_watch"
    if "medium_source_grade_C_advisory" in issue_set or "medium_source_grade_C" in issue_set:
        return "grade_only_watch"
    return "no_source_conflict"


def effective_brain_grade(
    *,
    raw_source_grade: Any,
    passport_source_grade: Any = None,
    issues: Any = None,
    policy_json: Path = SOURCE_CONFLICT_POLICY_JSON,
) -> str:
    policy = conflict_policy(policy_json)
    overrides = policy.get("effective_grade_overrides") if isinstance(policy.get("effective_grade_overrides"), Mapping) else {}
    issue_set = split_flags(issues)
    for issue in sorted(issue_set):
        override = overrides.get(issue)
        if override:
            return str(override).upper()
    raw_grade = str(raw_source_grade or "").upper()
    if raw_grade in {"A", "B", "C", "D", "F"}:
        return raw_grade
    passport_grade = str(passport_source_grade or "").upper()
    if passport_grade in {"A", "B", "C", "D", "F"}:
        return passport_grade
    return ""


def brain_gate_recommendation(
    *,
    effective_grade: str,
    conflict_class: str,
    issues: Any = None,
    policy_json: Path = SOURCE_CONFLICT_POLICY_JSON,
) -> tuple[str, int | None, str]:
    policy = conflict_policy(policy_json)
    class_policy = policy.get("conflict_classes") if isinstance(policy.get("conflict_classes"), Mapping) else {}
    issue_set = split_flags(issues)
    if effective_grade in {"D", "F"}:
        return "source_repair_required", 20, "effective_grade_hard_block"
    cfg = class_policy.get(conflict_class) if isinstance(class_policy.get(conflict_class), Mapping) else {}
    recommendation = str(cfg.get("brain_gate_recommendation") or "")
    cap = cfg.get("confidence_cap")
    confidence_cap = int(cap) if isinstance(cap, (int, float)) else None
    if recommendation:
        if conflict_class != "no_source_conflict":
            return recommendation, confidence_cap, conflict_class
    if "preview_blocked" in issue_set:
        return "advisory_watch", 62, "preview_blocked"
    if effective_grade == "C":
        return "advisory_watch", 62, "effective_grade_c_watch"
    return "source_clear", 90, "source_clear"
