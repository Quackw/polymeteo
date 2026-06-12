from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def _iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _history_sort_key(row: Dict[str, object]) -> str:
    return str(row.get("cycle_at_utc") or row.get("updated_at_utc") or "")


def _latest_non_empty_history_rows(
    history_path: Path,
    *,
    load_csv_rows_fn,
) -> List[Dict[str, object]]:
    rows = load_csv_rows_fn(history_path)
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


def _load_preview_gate_rollup(
    *,
    rollup_path: Path,
    history_path: Path,
    rollup_schema_version: int,
) -> Optional[Dict[str, Any]]:
    if not rollup_path.exists() or not history_path.exists():
        return None
    try:
        data = json.loads(rollup_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if int(data.get("schema_version") or 0) != rollup_schema_version:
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
    rollup_schema_version: int,
) -> None:
    try:
        stat = history_path.stat()
        payload = {
            "schema_version": rollup_schema_version,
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
    grouped: Dict[str, List[Dict[str, object]]] = {}
    for row in history_rows:
        icao = str(row.get("icao") or "")
        if not icao:
            continue
        grouped.setdefault(icao, []).append(row)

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
