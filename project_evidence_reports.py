from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from project_paths import data_file


CLOSEOUT_AUDIT_FILE = data_file("source_closeout_audit.jsonl")
NOWCAST_FOCUS_CITIES = ("ZSPD", "UUWW", "LTFM", "LTAC")
LOCAL_SOURCE_FOCUS_CITIES = ("LLBG", "EGLC")
CLOSEOUT_FOCUS_CITIES = ("RJTT", "ZSPD")


def _pct(value) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def _metric(value, digits: int = 2) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value):.{digits}f}"


def _safe_float(value):
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rate(num: int, den: int):
    if den <= 0:
        return None
    return round(num / den, 3)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def append_closeout_audit_row(row: Dict, path: Optional[Path] = None) -> str:
    target = Path(path or CLOSEOUT_AUDIT_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    row_id = (
        row.get("audit_row_id")
        or f"{row.get('date_local') or 'unknown'}:{row.get('icao') or 'unknown'}:{row.get('audit_status') or 'status'}:{row.get('timestamp_utc') or 'na'}"
    )
    payload = dict(row)
    payload["audit_row_id"] = row_id
    with open(target, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return row_id


def load_closeout_audit_rows(path: Optional[Path] = None) -> List[Dict]:
    target = Path(path or CLOSEOUT_AUDIT_FILE)
    if not target.exists():
        return []
    rows: List[Dict] = []
    with open(target, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    rows.sort(
        key=lambda row: (
            str(row.get("date_local") or ""),
            str(row.get("icao") or ""),
            str(row.get("timestamp_utc") or ""),
        )
    )
    return rows


def build_closeout_audit_summary_rows(
    rows: Iterable[Dict],
    *,
    focus_cities: Sequence[str] = CLOSEOUT_FOCUS_CITIES,
) -> List[Dict]:
    rows = [dict(row) for row in rows]
    latest_by_city: Dict[str, Dict] = {}
    counts_by_city: Dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        icao = str(row.get("icao") or "")
        if not icao:
            continue
        latest_by_city[icao] = row
        counts_by_city[icao][str(row.get("audit_status") or "unknown")] += 1

    result = []
    for icao in focus_cities:
        latest = latest_by_city.get(icao, {})
        counts = counts_by_city.get(icao, Counter())
        result.append(
            {
                "icao": icao,
                "latest_status": latest.get("audit_status"),
                "latest_reason": latest.get("reason"),
                "latest_skip_reason": latest.get("skip_reason"),
                "latest_date_local": latest.get("date_local"),
                "latest_row_id": latest.get("verification_row_id"),
                "latest_grade": latest.get("verification_quality_grade"),
                "taf_state": latest.get("taf_state"),
                "nowcast_state": latest.get("nowcast_state"),
                "temperature_phase": latest.get("temperature_phase"),
                "closeout_mode": latest.get("closeout_mode"),
                "has_day_max": latest.get("has_day_max"),
                "has_predicted": latest.get("has_predicted"),
                "finalized_count": counts.get("finalized", 0),
                "skip_missing_payload_count": counts.get("skip_missing_payload", 0),
                "skip_already_finalized_count": counts.get("skip_already_finalized", 0),
            }
        )
    return result


def render_closeout_audit_report(
    rows: Iterable[Dict],
    *,
    focus_cities: Sequence[str] = CLOSEOUT_FOCUS_CITIES,
) -> str:
    rows = [dict(row) for row in rows]
    summary_rows = build_closeout_audit_summary_rows(rows, focus_cities=focus_cities)
    status_counts = Counter(str(row.get("audit_status") or "unknown") for row in rows)
    latest_rows = rows[-12:]
    return "\n".join(
        [
            "# Source closeout audit report",
            "",
            "## Executive summary",
            f"- Closeout audit rows captured: **{len(rows)}**.",
            f"- Finalized rows: **{status_counts.get('finalized', 0)}**.",
            f"- Missing-payload skips: **{status_counts.get('skip_missing_payload', 0)}**.",
            f"- Already-finalized skips: **{status_counts.get('skip_already_finalized', 0)}**.",
            "",
            "## Focus cities",
            render_table(
                [
                    "ICAO",
                    "Latest status",
                    "Date",
                    "Reason",
                    "Skip reason",
                    "TAF state",
                    "Nowcast",
                    "Phase",
                    "Grade",
                    "Finalized",
                ],
                [
                    [
                        row["icao"],
                        row.get("latest_status") or "-",
                        row.get("latest_date_local") or "-",
                        row.get("latest_reason") or "-",
                        row.get("latest_skip_reason") or "-",
                        row.get("taf_state") or "-",
                        row.get("nowcast_state") or "-",
                        row.get("temperature_phase") or "-",
                        row.get("latest_grade") or "-",
                        row.get("finalized_count"),
                    ]
                    for row in summary_rows
                ],
            ),
            "",
            "## Latest audit trail",
            render_table(
                ["UTC", "ICAO", "Date", "Status", "Reason", "Skip reason", "Row id"],
                [
                    [
                        row.get("timestamp_utc"),
                        row.get("icao"),
                        row.get("date_local"),
                        row.get("audit_status"),
                        row.get("reason"),
                        row.get("skip_reason") or "-",
                        row.get("verification_row_id") or "-",
                    ]
                    for row in latest_rows
                ],
            ),
        ]
    ) + "\n"


def build_p0_nowcast_focus_rows(
    verification_rows: Iterable[Dict],
    *,
    focus_cities: Sequence[str] = NOWCAST_FOCUS_CITIES,
) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in verification_rows:
        icao = str((row or {}).get("icao") or "")
        if icao in focus_cities:
            grouped[icao].append(dict(row))

    result = []
    for icao in focus_cities:
        city_rows = grouped.get(icao, [])
        live_rows = [row for row in city_rows if not str(row.get("row_id") or "").startswith("backfill:")]
        usable_rows = [
            row for row in city_rows if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
        ]
        hits = [row for row in usable_rows if row.get("nowcast_hit_flag") is True]
        false_alarms = [row for row in usable_rows if row.get("nowcast_false_alarm_flag") is True]
        misses = [
            row
            for row in usable_rows
            if row.get("nowcast_support_state") == "miss"
        ]
        latest = city_rows[-1] if city_rows else {}
        dominant_states = Counter(
            str(row.get("nowcast_support_state") or "unknown")
            for row in usable_rows
            if row.get("nowcast_support_state")
        )
        dominant_state = dominant_states.most_common(1)[0][0] if dominant_states else None
        if false_alarms and len(false_alarms) >= max(1, len(usable_rows) // 2):
            action = "жёстче штрафовать nowcast до нового hit"
        elif misses:
            action = "проверить missed-event path и не доверять quiet nowcast без support"
        elif hits:
            action = "оставить nowcast в watch; ждать повторного подтверждения"
        else:
            action = "копить live hit/miss evidence; не усиливать confidence"
        result.append(
            {
                "icao": icao,
                "row_count": len(city_rows),
                "live_rows": len(live_rows),
                "usable_rows": len(usable_rows),
                "hit_rate": _rate(len(hits), len(usable_rows)),
                "false_alarm_rate": _rate(len(false_alarms), len(usable_rows)),
                "miss_rate": _rate(len(misses), len(usable_rows)),
                "dominant_state": dominant_state,
                "latest_state": latest.get("nowcast_support_state"),
                "latest_reason": latest.get("nowcast_support_reason"),
                "latest_signal": latest.get("nowcast_signal_at_issue"),
                "latest_status": latest.get("nowcast_status_at_issue"),
                "recommended_action": action,
            }
        )
    return result


def render_p0_nowcast_focus_report(rows: Iterable[Dict]) -> str:
    rows = list(rows)
    return "\n".join(
        [
            "# P0 nowcast verification report",
            "",
            "## Executive summary",
            "- Этот отчёт нужен не для tuning nowcast, а чтобы увидеть, где у нас уже есть verified hit/miss evidence, а где пока только шум.",
            "",
            render_table(
                [
                    "ICAO",
                    "Rows",
                    "Live",
                    "Usable",
                    "Hit rate",
                    "False alarm",
                    "Miss rate",
                    "Latest state",
                    "Reason",
                    "Action",
                ],
                [
                    [
                        row["icao"],
                        row["row_count"],
                        row["live_rows"],
                        row["usable_rows"],
                        _pct(row.get("hit_rate")),
                        _pct(row.get("false_alarm_rate")),
                        _pct(row.get("miss_rate")),
                        row.get("latest_state") or "-",
                        row.get("latest_reason") or "-",
                        row.get("recommended_action") or "-",
                    ]
                    for row in rows
                ],
            ),
        ]
    ) + "\n"


def build_local_source_conflict_rows(
    verification_rows: Iterable[Dict],
    *,
    focus_cities: Sequence[str] = LOCAL_SOURCE_FOCUS_CITIES,
) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in verification_rows:
        icao = str((row or {}).get("icao") or "")
        if icao in focus_cities:
            grouped[icao].append(dict(row))

    result = []
    for icao in focus_cities:
        city_rows = grouped.get(icao, [])
        usable_rows = [
            row for row in city_rows if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
        ]
        latest = city_rows[-1] if city_rows else {}
        source_qc = latest.get("source_qc_snapshot") or {}
        pws_false = [row for row in usable_rows if row.get("pws_supported_flag") is False]
        nearby_false = [row for row in usable_rows if row.get("nearby_supported_flag") is False]
        nearby_true = [row for row in usable_rows if row.get("nearby_supported_flag") is True]
        pws_true = [row for row in usable_rows if row.get("pws_supported_flag") is True]
        conflict_flags = Counter()
        for row in usable_rows:
            for flag in (row.get("source_conflict_flags_at_issue") or []):
                if str(flag).startswith(("pws_", "wu_", "consensus_")):
                    conflict_flags[str(flag)] += 1
        dominant_conflict = conflict_flags.most_common(1)[0][0] if conflict_flags else None
        if len(pws_false) >= max(1, len([row for row in usable_rows if row.get("pws_supported_flag") is not None]) // 2):
            verdict = "noise_risk"
            action = "не усиливать local heat story через PWS без airport/nearby support"
        elif len(nearby_false) > len(nearby_true):
            verdict = "mixed_local_stack"
            action = "держать local-source caution до нового confirmed consensus"
        else:
            verdict = "supporting_but_fragile"
            action = "сохранять local stack как secondary support, без агрессивного uplift"
        result.append(
            {
                "icao": icao,
                "row_count": len(city_rows),
                "usable_rows": len(usable_rows),
                "pws_support_rate": _rate(len(pws_true), len([row for row in usable_rows if row.get("pws_supported_flag") is not None])),
                "nearby_support_rate": _rate(len(nearby_true), len([row for row in usable_rows if row.get("nearby_supported_flag") is not None])),
                "dominant_conflict": dominant_conflict,
                "latest_consensus_status": source_qc.get("consensus_status"),
                "latest_pws_delta": source_qc.get("pws_metar_delta"),
                "latest_wu_delta": source_qc.get("wu_metar_delta"),
                "latest_conflict_flags": ", ".join(latest.get("source_conflict_flags_at_issue") or []),
                "verdict": verdict,
                "recommended_action": action,
            }
        )
    return result


def render_local_source_conflict_report(rows: Iterable[Dict]) -> str:
    rows = list(rows)
    return "\n".join(
        [
            "# Local source conflict report",
            "",
            "## Executive summary",
            "- Этот отчёт фиксирует, где `PWS/nearby` реально поддерживают airport truth, а где local stack пока создаёт больше шума, чем пользы.",
            "",
            render_table(
                [
                    "ICAO",
                    "Rows",
                    "Usable",
                    "PWS support",
                    "Nearby support",
                    "Dominant conflict",
                    "Latest consensus",
                    "Verdict",
                    "Action",
                ],
                [
                    [
                        row["icao"],
                        row["row_count"],
                        row["usable_rows"],
                        _pct(row.get("pws_support_rate")),
                        _pct(row.get("nearby_support_rate")),
                        row.get("dominant_conflict") or "-",
                        row.get("latest_consensus_status") or "-",
                        row.get("verdict") or "-",
                        row.get("recommended_action") or "-",
                    ]
                    for row in rows
                ],
            ),
        ]
    ) + "\n"


def build_peak_timing_focus_rows(
    verification_rows: Iterable[Dict],
    *,
    focus_cities: Optional[Sequence[str]] = None,
) -> List[Dict]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    rows = [dict(row) for row in verification_rows]
    available_cities = sorted({str(row.get("icao") or "") for row in rows if row.get("icao")})
    target_cities = list(focus_cities or available_cities)
    for row in rows:
        icao = str((row or {}).get("icao") or "")
        if icao in target_cities:
            grouped[icao].append(dict(row))

    result = []
    for icao in target_cities:
        city_rows = grouped.get(icao, [])
        live_rows = [row for row in city_rows if not str(row.get("row_id") or "").startswith("backfill:")]
        usable_rows = [
            row for row in city_rows if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
        ]
        timing_rows = [row for row in usable_rows if row.get("peak_timing_error") is not None]
        live_timing_rows = [row for row in live_rows if row.get("peak_timing_error") is not None]
        timing_errors = [_safe_float(row.get("peak_timing_error")) for row in timing_rows]
        live_timing_errors = [_safe_float(row.get("peak_timing_error")) for row in live_timing_rows]
        latest = city_rows[-1] if city_rows else {}
        latest_timing_error = _safe_float(latest.get("peak_timing_error"))
        non_null_rate = _rate(len(timing_rows), len(usable_rows))
        live_non_null_rate = _rate(len(live_timing_rows), len(live_rows))
        timing_mae = None
        if timing_errors:
            timing_mae = round(sum(value for value in timing_errors if value is not None) / len(timing_errors), 2)
        live_timing_mae = None
        if live_timing_errors:
            live_timing_mae = round(sum(value for value in live_timing_errors if value is not None) / len(live_timing_errors), 2)

        if len(live_rows) == 0:
            action = "ждать первый live closeout и писать actual peak time"
        elif len(live_timing_rows) == 0:
            action = "дописать actual peak time в live closeout row для этого города"
        elif live_timing_mae is not None and live_timing_mae >= 2.0:
            action = "проверить peak-local estimate и late-day phase logic"
        elif live_timing_mae is not None and live_timing_mae >= 1.0:
            action = "держать peak timing в watch и копить второй цикл live rows"
        else:
            action = "timing выглядит рабочим; ждать больше live sample"

        result.append(
            {
                "icao": icao,
                "row_count": len(city_rows),
                "live_rows": len(live_rows),
                "usable_rows": len(usable_rows),
                "peak_timing_non_null_rate": non_null_rate,
                "live_peak_timing_non_null_rate": live_non_null_rate,
                "peak_timing_mae": timing_mae,
                "live_peak_timing_mae": live_timing_mae,
                "latest_peak_timing_error": latest_timing_error,
                "latest_actual_peak_local": latest.get("actual_peak_local"),
                "latest_issued_peak_local": latest.get("issued_peak_local"),
                "latest_phase": latest.get("issued_phase"),
                "recommended_action": action,
            }
        )
    return result


def render_peak_timing_focus_report(rows: Iterable[Dict]) -> str:
    rows = list(rows)
    return "\n".join(
        [
            "# Peak timing verification report",
            "",
            "## Executive summary",
            "- Этот отчёт показывает, насколько система умеет не только угадать Tmax, но и поймать время пика.",
            "- Пока ключевой риск — не плохая арифметика, а отсутствие `actual_peak_local` в части live evidence.",
            "",
            render_table(
                [
                    "ICAO",
                    "Rows",
                    "Live",
                    "Usable",
                    "Peak seen",
                    "Live peak seen",
                    "Peak MAE",
                    "Live peak MAE",
                    "Latest actual peak",
                    "Latest issued peak",
                    "Action",
                ],
                [
                    [
                        row["icao"],
                        row["row_count"],
                        row["live_rows"],
                        row["usable_rows"],
                        _pct(row.get("peak_timing_non_null_rate")),
                        _pct(row.get("live_peak_timing_non_null_rate")),
                        _metric(row.get("peak_timing_mae"), 2),
                        _metric(row.get("live_peak_timing_mae"), 2),
                        row.get("latest_actual_peak_local") or "-",
                        row.get("latest_issued_peak_local") or "-",
                        row.get("recommended_action") or "-",
                    ]
                    for row in rows
                ],
            ),
        ]
    ) + "\n"
