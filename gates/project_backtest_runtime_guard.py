from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: backtest-based runtime guard that keeps calibration findings in support/shadow until walk-forward evidence passes.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


CITY_QUALITY_PATH = Path("reports/analysis/polymeteo_city_quality_summary.csv")
TARGETED_INTERVENTIONS_PATH = Path("reports/analysis/polymeteo_temperature_targeted_interventions.csv")
TARGETED_BACKTEST_PATH = Path("reports/analysis/polymeteo_temperature_targeted_backtest.md")

BACKTEST_RUNTIME_GUARD_REPORT_PATH = Path("reports/analysis/backtest_runtime_guard.md")
BACKTEST_RUNTIME_GUARD_CSV_PATH = Path("reports/analysis/backtest_runtime_guard.csv")
BACKTEST_RUNTIME_GUARD_JSON_PATH = Path("runtime/backtest_runtime_guard.json")

RUNTIME_BLOCKED_ACTIONS = (
    "runtime_temperature_calibration",
    "confidence_uplift",
    "threshold_retune",
    "alert_expansion_from_backtest",
)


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


def _as_bool(value: Any) -> Optional[bool]:
    text = str(value or "").strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None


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


def _load_city_quality_rows(repo_root: Path) -> List[Dict[str, str]]:
    return _read_csv_rows(repo_root / CITY_QUALITY_PATH)


def _load_intervention_rows(repo_root: Path) -> List[Dict[str, str]]:
    return _read_csv_rows(repo_root / TARGETED_INTERVENTIONS_PATH)


def evaluate_targeted_calibration_gate(repo_root: Path) -> Dict[str, Any]:
    rows = _load_intervention_rows(repo_root)
    gate_rows = [
        row
        for row in rows
        if str(row.get("table") or "") == "acceptance_gate"
        and str(row.get("variant") or "").strip()
        and str(row.get("variant") or "").strip() != "baseline"
    ]
    accepted_variants = [
        str(row.get("variant") or "").strip()
        for row in gate_rows
        if _as_bool(row.get("accepted_candidate")) is True
    ]
    rejected_variants = [
        str(row.get("variant") or "").strip()
        for row in gate_rows
        if _as_bool(row.get("accepted_candidate")) is False
    ]

    report_text = ""
    try:
        report_text = (repo_root / TARGETED_BACKTEST_PATH).read_text(encoding="utf-8")
    except OSError:
        report_text = ""

    text_lower = report_text.lower()
    report_warns_against_runtime = (
        "calibration change" in text_lower
        and "runtime" in text_lower
        and "walk-forward" in text_lower
    )

    if gate_rows and not accepted_variants:
        return {
            "runtime_calibration_status": "blocked",
            "runtime_calibration_allowed": False,
            "reason": "all targeted walk-forward calibration variants failed acceptance gate",
            "accepted_variants": [],
            "rejected_variants": rejected_variants,
            "gate_rows": len(gate_rows),
            "report_warns_against_runtime": report_warns_against_runtime,
        }

    if accepted_variants:
        return {
            "runtime_calibration_status": "candidate",
            "runtime_calibration_allowed": False,
            "reason": "accepted variants require separate controlled rollout before live use",
            "accepted_variants": accepted_variants,
            "rejected_variants": rejected_variants,
            "gate_rows": len(gate_rows),
            "report_warns_against_runtime": report_warns_against_runtime,
        }

    if report_warns_against_runtime:
        return {
            "runtime_calibration_status": "blocked",
            "runtime_calibration_allowed": False,
            "reason": "targeted backtest report warns against runtime calibration",
            "accepted_variants": [],
            "rejected_variants": [],
            "gate_rows": 0,
            "report_warns_against_runtime": True,
        }

    return {
        "runtime_calibration_status": "unknown",
        "runtime_calibration_allowed": False,
        "reason": "missing targeted calibration acceptance evidence",
        "accepted_variants": [],
        "rejected_variants": [],
        "gate_rows": 0,
        "report_warns_against_runtime": report_warns_against_runtime,
    }


def _city_guard_status(row: Dict[str, Any]) -> Tuple[str, List[str]]:
    station_day_n = _safe_int(row.get("station_day_n")) or _safe_int(row.get("n")) or 0
    mae = _safe_float(row.get("mae"))
    bias = _safe_float(row.get("bias"))
    hit_rate = _safe_float(row.get("contract_hit_rate"))
    overforecast = _safe_float(row.get("overforecast_share"))
    confidence_status = str(row.get("confidence_status") or "").strip().lower()
    promotability_status = str(row.get("promotability_status") or "").strip().lower()
    stability_status = str(row.get("stability_status") or "").strip().lower()

    reasons: List[str] = []
    if station_day_n < 3:
        reasons.append("insufficient_station_day_history")
        return "insufficient_history", reasons

    if mae is not None and mae >= 0.5:
        reasons.append("mae_at_or_above_0.5c")
    if bias is not None and abs(bias) >= 0.5:
        reasons.append("absolute_bias_at_or_above_0.5c")
    if hit_rate is not None and hit_rate < 0.5:
        reasons.append("contract_hit_rate_below_50pct")
    if overforecast is not None and overforecast >= 0.75 and (hit_rate is None or hit_rate < 0.85):
        reasons.append("one_sided_overforecast_risk")

    hard_gate_reasons = {
        "mae_at_or_above_0.5c",
        "absolute_bias_at_or_above_0.5c",
        "contract_hit_rate_below_50pct",
    }
    if any(reason in hard_gate_reasons for reason in reasons):
        return "gate", reasons

    if promotability_status == "needs_gating":
        reasons.append("city_quality_requires_gating")
    if confidence_status in {"miscalibrated", "insufficient_data"}:
        reasons.append(f"confidence_{confidence_status}")
    if stability_status in {"unstable", "insufficient_data"}:
        reasons.append(f"stability_{stability_status}")
    if hit_rate is not None and hit_rate < 0.7:
        reasons.append("contract_hit_rate_below_70pct")
    if overforecast is not None and overforecast >= 0.6:
        reasons.append("overforecast_watch")

    if reasons:
        return "watch_support", reasons
    return "support_ready", ["backtest_support_profile_clean"]


def _allowed_use_for_status(status: str) -> str:
    if status == "support_ready":
        return "truth_path_allowed; backtest_support_only"
    if status == "watch_support":
        return "truth_path_allowed; backtest_support_watch"
    if status == "gate":
        return "truth_path_only; backtest_diagnostics_only"
    return "truth_path_allowed; no_backtest_promotion"


def _recommendation_for_status(status: str, reasons: Sequence[str]) -> str:
    reason_set = set(reasons)
    if status == "support_ready":
        return "monitor; keep backtest as support, not authority"
    if status == "insufficient_history":
        return "accumulate more station-day history before promotion"
    if status == "gate":
        if "contract_hit_rate_below_50pct" in reason_set:
            return "gate; do not promote until closeout hit-rate recovers"
        if "mae_at_or_above_0.5c" in reason_set or "absolute_bias_at_or_above_0.5c" in reason_set:
            return "gate; inspect station bias in shadow before any runtime change"
        return "gate; keep diagnostics only"
    if "confidence_miscalibrated" in reason_set:
        return "watch; cap narrative confidence, no confidence uplift from backtest"
    if "overforecast_watch" in reason_set:
        return "watch; monitor one-sided overforecast before alert expansion"
    return "watch; keep support-only until more evidence accumulates"


def build_backtest_runtime_guard_rows(
    repo_root: Path,
    *,
    calibration_gate: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    gate = dict(calibration_gate or evaluate_targeted_calibration_gate(repo_root))
    city_rows = _load_city_quality_rows(repo_root)
    output_rows: List[Dict[str, Any]] = []

    for row in city_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        status, reasons = _city_guard_status(row)
        runtime_allowed = bool(gate.get("runtime_calibration_allowed")) and status == "support_ready"
        blocked_actions = list(RUNTIME_BLOCKED_ACTIONS)
        if status in {"gate", "insufficient_history"}:
            blocked_actions.append("city_promotion_from_backtest")

        output_rows.append(
            {
                "icao": icao,
                "city": str(row.get("city") or "").strip(),
                "station_day_n": _safe_int(row.get("station_day_n")) or "",
                "mae": _format_float(_safe_float(row.get("mae"))),
                "bias": _format_float(_safe_float(row.get("bias"))),
                "contract_hit_rate": _format_float(_safe_float(row.get("contract_hit_rate"))),
                "overforecast_share": _format_float(_safe_float(row.get("overforecast_share"))),
                "confidence_status": str(row.get("confidence_status") or "").strip(),
                "promotability_status": str(row.get("promotability_status") or "").strip(),
                "stability_status": str(row.get("stability_status") or "").strip(),
                "backtest_guard_status": status,
                "runtime_calibration_allowed": str(runtime_allowed),
                "allowed_use": _allowed_use_for_status(status),
                "blocked_actions": ";".join(blocked_actions),
                "reason": ";".join(reasons),
                "recommendation": _recommendation_for_status(status, reasons),
                "global_calibration_gate_status": str(gate.get("runtime_calibration_status") or "unknown"),
            }
        )

    output_rows.sort(key=lambda row: (str(row.get("backtest_guard_status")), str(row.get("icao"))))
    return output_rows


def render_backtest_runtime_guard_report(
    rows: Sequence[Dict[str, Any]],
    *,
    calibration_gate: Dict[str, Any],
    generated_at: Optional[datetime] = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    status = str(calibration_gate.get("runtime_calibration_status") or "unknown")
    allowed = bool(calibration_gate.get("runtime_calibration_allowed"))
    reason = str(calibration_gate.get("reason") or "")
    rejected = ", ".join(calibration_gate.get("rejected_variants") or []) or "none"
    accepted = ", ".join(calibration_gate.get("accepted_variants") or []) or "none"

    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("backtest_guard_status") or "unknown")
        counts[key] = counts.get(key, 0) + 1

    lines = [
        "# Backtest Runtime Guard",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "## Global gate",
        "",
        f"- Runtime calibration status: **{status}**",
        f"- Runtime calibration allowed: **{allowed}**",
        f"- Reason: {reason}",
        f"- Accepted variants: {accepted}",
        f"- Rejected variants: {rejected}",
        "",
        "## Operating rule",
        "",
        "- Backtest findings can shape audit/support wording, but cannot shift live max, market reference, thresholds, or hard alerts.",
        "- Any city with gate/insufficient history remains diagnostics-only for backtest-driven promotion.",
        "- Truth contract remains above all backtest support layers.",
        "",
        "## City guard summary",
        "",
    ]

    for key in sorted(counts):
        lines.append(f"- {key}: {counts[key]}")

    lines.extend(
        [
            "",
            "| ICAO | City | Guard | n | MAE | Bias | Hit | Overforecast | Allowed use | Recommendation |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for row in rows:
        lines.append(
            "| {icao} | {city} | {guard} | {n} | {mae} | {bias} | {hit} | {over} | {allowed_use} | {recommendation} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                guard=row.get("backtest_guard_status") or "",
                n=row.get("station_day_n") or "",
                mae=row.get("mae") or "",
                bias=row.get("bias") or "",
                hit=row.get("contract_hit_rate") or "",
                over=row.get("overforecast_share") or "",
                allowed_use=row.get("allowed_use") or "",
                recommendation=row.get("recommendation") or "",
            )
        )

    lines.extend(
        [
            "",
            "## What this prevents",
            "",
            "- A failed calibration variant cannot silently move into runtime.",
            "- A green truth-path city cannot be overpromoted by a weak backtest confidence bucket.",
            "- A gate city cannot gain hard-alert or threshold authority from noisy historical support.",
            "",
        ]
    )
    return "\n".join(lines)


def build_backtest_runtime_guard_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root) if repo_root is not None else BASE_DIR
    generated_at = datetime.now(timezone.utc)
    calibration_gate = evaluate_targeted_calibration_gate(root)
    rows = build_backtest_runtime_guard_rows(root, calibration_gate=calibration_gate)

    report_path = root / BACKTEST_RUNTIME_GUARD_REPORT_PATH
    csv_path = root / BACKTEST_RUNTIME_GUARD_CSV_PATH
    json_path = root / BACKTEST_RUNTIME_GUARD_JSON_PATH

    _write_csv(csv_path, rows)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        render_backtest_runtime_guard_report(rows, calibration_gate=calibration_gate, generated_at=generated_at),
        encoding="utf-8",
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(
            {
                "generated_at": generated_at.isoformat(timespec="seconds"),
                "calibration_gate": calibration_gate,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "report_path": str(report_path),
        "csv_path": str(csv_path),
        "json_path": str(json_path),
        "calibration_gate": calibration_gate,
        "rows": rows,
    }


__all__ = [
    "BACKTEST_RUNTIME_GUARD_CSV_PATH",
    "BACKTEST_RUNTIME_GUARD_JSON_PATH",
    "BACKTEST_RUNTIME_GUARD_REPORT_PATH",
    "build_backtest_runtime_guard_outputs",
    "build_backtest_runtime_guard_rows",
    "evaluate_targeted_calibration_gate",
    "render_backtest_runtime_guard_report",
]
