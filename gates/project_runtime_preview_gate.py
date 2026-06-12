from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: runtime preview-only policy gate for the canonical live contour.

import csv
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from gates.runtime_preview_gate_history import (
    _build_preview_decision_timeline,
    _latest_non_empty_history_rows,
    _load_preview_gate_rollup,
    _timeline_from_segments,
    _update_preview_gate_segments,
    _write_preview_gate_rollup,
)
from gates.runtime_preview_gate_policy import (
    confidence_threshold_for_mode,
    map_preview_verdict,
    maturity_fallback_row,
    missing_policy_row,
    preview_pressure_class,
    preview_subset_candidate_reason,
    signal_signature,
    state_fingerprint,
)
from gates.runtime_preview_gate_reports import (
    _boolish,
    _render_table,
    _safe_float,
    render_policy_gate_report,
    render_preview_decision_timeline_report,
    render_preview_gate_stats,
    render_preview_subset_candidates_report,
)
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
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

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
                    maturity_fallback_row(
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
                missing_policy_row(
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
        preview_verdict, preview_status = map_preview_verdict(evaluation)
        blocking_gates = evaluation.get("blocking_gates")
        blocking_reason = evaluation.get("blocking_reason")
        requested_mode = str(evaluation.get("requested_mode") or "shadow")
        gate_confidence = _safe_float(evaluation.get("confidence"))
        confidence_threshold = confidence_threshold_for_mode(requested_mode)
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
        "signal_signature": signal_signature(decision, contract_label),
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
        row["preview_pressure_class"] = preview_pressure_class(row)
        subset_reason = preview_subset_candidate_reason(row)
        row["preview_subset_candidate"] = "true" if subset_reason else "false"
        row["preview_subset_reason"] = subset_reason
        row["state_fingerprint"] = state_fingerprint(row)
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
                fingerprint = str(row.get("state_fingerprint") or state_fingerprint(row))
                changed = fingerprint != last_fingerprint_by_icao.get(icao, "")
                history_row = {
                    "cycle_at_utc": cycle_at_utc,
                    **{
                        field: row.get(field, "")
                        for field in HISTORY_FIELDNAMES
                        if field not in {"cycle_at_utc", "changed_since_previous"}
                    },
                    "state_fingerprint": fingerprint,
                    "changed_since_previous": "true" if changed else "false",
                }
                writer.writerow(history_row)
                existing_rows.append(history_row)
                last_fingerprint_by_icao[icao] = fingerprint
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
            rollup_schema_version=ROLLUP_SCHEMA_VERSION,
        )
        return existing_rows

    rollup_state = _load_preview_gate_rollup(
        rollup_path=rollup_path,
        history_path=history_path,
        rollup_schema_version=ROLLUP_SCHEMA_VERSION,
    )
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
            fingerprint = str(row.get("state_fingerprint") or state_fingerprint(row))
            changed = fingerprint != str(last_fingerprint_by_icao.get(icao, "") or "")
            history_row = {
                "cycle_at_utc": cycle_at_utc,
                **{field: row.get(field, "") for field in HISTORY_FIELDNAMES if field not in {"cycle_at_utc", "changed_since_previous"}},
                "state_fingerprint": fingerprint,
                "changed_since_previous": "true" if changed else "false",
            }
            writer.writerow(history_row)
            history_rows_total += 1
            last_fingerprint_by_icao[icao] = fingerprint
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
        rollup_schema_version=ROLLUP_SCHEMA_VERSION,
    )
    return []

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
        rows = load_csv_rows(log_path) or _latest_non_empty_history_rows(
            history_path,
            load_csv_rows_fn=load_csv_rows,
        )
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
    rollup_state = _load_preview_gate_rollup(
        rollup_path=rollup_path,
        history_path=history_path,
        rollup_schema_version=ROLLUP_SCHEMA_VERSION,
    )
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
