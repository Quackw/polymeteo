from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: runtime preview-only policy gate for the canonical live contour.

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from gates.project_shadow_action_guardrails import (
    evaluate_city_guardrails,
    load_csv_rows,
    load_json,
)


CURRENT_FIELDNAMES = [
    "icao",
    "city",
    "signal_time_utc",
    "signal_signature",
    "decision",
    "decision_reason",
    "contract_label",
    "edge_pct",
    "confidence",
    "signal_confidence",
    "gate_confidence",
    "confidence_threshold",
    "confidence_margin",
    "threshold_mode",
    "preview_verdict",
    "preview_status",
    "requested_mode",
    "allowed_mode",
    "blocked",
    "nightly_zone",
    "action_candidate",
    "ops_tag",
    "evidence_state",
    "latest_verification_quality",
    "freshness_band",
    "market_window_band",
    "timing_status",
    "peak_timing_error_h",
    "preview_pressure_class",
    "preview_subset_candidate",
    "preview_subset_reason",
    "blocking_gates",
    "blocking_reason",
    "preview_last_changed_at_utc",
    "preview_last_seen_at_utc",
    "preview_cycles_in_state",
    "preview_transition_count",
    "state_fingerprint",
    "updated_at_utc",
]

HISTORY_FIELDNAMES = [
    "cycle_at_utc",
    *[
        field
        for field in CURRENT_FIELDNAMES
        if field
        not in {
            "preview_last_changed_at_utc",
            "preview_last_seen_at_utc",
            "preview_cycles_in_state",
            "preview_transition_count",
            "updated_at_utc",
        }
    ],
    "changed_since_previous",
    "updated_at_utc",
]

TIMELINE_FIELDNAMES = [
    "icao",
    "city",
    "segment_index",
    "segment_started_at_utc",
    "segment_last_seen_at_utc",
    "cycles_in_state",
    "preview_verdict",
    "preview_status",
    "requested_mode",
    "allowed_mode",
    "decision",
    "decision_reason",
    "contract_label",
    "edge_pct",
    "confidence",
    "confidence_threshold",
    "confidence_margin",
    "signal_confidence",
    "gate_confidence",
    "nightly_zone",
    "freshness_band",
    "market_window_band",
    "timing_status",
    "preview_pressure_class",
    "blocking_gates",
    "blocking_reason",
    "signal_time_utc",
    "state_fingerprint",
]

ROLLUP_SCHEMA_VERSION = 1
ROLLUP_FILENAME = "preview_gate_rollup.json"
MAX_HISTORY_CSV_HOT_PATH_BYTES = 25 * 1024 * 1024


def _iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _boolish(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def _render_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    if not rows:
        return "_no rows_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _map_preview_verdict(evaluation: Dict[str, object]) -> Tuple[str, str]:
    requested_mode = str(evaluation.get("requested_mode") or "shadow")
    allowed_mode = str(evaluation.get("allowed_mode") or "shadow")
    blocked = bool(evaluation.get("blocked"))

    if not blocked and allowed_mode in {"preview", "canary", "live"}:
        return ("allow_preview", "preview_candidate")
    if blocked and allowed_mode == "preview" and requested_mode in {"preview", "canary", "live"}:
        return ("needs_review", "preview_candidate")
    return ("block_preview", "blocked")


def _state_fingerprint(row: Dict[str, object]) -> str:
    parts = [
        row.get("signal_signature"),
        row.get("decision"),
        row.get("contract_label"),
        row.get("preview_verdict"),
        row.get("preview_status"),
        row.get("requested_mode"),
        row.get("allowed_mode"),
        row.get("nightly_zone"),
        row.get("action_candidate"),
        row.get("freshness_band"),
        row.get("market_window_band"),
        row.get("timing_status"),
        row.get("preview_pressure_class"),
        row.get("preview_subset_candidate"),
        row.get("blocking_gates"),
        row.get("blocking_reason"),
    ]
    return "|".join(str(part or "").strip() for part in parts)


def _signal_signature(decision: str, contract_label: Optional[str]) -> str:
    normalized_decision = str(decision or "").strip() or "signal"
    normalized_contract = str(contract_label or "").strip()
    return f"{normalized_decision}:{normalized_contract}" if normalized_contract else normalized_decision


def _confidence_threshold_for_mode(mode: str) -> Optional[float]:
    normalized = str(mode or "").strip().lower()
    if normalized == "live":
        return 90.0
    if normalized == "canary":
        return 80.0
    if normalized == "preview":
        return 68.0
    if normalized == "shadow":
        return 0.0
    return None


def _gate_set(row: Dict[str, object]) -> set[str]:
    return {
        item.strip()
        for item in str(row.get("blocking_gates") or "").split(",")
        if item.strip()
    }


def _is_startup_pressure(row: Dict[str, object]) -> bool:
    blocking_reason = str(row.get("blocking_reason") or "")
    return (
        "runtime cycle not stable" in blocking_reason
        or "METAR pipeline is not fresh" in blocking_reason
    )


def _preview_pressure_class(row: Dict[str, object]) -> str:
    verdict = str(row.get("preview_verdict") or "")
    if verdict == "allow_preview":
        return "allow_ready"
    if verdict == "needs_review":
        return "manual_review"
    if verdict != "block_preview":
        return "unknown"

    if _is_startup_pressure(row):
        return "startup_transitional"

    gates = _gate_set(row)
    market_window_band = str(row.get("market_window_band") or "")
    timing_status = str(row.get("timing_status") or "")
    confidence_margin = _safe_float(row.get("confidence_margin"))

    if "shadow_only_policy" in gates:
        return "shadow_only_policy"
    if "promotion_ceiling" in gates or "evidence_gate" in gates:
        return "promotion_or_evidence"
    if "regime_gate" in gates and market_window_band in {"closed", "tight"}:
        return "late_day_regime_lock"
    if "market_sanity_gate" in gates or "lead_lag_gate" in gates:
        return "market_structural"
    if "peak_timing_gate" in gates or timing_status in {"blind", "unstable"}:
        return "timing_structural"
    if confidence_margin is not None and confidence_margin < 0:
        return "threshold_pressure"
    return "other_block"


def _preview_subset_candidate_reason(row: Dict[str, object]) -> str:
    if str(row.get("preview_verdict") or "") == "allow_preview":
        return "already passes preview gate"
    if str(row.get("preview_verdict") or "") != "block_preview":
        return ""
    gates = _gate_set(row)
    market_window_band = str(row.get("market_window_band") or "")
    timing_status = str(row.get("timing_status") or "")
    confidence_margin = _safe_float(row.get("confidence_margin"))
    freshness_band = str(row.get("freshness_band") or "")
    nightly_zone = str(row.get("nightly_zone") or "")
    decision = str(row.get("decision") or "")

    if freshness_band != "fresh":
        return ""
    if nightly_zone not in {"green", "amber"}:
        return ""
    if decision == "NO_TRADE":
        return ""
    if market_window_band not in {"open", "tight"}:
        return ""
    if timing_status in {"blind", "unstable"}:
        return ""
    if confidence_margin is not None and confidence_margin < 0:
        return ""
    if gates.intersection({"shadow_only_policy", "promotion_ceiling", "evidence_gate", "market_sanity_gate", "peak_timing_gate"}):
        return ""
    if not gates.intersection({"lead_lag_gate", "regime_gate"}):
        return ""
    if "regime_gate" in gates and market_window_band == "tight":
        return "otherwise usable signal, but current window is already tightening into regime lock"
    if "regime_gate" in gates and market_window_band == "open":
        return "otherwise usable signal, but regime gate still blocks current window"
    if "lead_lag_gate" in gates:
        return "otherwise usable signal, but latest lead-lag evidence is not yet strong enough"
    return ""


def _history_sort_key(row: Dict[str, object]) -> str:
    return str(row.get("cycle_at_utc") or row.get("updated_at_utc") or "")


def _fallback_policy_reason(maturity_row: Dict[str, str]) -> Tuple[str, str, str, str]:
    decision = str(maturity_row.get("decision") or "").strip()
    stage = str(maturity_row.get("maturity_stage") or "").strip()
    readiness = str(maturity_row.get("trade_readiness") or "").strip()
    remaining = str(maturity_row.get("remaining_forward_days") or "").strip()
    base_status = str(maturity_row.get("base_status") or "").strip()
    base_reason = str(maturity_row.get("blocking_reason") or "").strip()

    if base_status == "BASE_CONFIG_ERROR" or readiness == "blocked":
        reason = "preview gate blocked: city base/config/data contract is not ready"
        if base_reason:
            reason = f"{reason}: {base_reason}"
        return (
            "block_preview",
            "blocked",
            "base_config_error",
            reason,
        )

    if readiness == "live_micro_allowed_by_current_guardrails":
        return (
            "needs_review",
            "preview_candidate",
            "policy_artifact_gap",
            "preview gate needs review: city is live-micro mature, but nightly policy rows are missing",
        )
    if decision == "PROMOTION_REVIEW":
        return (
            "needs_review",
            "preview_candidate",
            "promotion_review_required",
            "preview gate needs review: city passed forward floor, but promotion review has not been applied to policy rows",
        )
    if "closeout" in stage or decision == "BLOCK_CLOSEOUT_REVIEW":
        return (
            "block_preview",
            "blocked",
            "closeout_review_required",
            "preview gate blocked: settlement/source closeout review is still required for this city",
        )
    if remaining and remaining not in {"0", "0.0"}:
        return (
            "block_preview",
            "blocked",
            "forward_collection_required",
            f"preview gate blocked: city needs {remaining} more forward snapshot day(s)",
        )
    if decision.startswith("HOLD_WEAK_EDGE"):
        return (
            "block_preview",
            "blocked",
            "weak_edge_review_required",
            "preview gate blocked: forward floor is met but closed NO/avoid evidence is not yet strong enough",
        )
    if decision.startswith("HOLD_SUPPORT") or "support" in stage:
        return (
            "block_preview",
            "blocked",
            "support_only_policy",
            "preview gate blocked: city is support-only and not a trading base",
        )
    return (
        "block_preview",
        "blocked",
        "maturity_policy_block",
        "preview gate blocked: city has maturity coverage but is not approved for preview/live action",
    )


def _maturity_fallback_row(
    *,
    icao: str,
    city: str,
    decision: str,
    decision_reason: str,
    edge_pct: Optional[float],
    contract_label: Optional[str],
    confidence: Optional[float],
    maturity_row: Dict[str, str],
    evaluated_at_utc: str,
) -> Dict[str, object]:
    preview_verdict, preview_status, blocking_gates, blocking_reason = _fallback_policy_reason(maturity_row)
    threshold_mode = "preview" if preview_verdict == "needs_review" else "shadow"
    row = {
        "icao": icao,
        "city": city,
        "signal_time_utc": "",
        "signal_signature": _signal_signature(decision, contract_label),
        "decision": decision,
        "decision_reason": decision_reason,
        "contract_label": contract_label or "",
        "edge_pct": edge_pct,
        "confidence": confidence,
        "signal_confidence": confidence,
        "gate_confidence": confidence,
        "confidence_threshold": _confidence_threshold_for_mode(threshold_mode),
        "confidence_margin": "",
        "threshold_mode": threshold_mode,
        "preview_verdict": preview_verdict,
        "preview_status": preview_status,
        "requested_mode": threshold_mode,
        "allowed_mode": "shadow",
        "blocked": True,
        "nightly_zone": "amber" if preview_verdict == "needs_review" else "red",
        "action_candidate": maturity_row.get("decision") or maturity_row.get("maturity_stage") or "",
        "ops_tag": "promotion-review" if preview_verdict == "needs_review" else "maturity-block",
        "evidence_state": maturity_row.get("maturity_stage") or "",
        "latest_verification_quality": "",
        "freshness_band": "",
        "market_window_band": "",
        "timing_status": "",
        "peak_timing_error_h": "",
        "blocking_gates": blocking_gates,
        "blocking_reason": blocking_reason,
        "updated_at_utc": evaluated_at_utc,
    }
    if confidence is not None and row["confidence_threshold"] not in (None, ""):
        row["confidence_margin"] = round(confidence - float(row["confidence_threshold"]), 2)
    row["preview_pressure_class"] = _preview_pressure_class(row)
    row["preview_subset_candidate"] = "false"
    row["preview_subset_reason"] = ""
    row["state_fingerprint"] = _state_fingerprint(row)
    return row


def _missing_policy_row(
    *,
    icao: str,
    city: str,
    decision: str,
    decision_reason: str,
    edge_pct: Optional[float],
    contract_label: Optional[str],
    confidence: Optional[float],
    evaluated_at_utc: str,
) -> Dict[str, object]:
    row = {
        "icao": icao,
        "city": city,
        "signal_time_utc": "",
        "signal_signature": _signal_signature(decision, contract_label),
        "decision": decision,
        "decision_reason": decision_reason,
        "contract_label": contract_label or "",
        "edge_pct": edge_pct,
        "confidence": confidence,
        "signal_confidence": confidence,
        "gate_confidence": "",
        "confidence_threshold": "",
        "confidence_margin": "",
        "threshold_mode": "shadow",
        "preview_verdict": "block_preview",
        "preview_status": "blocked",
        "requested_mode": "shadow",
        "allowed_mode": "shadow",
        "blocked": True,
        "nightly_zone": "",
        "action_candidate": "",
        "ops_tag": "",
        "evidence_state": "",
        "latest_verification_quality": "",
        "freshness_band": "",
        "market_window_band": "",
        "timing_status": "",
        "peak_timing_error_h": "",
        "blocking_gates": "policy_missing",
        "blocking_reason": "preview gate blocked: nightly policy rows are missing for this city",
        "updated_at_utc": evaluated_at_utc,
    }
    row["state_fingerprint"] = _state_fingerprint(row)
    return row


def _latest_non_empty_history_rows(history_path: Path) -> List[Dict[str, object]]:
    rows = load_csv_rows(history_path)
    if not rows:
        return []
    latest_cycle = ""
    for row in rows:
        cycle = str(row.get("cycle_at_utc") or "")
        if cycle:
            latest_cycle = max(latest_cycle, cycle)
    if not latest_cycle:
        return []
    latest_rows = [dict(row) for row in rows if str(row.get("cycle_at_utc") or "") == latest_cycle]
    for row in latest_rows:
        row.pop("cycle_at_utc", None)
        row.pop("changed_since_previous", None)
    return latest_rows


def _load_maturity_rows(report_dir: Path) -> Dict[str, Dict[str, str]]:
    maturity_rows = {
        row["icao"]: row
        for row in load_csv_rows(report_dir / "city_maturity_report.csv")
        if row.get("icao")
    }
    promotion_rows = {
        row["icao"]: row
        for row in load_csv_rows(report_dir / "city_promotion_review.csv")
        if row.get("icao")
    }
    # Promotion review is the more specific policy artifact when present, but
    # it is often a focus subset. Keep maturity fallback for every city absent
    # from the promotion subset so preview does not report a false policy gap.
    return {**maturity_rows, **promotion_rows}


def evaluate_runtime_preview_rows(
    *,
    stations: Dict,
    state: Dict,
    repo_root: Path,
    evaluated_at_utc: Optional[str] = None,
) -> List[Dict[str, object]]:
    report_dir = repo_root / "reports" / "analysis"
    positioning_rows = {row["icao"]: row for row in load_csv_rows(report_dir / "current_positioning_matrix.csv")}
    city_rows = {row["icao"]: row for row in load_csv_rows(report_dir / "city_status_matrix.csv")}
    readiness_rows = load_csv_rows(report_dir / "confidence_activation_readiness.csv")
    reliability_rows = {row["icao"]: row for row in load_csv_rows(report_dir / "source_city_reliability.csv")}
    maturity_rows = _load_maturity_rows(report_dir)
    runtime_snapshot = load_json(repo_root / "runtime" / "polymeteo_minute_state.json")
    source_statuses = runtime_snapshot.get("sources") or {}
    runtime_issues = runtime_snapshot.get("issues") or {}
    evaluated_at_utc = evaluated_at_utc or _iso_now_utc()

    rows: List[Dict[str, object]] = []
    for icao, cfg in stations.items():
        station_state = state.get(icao)
        if not station_state:
            continue
        last_signal = station_state.get("last_signal_snapshot") or {}
        last_decision = station_state.get("last_decision_info") or {}
        decision = str(last_decision.get("decision") or last_signal.get("decision") or "").strip()
        if not decision and not last_signal:
            continue

        decision_reason = str(last_decision.get("reason") or last_signal.get("decision_reason") or "").strip()
        edge_pct = _safe_float((station_state.get("last_edge_info") or {}).get("edge_pct") or last_signal.get("edge_pct"))
        contract_label = (station_state.get("last_edge_info") or {}).get("contract_label") or last_signal.get("contract_label")
        confidence = _safe_float(last_signal.get("confidence") or station_state.get("confidence"))
        signal_confidence = confidence
        city = str(cfg.get("name") or icao)

        positioning_row = positioning_rows.get(icao)
        city_row = city_rows.get(icao)
        if not positioning_row or not city_row or not readiness_rows:
            maturity_row = maturity_rows.get(icao)
            if maturity_row and readiness_rows:
                rows.append(
                    _maturity_fallback_row(
                        icao=icao,
                        city=city,
                        decision=decision,
                        decision_reason=decision_reason,
                        edge_pct=edge_pct,
                        contract_label=contract_label,
                        confidence=confidence,
                        maturity_row=maturity_row,
                        evaluated_at_utc=evaluated_at_utc,
                    )
                )
                continue
            rows.append(
                _missing_policy_row(
                    icao=icao,
                    city=city,
                    decision=decision,
                    decision_reason=decision_reason,
                    edge_pct=edge_pct,
                    contract_label=contract_label,
                    confidence=confidence,
                    evaluated_at_utc=evaluated_at_utc,
                )
            )
            continue

        reliability_row = reliability_rows.get(icao, {})
        evaluation = evaluate_city_guardrails(
            positioning_row=positioning_row,
            city_row=city_row,
            weak_sample=_boolish(reliability_row.get("weak_sample_flag")),
            readiness_rows=readiness_rows,
            source_statuses=source_statuses,
            runtime_issues=runtime_issues,
        )
        preview_verdict, preview_status = _map_preview_verdict(evaluation)
        blocking_gates = evaluation.get("blocking_gates")
        blocking_reason = evaluation.get("blocking_reason")
        requested_mode = str(evaluation.get("requested_mode") or "shadow")
        gate_confidence = _safe_float(evaluation.get("confidence"))
        confidence_threshold = _confidence_threshold_for_mode(requested_mode)
        confidence_margin = None
        if gate_confidence is not None and confidence_threshold is not None:
            confidence_margin = round(gate_confidence - confidence_threshold, 2)
        if preview_verdict == "block_preview" and not blocking_reason:
            maturity_row = maturity_rows.get(icao, {})
            if maturity_row.get("trade_readiness") == "live_micro_allowed_by_current_guardrails":
                blocking_gates = blocking_gates or "no_current_action_signal"
                blocking_reason = "city is live-micro eligible, but current runtime decision has no YES/NO action signal"
            else:
                blocking_gates = blocking_gates or "shadow_only_policy"
                blocking_reason = "preview gate blocked: nightly policy keeps this city in shadow-only mode"
        row = {
            "icao": icao,
            "city": city,
            "signal_time_utc": last_signal.get("timestamp_utc") or "",
            "signal_signature": _signal_signature(decision, contract_label),
            "decision": decision,
            "decision_reason": decision_reason,
            "contract_label": contract_label or "",
            "edge_pct": edge_pct,
            "confidence": confidence,
            "signal_confidence": signal_confidence,
            "gate_confidence": gate_confidence,
            "confidence_threshold": confidence_threshold,
            "confidence_margin": confidence_margin,
            "threshold_mode": requested_mode,
            "preview_verdict": preview_verdict,
            "preview_status": preview_status,
            "requested_mode": requested_mode,
            "allowed_mode": evaluation.get("allowed_mode"),
            "blocked": evaluation.get("blocked"),
            "nightly_zone": evaluation.get("nightly_zone"),
            "action_candidate": evaluation.get("action_candidate"),
            "ops_tag": evaluation.get("ops_tag"),
            "evidence_state": evaluation.get("evidence_state"),
            "latest_verification_quality": evaluation.get("latest_verification_quality"),
            "freshness_band": evaluation.get("freshness_band"),
            "market_window_band": evaluation.get("market_window_band"),
            "timing_status": evaluation.get("timing_status"),
            "peak_timing_error_h": evaluation.get("peak_timing_error_h"),
            "preview_pressure_class": "",
            "preview_subset_candidate": "",
            "preview_subset_reason": "",
            "blocking_gates": blocking_gates,
            "blocking_reason": blocking_reason,
            "updated_at_utc": evaluated_at_utc,
        }
        maturity_row = maturity_rows.get(icao, {})
        if (
            maturity_row.get("trade_readiness") == "live_micro_allowed_by_current_guardrails"
            and str(row.get("blocking_gates") or "") == "shadow_only_policy"
        ):
            row["blocking_gates"] = "no_current_action_signal"
            row["blocking_reason"] = "city is live-micro eligible, but current runtime decision has no YES/NO action signal"
        row["preview_pressure_class"] = _preview_pressure_class(row)
        subset_reason = _preview_subset_candidate_reason(row)
        row["preview_subset_candidate"] = "true" if subset_reason else "false"
        row["preview_subset_reason"] = subset_reason
        row["state_fingerprint"] = _state_fingerprint(row)
        rows.append(row)

    rows.sort(
        key=lambda row: (
            {"allow_preview": 0, "needs_review": 1, "block_preview": 2}.get(str(row.get("preview_verdict") or ""), 9),
            -abs(_safe_float(row.get("edge_pct")) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return rows


def _append_preview_gate_history(
    *,
    history_path: Path,
    rows: Sequence[Dict[str, object]],
    cycle_at_utc: str,
) -> List[Dict[str, object]]:
    rollup_path = history_path.with_name(ROLLUP_FILENAME)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = history_path.exists()
    existing_header: List[str] = []
    if file_exists:
        with history_path.open("r", encoding="utf-8", newline="") as handle:
            existing_header = next(csv.reader(handle), [])
    schema_changed = file_exists and existing_header != HISTORY_FIELDNAMES
    if schema_changed:
        existing_rows = load_csv_rows(history_path)
        last_fingerprint_by_icao = {
            str(row.get("icao") or ""): str(row.get("state_fingerprint") or "")
            for row in existing_rows
            if row.get("icao")
        }
        segments_by_icao: Dict[str, List[Dict[str, object]]] = {}
        mode = "w"
        with history_path.open(mode, encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=HISTORY_FIELDNAMES)
            writer.writeheader()
            for existing_row in existing_rows:
                writer.writerow({field: existing_row.get(field, "") for field in HISTORY_FIELDNAMES})
            for row in rows:
                icao = str(row.get("icao") or "")
                state_fingerprint = str(row.get("state_fingerprint") or _state_fingerprint(row))
                changed = state_fingerprint != last_fingerprint_by_icao.get(icao, "")
                history_row = {
                    "cycle_at_utc": cycle_at_utc,
                    **{
                        field: row.get(field, "")
                        for field in HISTORY_FIELDNAMES
                        if field not in {"cycle_at_utc", "changed_since_previous"}
                    },
                    "state_fingerprint": state_fingerprint,
                    "changed_since_previous": "true" if changed else "false",
                }
                writer.writerow(history_row)
                existing_rows.append(history_row)
                last_fingerprint_by_icao[icao] = state_fingerprint
        timeline_rows, _current_streaks = _build_preview_decision_timeline(existing_rows)
        for segment in timeline_rows:
            icao = str(segment.get("icao") or "")
            if not icao:
                continue
            segment_copy = dict(segment)
            segment_copy.pop("segment_index", None)
            segments_by_icao.setdefault(icao, []).append(segment_copy)
        _write_preview_gate_rollup(
            rollup_path=rollup_path,
            history_path=history_path,
            last_fingerprint_by_icao=last_fingerprint_by_icao,
            segments_by_icao=segments_by_icao,
            history_rows_total=len(existing_rows),
        )
        return existing_rows

    rollup_state = _load_preview_gate_rollup(rollup_path=rollup_path, history_path=history_path)
    if rollup_state:
        last_fingerprint_by_icao = dict(rollup_state.get("last_fingerprint_by_icao") or {})
        segments_by_icao = dict(rollup_state.get("segments_by_icao") or {})
        history_rows_total = int(rollup_state.get("history_rows_total") or 0)
    else:
        try:
            history_too_large = history_path.exists() and history_path.stat().st_size > MAX_HISTORY_CSV_HOT_PATH_BYTES
        except Exception:
            history_too_large = False
        existing_rows = [] if history_too_large else load_csv_rows(history_path)
        last_fingerprint_by_icao = {
            str(row.get("icao") or ""): str(row.get("state_fingerprint") or "")
            for row in existing_rows
            if row.get("icao")
        }
        timeline_rows, _current_streaks = _build_preview_decision_timeline(existing_rows)
        segments_by_icao = {}
        for segment in timeline_rows:
            icao = str(segment.get("icao") or "")
            if not icao:
                continue
            segment_copy = dict(segment)
            segment_copy.pop("segment_index", None)
            segments_by_icao.setdefault(icao, []).append(segment_copy)
        history_rows_total = len(existing_rows)

    mode = "a"
    with history_path.open(mode, encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HISTORY_FIELDNAMES)
        if not file_exists:
            writer.writeheader()
        for row in rows:
            icao = str(row.get("icao") or "")
            state_fingerprint = str(row.get("state_fingerprint") or _state_fingerprint(row))
            changed = state_fingerprint != str(last_fingerprint_by_icao.get(icao, "") or "")
            history_row = {
                "cycle_at_utc": cycle_at_utc,
                **{field: row.get(field, "") for field in HISTORY_FIELDNAMES if field not in {"cycle_at_utc", "changed_since_previous"}},
                "state_fingerprint": state_fingerprint,
                "changed_since_previous": "true" if changed else "false",
            }
            writer.writerow(history_row)
            history_rows_total += 1
            last_fingerprint_by_icao[icao] = state_fingerprint
            _update_preview_gate_segments(
                segments_by_icao=segments_by_icao,
                history_row=history_row,
            )

    _write_preview_gate_rollup(
        rollup_path=rollup_path,
        history_path=history_path,
        last_fingerprint_by_icao=last_fingerprint_by_icao,
        segments_by_icao=segments_by_icao,
        history_rows_total=history_rows_total,
    )
    return []


def _load_preview_gate_rollup(*, rollup_path: Path, history_path: Path) -> Optional[Dict[str, Any]]:
    if not rollup_path.exists() or not history_path.exists():
        return None
    try:
        data = json.loads(rollup_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if int(data.get("schema_version") or 0) != ROLLUP_SCHEMA_VERSION:
        return None
    try:
        stat = history_path.stat()
    except Exception:
        return None
    if int(data.get("history_mtime_ns") or 0) != int(getattr(stat, "st_mtime_ns", 0) or 0):
        return None
    if int(data.get("history_size_bytes") or -1) != int(stat.st_size):
        return None
    if not isinstance(data.get("last_fingerprint_by_icao"), dict):
        return None
    if not isinstance(data.get("segments_by_icao"), dict):
        return None
    return data


def _write_preview_gate_rollup(
    *,
    rollup_path: Path,
    history_path: Path,
    last_fingerprint_by_icao: Dict[str, object],
    segments_by_icao: Dict[str, object],
    history_rows_total: int,
) -> None:
    try:
        stat = history_path.stat()
        payload = {
            "schema_version": ROLLUP_SCHEMA_VERSION,
            "generated_at_utc": _iso_now_utc(),
            "history_path": str(history_path),
            "history_rows_total": int(history_rows_total),
            "history_size_bytes": int(stat.st_size),
            "history_mtime_ns": int(getattr(stat, "st_mtime_ns", 0) or 0),
            "last_fingerprint_by_icao": last_fingerprint_by_icao,
            "segments_by_icao": segments_by_icao,
        }
        rollup_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except Exception:
        return


def _update_preview_gate_segments(*, segments_by_icao: Dict[str, object], history_row: Dict[str, object]) -> None:
    icao = str(history_row.get("icao") or "")
    if not icao:
        return
    state_fingerprint = str(history_row.get("state_fingerprint") or "")
    cycle_at_utc = str(history_row.get("cycle_at_utc") or history_row.get("updated_at_utc") or "")
    if not cycle_at_utc:
        return

    segments_raw = segments_by_icao.get(icao)
    if not isinstance(segments_raw, list):
        segments: List[Dict[str, object]] = []
    else:
        segments = list(segments_raw)

    last_segment = segments[-1] if segments else None
    if not last_segment or str(last_segment.get("state_fingerprint") or "") != state_fingerprint:
        segment: Dict[str, object] = {
            "icao": icao,
            "city": history_row.get("city") or "",
            "segment_started_at_utc": cycle_at_utc,
            "segment_last_seen_at_utc": cycle_at_utc,
            "cycles_in_state": 1,
            "preview_verdict": history_row.get("preview_verdict") or "",
            "preview_status": history_row.get("preview_status") or "",
            "requested_mode": history_row.get("requested_mode") or "",
            "allowed_mode": history_row.get("allowed_mode") or "",
            "decision": history_row.get("decision") or "",
            "decision_reason": history_row.get("decision_reason") or "",
            "contract_label": history_row.get("contract_label") or "",
            "edge_pct": history_row.get("edge_pct"),
            "confidence": history_row.get("confidence"),
            "signal_confidence": history_row.get("signal_confidence"),
            "gate_confidence": history_row.get("gate_confidence"),
            "confidence_threshold": history_row.get("confidence_threshold"),
            "confidence_margin": history_row.get("confidence_margin"),
            "nightly_zone": history_row.get("nightly_zone") or "",
            "freshness_band": history_row.get("freshness_band") or "",
            "market_window_band": history_row.get("market_window_band") or "",
            "timing_status": history_row.get("timing_status") or "",
            "preview_pressure_class": history_row.get("preview_pressure_class") or "",
            "blocking_gates": history_row.get("blocking_gates") or "",
            "blocking_reason": history_row.get("blocking_reason") or "",
            "signal_time_utc": history_row.get("signal_time_utc") or "",
            "state_fingerprint": state_fingerprint,
        }
        segments.append(segment)
    else:
        last_segment["segment_last_seen_at_utc"] = cycle_at_utc
        last_segment["cycles_in_state"] = int(last_segment.get("cycles_in_state") or 0) + 1
        for key in (
            "city",
            "preview_verdict",
            "preview_status",
            "requested_mode",
            "allowed_mode",
            "decision",
            "decision_reason",
            "contract_label",
            "edge_pct",
            "confidence",
            "signal_confidence",
            "gate_confidence",
            "confidence_threshold",
            "confidence_margin",
            "nightly_zone",
            "freshness_band",
            "market_window_band",
            "timing_status",
            "preview_pressure_class",
            "blocking_gates",
            "blocking_reason",
            "signal_time_utc",
        ):
            value = history_row.get(key)
            if value not in (None, ""):
                last_segment[key] = value

    segments_by_icao[icao] = segments


def _timeline_from_segments(*, segments_by_icao: Dict[str, object]) -> Tuple[List[Dict[str, object]], Dict[str, Dict[str, object]]]:
    timeline_rows: List[Dict[str, object]] = []
    current_streaks: Dict[str, Dict[str, object]] = {}

    for icao, segments_raw in segments_by_icao.items():
        if not isinstance(segments_raw, list):
            continue
        segments: List[Dict[str, object]] = [dict(item) for item in segments_raw if isinstance(item, dict)]
        if not segments:
            continue
        for idx, seg in enumerate(segments, start=1):
            seg_row = dict(seg)
            seg_row["icao"] = icao or seg_row.get("icao") or ""
            seg_row["segment_index"] = idx
            timeline_rows.append(seg_row)
        streak = dict(segments[-1])
        streak["preview_transition_count"] = len(segments)
        current_streaks[str(icao)] = streak

    timeline_rows.sort(
        key=lambda row: (
            str(row.get("icao") or ""),
            str(row.get("segment_started_at_utc") or ""),
            int(row.get("segment_index") or 0),
        )
    )
    return timeline_rows, current_streaks


def _build_preview_decision_timeline(
    history_rows: Sequence[Dict[str, object]],
) -> Tuple[List[Dict[str, object]], Dict[str, Dict[str, object]]]:
    grouped: Dict[str, List[Dict[str, object]]] = defaultdict(list)
    for row in history_rows:
        icao = str(row.get("icao") or "")
        if not icao:
            continue
        grouped[icao].append(row)

    timeline_rows: List[Dict[str, object]] = []
    current_streaks: Dict[str, Dict[str, object]] = {}

    for icao, rows in grouped.items():
        rows = sorted(rows, key=_history_sort_key)
        city_segments: List[Dict[str, object]] = []
        current_segment: Optional[Dict[str, object]] = None

        for row in rows:
            state_fingerprint = str(row.get("state_fingerprint") or "")
            cycle_at_utc = str(row.get("cycle_at_utc") or row.get("updated_at_utc") or "")
            if current_segment is None or current_segment["state_fingerprint"] != state_fingerprint:
                if current_segment is not None:
                    city_segments.append(current_segment)
                current_segment = {
                    "icao": icao,
                    "city": row.get("city") or "",
                    "segment_started_at_utc": cycle_at_utc,
                    "segment_last_seen_at_utc": cycle_at_utc,
                    "cycles_in_state": 1,
                    "preview_verdict": row.get("preview_verdict") or "",
                    "preview_status": row.get("preview_status") or "",
                    "requested_mode": row.get("requested_mode") or "",
                    "allowed_mode": row.get("allowed_mode") or "",
                    "decision": row.get("decision") or "",
                    "decision_reason": row.get("decision_reason") or "",
                    "contract_label": row.get("contract_label") or "",
                    "edge_pct": row.get("edge_pct"),
                    "confidence": row.get("confidence"),
                    "signal_confidence": row.get("signal_confidence"),
                    "gate_confidence": row.get("gate_confidence"),
                    "confidence_threshold": row.get("confidence_threshold"),
                    "confidence_margin": row.get("confidence_margin"),
                    "nightly_zone": row.get("nightly_zone") or "",
                    "freshness_band": row.get("freshness_band") or "",
                    "market_window_band": row.get("market_window_band") or "",
                    "timing_status": row.get("timing_status") or "",
                    "preview_pressure_class": row.get("preview_pressure_class") or "",
                    "blocking_gates": row.get("blocking_gates") or "",
                    "blocking_reason": row.get("blocking_reason") or "",
                    "signal_time_utc": row.get("signal_time_utc") or "",
                    "state_fingerprint": state_fingerprint,
                }
            else:
                current_segment["segment_last_seen_at_utc"] = cycle_at_utc
                current_segment["cycles_in_state"] = int(current_segment["cycles_in_state"]) + 1
                for key in (
                    "city",
                    "preview_verdict",
                    "preview_status",
                    "requested_mode",
                    "allowed_mode",
                    "decision",
                    "decision_reason",
                    "contract_label",
                    "edge_pct",
                    "confidence",
                    "signal_confidence",
                    "gate_confidence",
                    "confidence_threshold",
                    "confidence_margin",
                    "nightly_zone",
                    "freshness_band",
                    "market_window_band",
                    "timing_status",
                    "preview_pressure_class",
                    "blocking_gates",
                    "blocking_reason",
                    "signal_time_utc",
                ):
                    current_segment[key] = row.get(key) or current_segment.get(key) or ""

        if current_segment is not None:
            city_segments.append(current_segment)

        for index, segment in enumerate(city_segments, start=1):
            segment["segment_index"] = index
            timeline_rows.append(segment)

        if city_segments:
            current_streak = dict(city_segments[-1])
            current_streak["preview_transition_count"] = len(city_segments)
            current_streaks[icao] = current_streak

    timeline_rows.sort(
        key=lambda row: (
            str(row.get("icao") or ""),
            str(row.get("segment_started_at_utc") or ""),
            int(row.get("segment_index") or 0),
        )
    )
    return timeline_rows, current_streaks


def render_policy_gate_report(
    rows: Sequence[Dict[str, object]],
    current_streaks: Optional[Dict[str, Dict[str, object]]] = None,
) -> str:
    current_streaks = current_streaks or {}
    verdict_counts = Counter(str(row.get("preview_verdict") or "") for row in rows)
    blocked = [row for row in rows if str(row.get("preview_verdict") or "") == "block_preview"]
    review = [row for row in rows if str(row.get("preview_verdict") or "") == "needs_review"]
    allowed = [row for row in rows if str(row.get("preview_verdict") or "") == "allow_preview"]

    streak_rows = []
    for row in blocked[:10]:
        streak = current_streaks.get(str(row.get("icao") or ""), {})
        streak_rows.append(
            [
                row.get("icao") or "",
                streak.get("cycles_in_state") or 1,
                streak.get("segment_started_at_utc") or row.get("updated_at_utc") or "",
                row.get("blocking_gates") or "",
                row.get("blocking_reason") or "",
            ]
        )

    lines = [
        "# Policy Gate Report",
        "",
        "## Executive summary",
        f"- Preview candidates allowed: **{verdict_counts.get('allow_preview', 0)}**.",
        f"- Preview candidates needing review: **{verdict_counts.get('needs_review', 0)}**.",
        f"- Preview candidates blocked: **{verdict_counts.get('block_preview', 0)}**.",
        "- This gate is runtime-only and never sends live orders. It only tags and logs signals.",
        "",
        "## Allowed preview candidates",
        _render_table(
            ["ICAO", "Decision", "Zone", "Allowed", "Signal conf", "Gate conf", "Conf thr", "Edge", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("nightly_zone") or "",
                    row.get("allowed_mode") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    "" if row.get("edge_pct") in (None, "") else f"{float(row['edge_pct']):+.3f}",
                    row.get("decision_reason") or row.get("blocking_reason") or "",
                ]
                for row in allowed[:8]
            ],
        ),
        "",
        "## Needs review",
        _render_table(
            ["ICAO", "Decision", "Requested", "Allowed", "Signal conf", "Gate conf", "Conf thr", "Blocking gates", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("requested_mode") or "",
                    row.get("allowed_mode") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                    row.get("blocking_reason") or "",
                ]
                for row in review[:8]
            ],
        ),
        "",
        "## Blocked preview candidates",
        _render_table(
            ["ICAO", "Decision", "Signal conf", "Gate conf", "Conf thr", "Blocking gates", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                    row.get("blocking_reason") or "",
                ]
                for row in blocked[:10]
            ],
        ),
        "",
        "## Current blocked streaks",
        _render_table(
            ["ICAO", "Cycles", "Blocked since", "Gates", "Reason"],
            streak_rows,
        ),
    ]
    return "\n".join(lines) + "\n"


def render_preview_decision_timeline_report(
    timeline_rows: Sequence[Dict[str, object]],
    current_streaks: Dict[str, Dict[str, object]],
) -> str:
    recent_rows = sorted(
        timeline_rows,
        key=lambda row: str(row.get("segment_last_seen_at_utc") or ""),
        reverse=True,
    )[:15]
    current_rows = sorted(
        current_streaks.values(),
        key=lambda row: (
            {"allow_preview": 0, "needs_review": 1, "block_preview": 2}.get(str(row.get("preview_verdict") or ""), 9),
            -int(row.get("cycles_in_state") or 0),
            str(row.get("icao") or ""),
        ),
    )

    lines = [
        "# Preview Decision Timeline",
        "",
        "## What this shows",
        "- `preview_gate_history.csv` records every runtime evaluation cycle.",
        "- `preview_decision_timeline.csv` compresses that history into state segments per city.",
        "- This is still preview-only enforcement: no live action is triggered here.",
        "",
        "## Current streaks",
        _render_table(
            ["ICAO", "Verdict", "Cycles", "Since", "Decision", "Signal conf", "Gate conf", "Conf thr", "Gates"],
            [
                [
                    row.get("icao") or "",
                    row.get("preview_verdict") or "",
                    row.get("cycles_in_state") or 0,
                    row.get("segment_started_at_utc") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                ]
                for row in current_rows[:12]
            ],
        ),
        "",
        "## Recent transitions",
        _render_table(
            ["ICAO", "Started", "Last seen", "Cycles", "Verdict", "Decision", "Signal conf", "Gate conf", "Conf thr", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("segment_started_at_utc") or "",
                    row.get("segment_last_seen_at_utc") or "",
                    row.get("cycles_in_state") or 0,
                    row.get("preview_verdict") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_reason") or row.get("decision_reason") or "",
                ]
                for row in recent_rows
            ],
        ),
    ]
    return "\n".join(lines) + "\n"


def render_preview_gate_stats(
    rows: Sequence[Dict[str, object]],
    history_rows: Sequence[Dict[str, object]],
    current_streaks: Optional[Dict[str, Dict[str, object]]] = None,
) -> str:
    current_streaks = current_streaks or {}
    verdict_counts = Counter(str(row.get("preview_verdict") or "") for row in rows)
    blocking_gate_counts = Counter()
    pressure_class_counts = Counter(str(row.get("preview_pressure_class") or "") for row in rows)
    threshold_miss_count = 0
    startup_pressure_count = 0
    late_day_pressure_count = 0
    structural_market_count = 0
    candidate_rows = [row for row in rows if _boolish(row.get("preview_subset_candidate"))]
    for row in rows:
        for gate in [item.strip() for item in str(row.get("blocking_gates") or "").split(",") if item.strip()]:
            blocking_gate_counts[gate] += 1
        pressure_class = str(row.get("preview_pressure_class") or "")
        if pressure_class == "startup_transitional":
            startup_pressure_count += 1
        if pressure_class == "late_day_regime_lock":
            late_day_pressure_count += 1
        if pressure_class in {"market_structural", "promotion_or_evidence", "shadow_only_policy"}:
            structural_market_count += 1
        confidence = _safe_float(row.get("gate_confidence"))
        if confidence is None:
            confidence = _safe_float(row.get("confidence"))
        threshold = _safe_float(row.get("confidence_threshold"))
        if confidence is not None and threshold is not None and confidence < threshold:
            threshold_miss_count += 1

    total = len(rows)
    blocked = verdict_counts.get("block_preview", 0)
    blocked_ratio = (blocked / total) if total else 0.0
    persistent_blocked = sorted(
        [
            streak
            for streak in current_streaks.values()
            if str(streak.get("preview_verdict") or "") == "block_preview"
            and int(streak.get("cycles_in_state") or 0) >= 5
        ],
        key=lambda row: (-int(row.get("cycles_in_state") or 0), str(row.get("icao") or "")),
    )
    structural_gates = {"lead_lag_gate", "market_sanity_gate", "regime_gate", "shadow_only_policy", "promotion_ceiling"}
    persistent_structural_blocks = sum(
        1
        for streak in persistent_blocked
        if structural_gates.intersection(
            {item.strip() for item in str(streak.get("blocking_gates") or "").split(",") if item.strip()}
        )
    )

    policy_read = "balanced"
    if blocked and startup_pressure_count / max(blocked, 1) >= 0.6:
        policy_read = "startup_hold"
    elif total and blocked_ratio >= 0.8:
        if persistent_blocked and persistent_structural_blocks / max(len(persistent_blocked), 1) >= 0.6:
            policy_read = "structural_pressure"
        else:
            policy_read = "too_strict"
    elif total and verdict_counts.get("allow_preview", 0) >= max(4, total // 2) and threshold_miss_count == 0:
        policy_read = "possibly_too_soft"

    lines = [
        "# Preview Gate Stats",
        "",
        "## Snapshot",
        f"- Total gated signals: **{total}**.",
        f"- Allowed: **{verdict_counts.get('allow_preview', 0)}**.",
        f"- Needs review: **{verdict_counts.get('needs_review', 0)}**.",
        f"- Blocked: **{blocked}**.",
        f"- History rows accumulated: **{len(history_rows)}**.",
        f"- Confidence/threshold misses this cycle: **{threshold_miss_count}**.",
        f"- Startup-pressure blocks this cycle: **{startup_pressure_count}**.",
        f"- Late-day / regime locks this cycle: **{late_day_pressure_count}**.",
        f"- Structural market / policy blocks this cycle: **{structural_market_count}**.",
        f"- Persistent blocked cities (>=5 cycles): **{len(persistent_blocked)}**.",
        f"- Preview-ready subset candidates this cycle: **{len(candidate_rows)}**.",
        "",
        "## Pressure classes",
        _render_table(
            ["Class", "Hits"],
            [[label, hits] for label, hits in pressure_class_counts.most_common() if label],
        ),
        "",
        "## Most common blocking rules",
        _render_table(
            ["Gate", "Hits"],
            [[gate, hits] for gate, hits in blocking_gate_counts.most_common(8)],
        ),
        "",
        "## Persistent blocked cities",
        _render_table(
            ["ICAO", "Cycles", "Gates", "Reason"],
            [
                [
                    streak.get("icao") or "",
                    streak.get("cycles_in_state") or 0,
                    streak.get("blocking_gates") or "",
                    streak.get("blocking_reason") or "",
                ]
                for streak in persistent_blocked[:8]
            ],
        ),
        "",
        "## Preview-ready subset candidates",
        _render_table(
            ["ICAO", "Zone", "Decision", "Window", "Timing", "Conf margin", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("nightly_zone") or "",
                    row.get("decision") or "",
                    row.get("market_window_band") or "",
                    row.get("timing_status") or "",
                    row.get("confidence_margin") or "",
                    row.get("preview_subset_reason") or "",
                ]
                for row in candidate_rows[:8]
            ],
        ),
        "",
        "## Policy read",
        f"- Current read: **{policy_read}**.",
        "- `startup_hold` means the gate is mostly reacting to startup or recovery conditions, not to steady-state policy pressure.",
        "- `structural_pressure` means most long blocked streaks come from lead-lag / market / regime limits, not from warmup noise.",
        "- `too_strict` means almost every candidate dies at the first preview gate.",
        "- `possibly_too_soft` means many candidates survive without threshold pressure.",
        "",
    ]
    return "\n".join(lines) + "\n"


def render_preview_subset_candidates_report(rows: Sequence[Dict[str, object]]) -> str:
    candidates = [row for row in rows if _boolish(row.get("preview_subset_candidate"))]
    lines = [
        "# Preview Subset Candidates",
        "",
        "## What this means",
        "- These are not live-action approvals.",
        "- This shortlist only marks cities that look operationally closest to preview usability in the current cycle.",
        "- Typical pattern: fresh data, usable confidence, no hard shadow-only policy, but blocked by lead-lag or late-day regime timing.",
        "",
        "## Current candidates",
        _render_table(
            ["ICAO", "City", "Zone", "Decision", "Window", "Timing", "Conf margin", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("city") or "",
                    row.get("nightly_zone") or "",
                    row.get("decision") or "",
                    row.get("market_window_band") or "",
                    row.get("timing_status") or "",
                    row.get("confidence_margin") or "",
                    row.get("preview_subset_reason") or "",
                ]
                for row in candidates
            ],
        ),
    ]
    return "\n".join(lines) + "\n"


def write_runtime_preview_gate_outputs(
    *,
    stations: Dict,
    state: Dict,
    repo_root: Optional[Path] = None,
) -> Dict[str, object]:
    repo_root = repo_root or Path(__file__).resolve().parent
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    cycle_at_utc = _iso_now_utc()
    rows = evaluate_runtime_preview_rows(
        stations=stations,
        state=state,
        repo_root=repo_root,
        evaluated_at_utc=cycle_at_utc,
    )

    history_path = report_dir / "preview_gate_history.csv"
    if not rows:
        log_path = report_dir / "preview_gate_log.csv"
        rows = load_csv_rows(log_path) or _latest_non_empty_history_rows(history_path)
        if rows:
            with log_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=CURRENT_FIELDNAMES, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            return {
                "log_path": log_path,
                "history_path": history_path,
                "timeline_path": report_dir / "preview_decision_timeline.csv",
                "timeline_report_path": report_dir / "preview_decision_timeline.md",
                "stats_path": report_dir / "preview_gate_stats.md",
                "subset_csv_path": report_dir / "preview_subset_candidates.csv",
                "subset_report_path": report_dir / "preview_subset_candidates.md",
                "report_path": report_dir / "policy_gate_report.md",
                "rows": rows,
                "rows_by_icao": {str(row.get("icao") or ""): row for row in rows},
                "recovered_from_previous_non_empty_rows": True,
            }

    history_rows = _append_preview_gate_history(
        history_path=history_path,
        rows=rows,
        cycle_at_utc=cycle_at_utc,
    )

    rollup_path = history_path.with_name(ROLLUP_FILENAME)
    rollup_state = _load_preview_gate_rollup(rollup_path=rollup_path, history_path=history_path)
    if rollup_state:
        segments_by_icao = dict(rollup_state.get("segments_by_icao") or {})
        timeline_rows, current_streaks = _timeline_from_segments(segments_by_icao=segments_by_icao)
        history_rows_total = int(rollup_state.get("history_rows_total") or 0)
    else:
        if not history_rows:
            history_rows = load_csv_rows(history_path)
        timeline_rows, current_streaks = _build_preview_decision_timeline(history_rows)
        history_rows_total = len(history_rows)

    class _HistoryLen:
        def __init__(self, n: int) -> None:
            self._n = int(n)

        def __len__(self) -> int:
            return self._n

    history_len = _HistoryLen(history_rows_total)
    timeline_path = report_dir / "preview_decision_timeline.csv"
    with timeline_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TIMELINE_FIELDNAMES)
        writer.writeheader()
        writer.writerows(timeline_rows)

    for row in rows:
        streak = current_streaks.get(str(row.get("icao") or ""), {})
        row["preview_last_changed_at_utc"] = streak.get("segment_started_at_utc") or cycle_at_utc
        row["preview_last_seen_at_utc"] = streak.get("segment_last_seen_at_utc") or cycle_at_utc
        row["preview_cycles_in_state"] = streak.get("cycles_in_state") or 1
        row["preview_transition_count"] = streak.get("preview_transition_count") or 1

    log_path = report_dir / "preview_gate_log.csv"
    with log_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CURRENT_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)

    report_path = report_dir / "policy_gate_report.md"
    report_path.write_text(
        render_policy_gate_report(rows, current_streaks),
        encoding="utf-8",
    )

    timeline_report_path = report_dir / "preview_decision_timeline.md"
    timeline_report_path.write_text(
        render_preview_decision_timeline_report(timeline_rows, current_streaks),
        encoding="utf-8",
    )
    stats_path = report_dir / "preview_gate_stats.md"
    stats_path.write_text(
        render_preview_gate_stats(rows, history_len, current_streaks),
        encoding="utf-8",
    )
    subset_candidates = [row for row in rows if _boolish(row.get("preview_subset_candidate"))]
    subset_csv_path = report_dir / "preview_subset_candidates.csv"
    with subset_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CURRENT_FIELDNAMES)
        writer.writeheader()
        writer.writerows(subset_candidates)
    subset_report_path = report_dir / "preview_subset_candidates.md"
    subset_report_path.write_text(
        render_preview_subset_candidates_report(rows),
        encoding="utf-8",
    )

    return {
        "log_path": log_path,
        "history_path": history_path,
        "timeline_path": timeline_path,
        "timeline_report_path": timeline_report_path,
        "stats_path": stats_path,
        "subset_csv_path": subset_csv_path,
        "subset_report_path": subset_report_path,
        "report_path": report_path,
        "rows": rows,
        "rows_by_icao": {str(row.get("icao") or ""): row for row in rows},
    }
