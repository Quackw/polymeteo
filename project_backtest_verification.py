from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from project_paths import data_file
from evidence.project_source_qc import build_source_reliability_profile


SOURCE_VERIFICATION_FILE = data_file("source_verification.jsonl")


def append_source_verification_row(row: Dict, path: Optional[Path] = None) -> str:
    target = Path(path or SOURCE_VERIFICATION_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    row_id = (
        row.get("row_id")
        or f"{row.get('date_local') or 'unknown'}:{row.get('icao') or 'unknown'}:{row.get('issued_at_utc') or 'na'}"
    )
    payload = dict(row)
    payload["row_id"] = row_id
    with open(target, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return row_id


def load_source_verification_rows(
    *,
    path: Optional[Path] = None,
    icao: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> List[Dict]:
    target = Path(path or SOURCE_VERIFICATION_FILE)
    if not target.exists():
        return []

    rows: List[Dict] = []
    with open(target, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if icao and str(row.get("icao")) != str(icao):
                continue
            date_local = str(row.get("date_local") or "")
            if date_from and date_local and date_local < date_from:
                continue
            if date_to and date_local and date_local > date_to:
                continue
            rows.append(row)
    rows.sort(key=lambda item: (str(item.get("date_local") or ""), str(item.get("icao") or ""), str(item.get("issued_at_utc") or "")))
    return rows


def compute_source_backtest_metrics(rows: Iterable[Dict]) -> Dict[str, Optional[float]]:
    entries = [dict(row) for row in rows]
    if not entries:
        return {
            "row_count": 0,
            "tmax_mae": None,
            "peak_timing_mae": None,
            "stale_data_rate": None,
            "taf_support_rate": None,
            "nowcast_support_rate": None,
            "false_upside_after_closeout_rate": None,
        }

    def _values(field):
        vals = []
        for row in entries:
            value = row.get(field)
            if value is None:
                continue
            try:
                vals.append(abs(float(value)))
            except (TypeError, ValueError):
                continue
        return vals

    tmax_errors = _values("tmax_absolute_error")
    peak_errors = _values("peak_timing_error")
    stale_rows = 0
    taf_hits = 0
    taf_total = 0
    nowcast_hits = 0
    false_upside_rows = 0
    for row in entries:
        source_snapshot = row.get("source_qc_snapshot") or {}
        if "stale_metar" in (source_snapshot.get("stale_flags") or []):
            stale_rows += 1
        if row.get("taf_support_flag") is not None:
            taf_total += 1
            if row.get("taf_support_flag"):
                taf_hits += 1
        if row.get("nowcast_hit_flag"):
            nowcast_hits += 1
        if row.get("false_upside_after_closeout_flag"):
            false_upside_rows += 1

    total = len(entries)
    return {
        "row_count": total,
        "tmax_mae": None if not tmax_errors else round(sum(tmax_errors) / len(tmax_errors), 3),
        "peak_timing_mae": None if not peak_errors else round(sum(peak_errors) / len(peak_errors), 3),
        "stale_data_rate": round(stale_rows / total, 3),
        "taf_support_rate": None if taf_total == 0 else round(taf_hits / taf_total, 3),
        "nowcast_support_rate": round(nowcast_hits / total, 3),
        "false_upside_after_closeout_rate": round(false_upside_rows / total, 3),
    }


def run_source_verification_backtest(
    rows: Iterable[Dict],
    *,
    warmup_rows: int = 3,
) -> Dict[str, object]:
    ordered = sorted(
        [dict(row) for row in rows],
        key=lambda item: (str(item.get("date_local") or ""), str(item.get("icao") or ""), str(item.get("issued_at_utc") or "")),
    )
    replay_rows: List[Dict] = []
    history_by_icao: Dict[str, List[Dict]] = {}

    for row in ordered:
        icao = str(row.get("icao") or "")
        city_history = list(history_by_icao.get(icao) or [])
        reliability_before = build_source_reliability_profile(
            stats_log=city_history,
            source_qc_history=[item.get("source_qc_snapshot") or {} for item in city_history],
            verification_counters=None,
        )
        replay_row = dict(row)
        replay_row["historical_sample_before"] = len(city_history)
        replay_row["reliability_score_before"] = reliability_before.get("reliability_score")
        replay_row["reliability_bucket_before"] = reliability_before.get("reliability_bucket")
        replay_row["weak_sample_flag_before"] = reliability_before.get("weak_sample_flag")
        replay_row["usable_verified_sample_size_before"] = reliability_before.get("usable_verified_sample_size")
        replay_row["taf_support_rate_before"] = reliability_before.get("taf_support_rate")
        replay_row["wu_support_rate_before"] = reliability_before.get("wu_support_rate")
        replay_row["pws_support_rate_before"] = reliability_before.get("pws_support_rate")
        replay_row["nearby_support_rate_before"] = reliability_before.get("nearby_support_rate")
        replay_row["nowcast_hit_rate_before"] = reliability_before.get("nowcast_hit_rate")
        replay_row["eligible_for_scored_eval"] = len(city_history) >= warmup_rows
        replay_rows.append(replay_row)
        history_by_icao.setdefault(icao, []).append(dict(row))

    summary = compute_source_backtest_metrics(replay_rows)
    scored_rows = [row for row in replay_rows if row.get("eligible_for_scored_eval")]
    summary["scored_row_count"] = len(scored_rows)
    summary["walk_forward_integrity"] = True
    summary["no_leakage_assumed"] = True
    return {
        "summary": summary,
        "rows": replay_rows,
    }


def build_source_reliability_diagnostics(rows: Iterable[Dict]) -> Dict[str, Dict]:
    per_city: Dict[str, List[Dict]] = {}
    for row in rows:
        per_city.setdefault(str(row.get("icao") or ""), []).append(dict(row))

    return {
        icao: build_source_reliability_profile(
            stats_log=city_rows,
            source_qc_history=[item.get("source_qc_snapshot") or {} for item in city_rows],
            verification_counters=None,
        )
        for icao, city_rows in per_city.items()
        if icao
    }
