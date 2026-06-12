from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: operational backtest control plane for lineage, closeout accumulation, and promotion readiness without live retuning.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from scripts.polymeteo_backtest_post_analysis import (
    join_station_day_data,
    load_daily_stats,
    load_intraday_snapshots,
    load_station_thresholds,
    summarize_dataset,
)


BACKTEST_RUNTIME_GUARD_CSV_PATH = Path("reports/analysis/backtest_runtime_guard.csv")
TARGETED_INTERVENTIONS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_targeted_interventions.csv")

BACKTEST_OPERATIONS_REPORT_PATH = Path("reports/analysis/backtest_operations_plan.md")
BACKTEST_LINEAGE_CSV_PATH = Path("reports/analysis/backtest_lineage_audit.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_CSV_PATH = Path("reports/analysis/backtest_closeout_accumulator.csv")
BACKTEST_PROMOTION_CRITERIA_CSV_PATH = Path("reports/analysis/backtest_promotion_criteria.csv")
BACKTEST_CITY_DASHBOARD_CSV_PATH = Path("reports/analysis/backtest_city_dashboard.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_JSON_PATH = Path("runtime/backtest_closeout_accumulator.json")

MIN_PROMOTION_CLOSEOUTS = 8
MIN_WALK_FORWARD_CLOSEOUTS = 8
MAX_PROMOTION_MAE = 0.35
MAX_PROMOTION_ABS_BIAS = 0.30
MIN_PROMOTION_HIT_RATE = 0.70
MAX_PROMOTION_OVERFORECAST = 0.60


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> Optional[int]:
    number = _safe_float(value)
    if number is None:
        return None
    try:
        return int(round(number))
    except (TypeError, ValueError):
        return None


def _format_float(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return ""
    return f"{value:.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _city_from_rows(rows: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        city = str(row.get("city") or "").strip()
        if icao and city:
            result[icao] = city
    return result


def _station_days(rows: Iterable[Dict[str, Any]]) -> Set[Tuple[str, str]]:
    days: Set[Tuple[str, str]] = set()
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        date = str(row.get("localdate") or row.get("local_date") or "").strip()
        if icao and date:
            days.add((icao, date))
    return days


def load_backtest_context(repo_root: Path) -> Dict[str, Any]:
    try:
        thresholds = load_station_thresholds(repo_root)
        snapshot_rows = load_intraday_snapshots(repo_root)
        city_lookup = {row["icao"]: row["city"] for row in snapshot_rows if row.get("city")}
        daily_rows = load_daily_stats(repo_root, city_lookup, thresholds)
        intraday_rows, station_day_rows = join_station_day_data(snapshot_rows, daily_rows, thresholds)
        dataset_summary = summarize_dataset(snapshot_rows, daily_rows, station_day_rows)
        error = ""
    except Exception as exc:
        snapshot_rows = []
        daily_rows = []
        intraday_rows = []
        station_day_rows = []
        dataset_summary = {
            "snapshot_rows": 0,
            "snapshot_station_days": 0,
            "daily_rows": 0,
            "daily_station_days": 0,
            "matched_station_days": 0,
            "unmatched_snapshot_days": 0,
            "unmatched_daily_days": 0,
        }
        error = f"{type(exc).__name__}: {exc}"

    guard_rows = _read_csv_rows(repo_root / BACKTEST_RUNTIME_GUARD_CSV_PATH)
    intervention_rows = _read_csv_rows(repo_root / TARGETED_INTERVENTIONS_CSV_PATH)
    return {
        "snapshot_rows": snapshot_rows,
        "daily_rows": daily_rows,
        "intraday_rows": intraday_rows,
        "station_day_rows": station_day_rows,
        "dataset_summary": dataset_summary,
        "guard_rows": guard_rows,
        "intervention_rows": intervention_rows,
        "load_error": error,
    }


def _baseline_walk_forward_n(intervention_rows: Sequence[Dict[str, Any]]) -> int:
    for row in intervention_rows:
        if str(row.get("table") or "") == "variant_comparison" and str(row.get("variant") or "") == "baseline":
            return _safe_int(row.get("n")) or 0
    return 0


def _gate_variant_counts(intervention_rows: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    gate_rows = [
        row
        for row in intervention_rows
        if str(row.get("table") or "") == "acceptance_gate"
        and str(row.get("variant") or "").strip()
        and str(row.get("variant") or "").strip() != "baseline"
    ]
    accepted = [
        row
        for row in gate_rows
        if str(row.get("accepted_candidate") or "").strip().lower() == "true"
    ]
    return len(gate_rows), len(accepted)


def build_backtest_lineage_rows(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    summary = context.get("dataset_summary") or {}
    intervention_rows = context.get("intervention_rows") or []
    gate_total, gate_accepted = _gate_variant_counts(intervention_rows)
    return [
        {
            "layer": "intraday_snapshots",
            "source": "data/backtest_snapshots/*.jsonl",
            "rows": summary.get("snapshot_rows", 0),
            "station_days": summary.get("snapshot_station_days", 0),
            "meaning_of_n": "all captured intraday replay snapshots",
            "canonical_use": "replay timing, support diagnostics, drift detection",
            "promotion_allowed": "False",
        },
        {
            "layer": "daily_closeouts",
            "source": "forecast_history.json",
            "rows": summary.get("daily_rows", 0),
            "station_days": summary.get("daily_station_days", 0),
            "meaning_of_n": "station-days with final real_max and predicted_max",
            "canonical_use": "final closeout truth for backtest scoring",
            "promotion_allowed": "False",
        },
        {
            "layer": "matched_station_days",
            "source": "joined intraday snapshot + daily closeout",
            "rows": summary.get("matched_station_days", 0),
            "station_days": summary.get("matched_station_days", 0),
            "meaning_of_n": "station-days that have both replay and final closeout",
            "canonical_use": "station/day model quality metrics",
            "promotion_allowed": "False",
        },
        {
            "layer": "walk_forward_subset",
            "source": "reports/analysis/polymeteo_temperature_targeted_interventions.csv",
            "rows": _baseline_walk_forward_n(intervention_rows),
            "station_days": _baseline_walk_forward_n(intervention_rows),
            "meaning_of_n": "walk-forward evaluation rows after training windows",
            "canonical_use": "calibration acceptance gate",
            "promotion_allowed": "False",
        },
        {
            "layer": "acceptance_gate",
            "source": "reports/analysis/polymeteo_temperature_targeted_interventions.csv",
            "rows": gate_total,
            "station_days": "",
            "meaning_of_n": "candidate calibration variants tested against acceptance rules",
            "canonical_use": "block or allow controlled rollout",
            "promotion_allowed": str(gate_accepted > 0),
        },
        {
            "layer": "runtime_guard",
            "source": "reports/analysis/backtest_runtime_guard.csv",
            "rows": len(context.get("guard_rows") or []),
            "station_days": "",
            "meaning_of_n": "city-level guard rows derived from backtest quality",
            "canonical_use": "prevent failed backtest evidence from changing live truth",
            "promotion_allowed": "False",
        },
    ]


def classify_closeout_accumulation(
    *,
    matched_days: int,
    pending_days: int,
    latest_snapshot_date: str,
    latest_closeout_date: str,
    current_day_pending: bool = False,
    historical_gap_days: int = 0,
) -> Tuple[str, str]:
    if current_day_pending:
        return "waiting_closeout", "latest snapshot day still needs final closeout"
    if historical_gap_days > 0 and matched_days >= MIN_WALK_FORWARD_CLOSEOUTS:
        return "walk_forward_ready_with_archival_gaps", "enough closeouts for walk-forward; backfill old snapshot-only gaps separately"
    if historical_gap_days > 0 and matched_days >= 5:
        return "accumulating_with_archival_gaps", "history is usable but old snapshot-only gaps should be backfilled"
    if matched_days >= MIN_WALK_FORWARD_CLOSEOUTS:
        return "walk_forward_ready", "enough matched closeouts for a new walk-forward pass"
    if matched_days >= 5:
        return "accumulating", "near minimum, keep collecting closeouts"
    if latest_snapshot_date and not latest_closeout_date:
        return "waiting_first_closeout", "snapshots exist but no final closeout yet"
    return "thin_history", "not enough matched station-day closeouts"


def build_closeout_accumulator_rows(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    snapshot_rows = context.get("snapshot_rows") or []
    daily_rows = context.get("daily_rows") or []
    station_day_rows = context.get("station_day_rows") or []
    guard_rows = context.get("guard_rows") or []

    snapshot_days = _station_days(snapshot_rows)
    closeout_days = _station_days(daily_rows)
    matched_days = _station_days(station_day_rows)
    city_lookup = _city_from_rows(list(snapshot_rows) + list(daily_rows) + list(guard_rows))
    icaos = sorted({icao for icao, _date in snapshot_days | closeout_days | matched_days} | set(city_lookup))

    rows: List[Dict[str, Any]] = []
    for icao in icaos:
        city = city_lookup.get(icao, icao)
        city_snapshot_days = sorted(date for station, date in snapshot_days if station == icao)
        city_closeout_days = sorted(date for station, date in closeout_days if station == icao)
        city_matched_days = sorted(date for station, date in matched_days if station == icao)
        pending = sorted(set(city_snapshot_days) - set(city_matched_days))
        latest_snapshot_date = city_snapshot_days[-1] if city_snapshot_days else ""
        latest_closeout_date = city_closeout_days[-1] if city_closeout_days else ""
        current_day_pending = bool(latest_snapshot_date and latest_snapshot_date in set(pending))
        historical_gap_days = max(0, len(pending) - (1 if current_day_pending else 0))
        status, reason = classify_closeout_accumulation(
            matched_days=len(city_matched_days),
            pending_days=len(pending),
            latest_snapshot_date=latest_snapshot_date,
            latest_closeout_date=latest_closeout_date,
            current_day_pending=current_day_pending,
            historical_gap_days=historical_gap_days,
        )
        rows.append(
            {
                "icao": icao,
                "city": city,
                "snapshot_days": len(city_snapshot_days),
                "closeout_days": len(city_closeout_days),
                "matched_closeout_days": len(city_matched_days),
                "pending_closeout_days": len(pending),
                "current_day_pending": str(current_day_pending),
                "historical_gap_days": historical_gap_days,
                "latest_snapshot_date": latest_snapshot_date,
                "latest_closeout_date": latest_closeout_date,
                "pending_dates": ";".join(pending[-5:]),
                "accumulation_status": status,
                "reason": reason,
            }
        )
    return rows


def evaluate_promotion_criteria(guard_row: Dict[str, Any], closeout_row: Dict[str, Any]) -> Dict[str, Any]:
    icao = str(guard_row.get("icao") or closeout_row.get("icao") or "").strip().upper()
    n = _safe_int(guard_row.get("station_day_n")) or _safe_int(closeout_row.get("matched_closeout_days")) or 0
    mae = _safe_float(guard_row.get("mae"))
    bias = _safe_float(guard_row.get("bias"))
    hit_rate = _safe_float(guard_row.get("contract_hit_rate"))
    overforecast = _safe_float(guard_row.get("overforecast_share"))
    guard_status = str(guard_row.get("backtest_guard_status") or "").strip()
    global_gate = str(guard_row.get("global_calibration_gate_status") or "").strip() or "unknown"
    pending_closeouts = _safe_int(closeout_row.get("pending_closeout_days")) or 0
    current_day_pending = str(closeout_row.get("current_day_pending") or "").strip().lower() == "true"
    historical_gap_days = _safe_int(closeout_row.get("historical_gap_days")) or 0

    missing: List[str] = []
    passed: List[str] = []

    checks = [
        ("min_closeouts", n >= MIN_PROMOTION_CLOSEOUTS, f"need n>={MIN_PROMOTION_CLOSEOUTS}"),
        ("mae", mae is not None and mae <= MAX_PROMOTION_MAE, f"need MAE<={MAX_PROMOTION_MAE:.2f}C"),
        ("bias", bias is not None and abs(bias) <= MAX_PROMOTION_ABS_BIAS, f"need abs(bias)<={MAX_PROMOTION_ABS_BIAS:.2f}C"),
        ("hit_rate", hit_rate is not None and hit_rate >= MIN_PROMOTION_HIT_RATE, f"need hit_rate>={MIN_PROMOTION_HIT_RATE:.2f}"),
        ("overforecast", overforecast is not None and overforecast <= MAX_PROMOTION_OVERFORECAST, f"need overforecast<={MAX_PROMOTION_OVERFORECAST:.2f}"),
        ("no_current_day_pending", not current_day_pending, "need latest snapshot day closeout"),
        ("city_guard", guard_status == "support_ready", "need backtest guard support_ready"),
        ("global_gate", global_gate not in {"blocked", "unknown", ""}, "need global calibration gate unblocked"),
    ]
    for name, ok, reason in checks:
        if ok:
            passed.append(name)
        else:
            missing.append(reason)

    if "need global calibration gate unblocked" in missing:
        status = "blocked_global_gate"
    elif guard_status in {"gate", "insufficient_history"}:
        status = "blocked_city_gate"
    elif missing:
        status = "watch"
    else:
        status = "promotion_candidate"

    return {
        "icao": icao,
        "city": guard_row.get("city") or closeout_row.get("city") or icao,
        "station_day_n": n,
        "mae": _format_float(mae),
        "bias": _format_float(bias),
        "contract_hit_rate": _format_float(hit_rate),
        "overforecast_share": _format_float(overforecast),
        "backtest_guard_status": guard_status,
        "global_calibration_gate_status": global_gate,
        "pending_closeout_days": pending_closeouts,
        "current_day_pending": str(current_day_pending),
        "historical_gap_days": historical_gap_days,
        "promotion_status": status,
        "passed_checks": ";".join(passed),
        "missing_evidence": ";".join(missing),
        "non_blocking_notes": "backfill archival snapshot-only gaps" if historical_gap_days > 0 else "",
        "allowed_next_step": "repeat_walk_forward_only" if status != "promotion_candidate" else "controlled_shadow_candidate",
    }


def build_promotion_criteria_rows(
    guard_rows: Sequence[Dict[str, Any]],
    closeout_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    closeout_by_icao = {str(row.get("icao") or "").strip().upper(): row for row in closeout_rows}
    guard_by_icao = {str(row.get("icao") or "").strip().upper(): row for row in guard_rows}
    icaos = sorted(set(closeout_by_icao) | set(guard_by_icao))
    rows = [
        evaluate_promotion_criteria(guard_by_icao.get(icao, {"icao": icao}), closeout_by_icao.get(icao, {"icao": icao}))
        for icao in icaos
        if icao
    ]
    rows.sort(key=lambda row: (str(row.get("promotion_status")), str(row.get("icao"))))
    return rows


def _action_for_dashboard(promotion_row: Dict[str, Any], closeout_row: Dict[str, Any]) -> str:
    status = str(promotion_row.get("promotion_status") or "")
    accumulation = str(closeout_row.get("accumulation_status") or "")
    current_day_pending = str(closeout_row.get("current_day_pending") or "").strip().lower() == "true"
    if status == "promotion_candidate":
        return "run controlled shadow replay before any live rollout"
    if current_day_pending or accumulation == "waiting_first_closeout":
        return "wait for final closeout, then rerun guard"
    if status == "blocked_global_gate":
        return "accumulate closeouts and rerun walk-forward"
    if status == "blocked_city_gate":
        return "keep city gated; inspect weak metrics in shadow"
    return "monitor; no live retune"


def build_city_dashboard_rows(
    guard_rows: Sequence[Dict[str, Any]],
    closeout_rows: Sequence[Dict[str, Any]],
    promotion_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    guard_by_icao = {str(row.get("icao") or "").strip().upper(): row for row in guard_rows}
    closeout_by_icao = {str(row.get("icao") or "").strip().upper(): row for row in closeout_rows}
    promotion_by_icao = {str(row.get("icao") or "").strip().upper(): row for row in promotion_rows}
    rows: List[Dict[str, Any]] = []
    for icao in sorted(set(guard_by_icao) | set(closeout_by_icao) | set(promotion_by_icao)):
        guard = guard_by_icao.get(icao, {})
        closeout = closeout_by_icao.get(icao, {})
        promotion = promotion_by_icao.get(icao, {})
        rows.append(
            {
                "icao": icao,
                "city": guard.get("city") or closeout.get("city") or promotion.get("city") or icao,
                "matched_closeout_days": closeout.get("matched_closeout_days", ""),
                "pending_closeout_days": closeout.get("pending_closeout_days", ""),
                "current_day_pending": closeout.get("current_day_pending", ""),
                "historical_gap_days": closeout.get("historical_gap_days", ""),
                "backtest_guard_status": guard.get("backtest_guard_status", ""),
                "promotion_status": promotion.get("promotion_status", ""),
                "mae": guard.get("mae", ""),
                "bias": guard.get("bias", ""),
                "contract_hit_rate": guard.get("contract_hit_rate", ""),
                "overforecast_share": guard.get("overforecast_share", ""),
                "next_action": _action_for_dashboard(promotion, closeout),
            }
        )
    return rows


def render_backtest_operations_report(
    *,
    lineage_rows: Sequence[Dict[str, Any]],
    closeout_rows: Sequence[Dict[str, Any]],
    promotion_rows: Sequence[Dict[str, Any]],
    dashboard_rows: Sequence[Dict[str, Any]],
    load_error: str = "",
    generated_at: Optional[datetime] = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    pending_count = sum(_safe_int(row.get("pending_closeout_days")) or 0 for row in closeout_rows)
    current_pending_count = len(
        [row for row in closeout_rows if str(row.get("current_day_pending") or "").strip().lower() == "true"]
    )
    historical_gap_count = sum(_safe_int(row.get("historical_gap_days")) or 0 for row in closeout_rows)
    blocked_global = len([row for row in promotion_rows if row.get("promotion_status") == "blocked_global_gate"])
    candidate_count = len([row for row in promotion_rows if row.get("promotion_status") == "promotion_candidate"])

    lines = [
        "# Backtest Operations Plan",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "## Current decision",
        "",
        "- Live max, settlement truth, thresholds, and hard alerts stay unchanged.",
        "- Backtest is control/audit evidence only until the global calibration gate is unblocked by walk-forward.",
        f"- Pending closeout station-days: **{pending_count}**.",
        f"- Current open-day pending cities: **{current_pending_count}**.",
        f"- Historical snapshot-only gaps: **{historical_gap_count}**.",
        f"- Cities blocked by global gate: **{blocked_global}**.",
        f"- Promotion candidates: **{candidate_count}**.",
    ]
    if load_error:
        lines.append(f"- Load warning: `{load_error}`.")

    lines.extend(["", "## Lineage", ""])
    for row in lineage_rows:
        lines.append(
            f"- `{row['layer']}`: rows={row['rows']}, station_days={row['station_days']} -> {row['meaning_of_n']}."
        )

    lines.extend(
        [
            "",
            "## Promotion gates",
            "",
            f"- Minimum closeouts: `{MIN_PROMOTION_CLOSEOUTS}`.",
            f"- MAE ceiling: `{MAX_PROMOTION_MAE:.2f}C`.",
            f"- Absolute bias ceiling: `{MAX_PROMOTION_ABS_BIAS:.2f}C`.",
            f"- Hit-rate floor: `{MIN_PROMOTION_HIT_RATE:.2f}`.",
            f"- Overforecast ceiling: `{MAX_PROMOTION_OVERFORECAST:.2f}`.",
            "- Global calibration gate must be unblocked; currently this keeps all runtime retuning blocked.",
            "",
            "## City dashboard",
            "",
            "| ICAO | City | Closeouts | Pending | Guard | Promotion | Next action |",
            "| --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )
    for row in dashboard_rows:
        lines.append(
            "| {icao} | {city} | {matched} | {pending} | {guard} | {promotion} | {action} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                matched=row.get("matched_closeout_days") or 0,
                pending=row.get("pending_closeout_days") or 0,
                guard=row.get("backtest_guard_status") or "",
                promotion=row.get("promotion_status") or "",
                action=row.get("next_action") or "",
            )
        )

    lines.extend(
        [
            "",
            "## Do next",
            "",
            "1. Keep accumulating daily closeouts.",
            "2. Rerun the same walk-forward comparison after enough new station-days arrive.",
            "3. Allow only controlled shadow candidates after both city and global gates pass.",
            "4. Do not tune live max/alerts from backtest while the global gate is blocked.",
            "",
        ]
    )
    return "\n".join(lines)


def build_backtest_operations_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    context = load_backtest_context(root)
    lineage_rows = build_backtest_lineage_rows(context)
    closeout_rows = build_closeout_accumulator_rows(context)
    promotion_rows = build_promotion_criteria_rows(context.get("guard_rows") or [], closeout_rows)
    dashboard_rows = build_city_dashboard_rows(context.get("guard_rows") or [], closeout_rows, promotion_rows)

    report_path = root / BACKTEST_OPERATIONS_REPORT_PATH
    lineage_path = root / BACKTEST_LINEAGE_CSV_PATH
    closeout_path = root / BACKTEST_CLOSEOUT_ACCUMULATOR_CSV_PATH
    promotion_path = root / BACKTEST_PROMOTION_CRITERIA_CSV_PATH
    dashboard_path = root / BACKTEST_CITY_DASHBOARD_CSV_PATH
    json_path = root / BACKTEST_CLOSEOUT_ACCUMULATOR_JSON_PATH

    _write_csv(lineage_path, lineage_rows)
    _write_csv(closeout_path, closeout_rows)
    _write_csv(promotion_path, promotion_rows)
    _write_csv(dashboard_path, dashboard_rows)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_backtest_operations_report(
            lineage_rows=lineage_rows,
            closeout_rows=closeout_rows,
            promotion_rows=promotion_rows,
            dashboard_rows=dashboard_rows,
            load_error=str(context.get("load_error") or ""),
            generated_at=generated_at,
        ),
        encoding="utf-8",
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(
            {
                "generated_at": generated_at.isoformat(timespec="seconds"),
                "closeout_accumulator": closeout_rows,
                "promotion_criteria": promotion_rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "report_path": str(report_path),
        "lineage_csv_path": str(lineage_path),
        "closeout_csv_path": str(closeout_path),
        "promotion_csv_path": str(promotion_path),
        "dashboard_csv_path": str(dashboard_path),
        "closeout_json_path": str(json_path),
        "lineage_rows": lineage_rows,
        "closeout_rows": closeout_rows,
        "promotion_rows": promotion_rows,
        "dashboard_rows": dashboard_rows,
    }


__all__ = [
    "build_backtest_operations_outputs",
    "build_backtest_lineage_rows",
    "build_closeout_accumulator_rows",
    "build_promotion_criteria_rows",
    "build_city_dashboard_rows",
    "classify_closeout_accumulation",
    "evaluate_promotion_criteria",
]
