from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: formal city readiness promotion engine built from evidence, not intuition.
"""

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


CITY_STATUS_MATRIX_PATH = Path("reports/analysis/city_status_matrix.csv")
TEMPERATURE_REGRESSION_AUDIT_PATH = Path("reports/analysis/temperature_regression_audit.csv")
NIGHTLY_CASES_PATH = Path("reports/analysis/nightly_cases.csv")
ACTIVE_TRADING_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
SOURCE_CITY_RELIABILITY_PATH = Path("reports/analysis/source_city_reliability.csv")
BACKTEST_CITY_DASHBOARD_PATH = Path("reports/analysis/backtest_city_dashboard.csv")
BACKTEST_PROMOTION_CRITERIA_PATH = Path("reports/analysis/backtest_promotion_criteria.csv")

PROMOTION_ENGINE_SPEC_PATH = Path("reports/analysis/promotion_engine_spec.md")
CITY_PROMOTION_MATRIX_PATH = Path("reports/analysis/city_promotion_matrix.csv")
PROMOTION_THRESHOLDS_PATH = Path("reports/analysis/promotion_thresholds.md")
CITY_UPGRADE_BLOCKERS_PATH = Path("reports/analysis/city_upgrade_blockers.md")

STATUS_ORDER = ("shadow_only", "watch", "gate", "ready")
STATUS_LEVEL = {status: index for index, status in enumerate(STATUS_ORDER)}
LEVEL_STATUS = {index: status for status, index in STATUS_LEVEL.items()}

SEVERITY_LEVEL = {
    "": 0,
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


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


def _index_by_icao(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    indexed: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            indexed[icao] = dict(row)
    return indexed


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


def _severity(value: Any) -> int:
    return SEVERITY_LEVEL.get(_lower(value), 0)


def _dimension(status: str, reason: str, blocker: str = "") -> Dict[str, str]:
    return {"status": status, "reason": reason, "blocker": blocker}


def _cap_status(current_level: int, cap_status: str) -> int:
    return min(current_level, STATUS_LEVEL[cap_status])


def load_promotion_evidence(repo_root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    sources = {
        "city_status": _index_by_icao(_read_csv_rows(repo_root / CITY_STATUS_MATRIX_PATH)),
        "temperature": _index_by_icao(_read_csv_rows(repo_root / TEMPERATURE_REGRESSION_AUDIT_PATH)),
        "nightly": _index_by_icao(_read_csv_rows(repo_root / NIGHTLY_CASES_PATH)),
        "active": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_ALIGNMENT_PATH)),
        "source_reliability": _index_by_icao(_read_csv_rows(repo_root / SOURCE_CITY_RELIABILITY_PATH)),
        "backtest_dashboard": _index_by_icao(_read_csv_rows(repo_root / BACKTEST_CITY_DASHBOARD_PATH)),
        "backtest_promotion": _index_by_icao(_read_csv_rows(repo_root / BACKTEST_PROMOTION_CRITERIA_PATH)),
    }
    return sources


def _all_icaos(evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> List[str]:
    icaos = set()
    for index in evidence.values():
        icaos.update(index.keys())
    return sorted(icaos)


def _city_name(icao: str, evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> str:
    for index in evidence.values():
        city = _clean(index.get(icao, {}).get("city"))
        if city:
            return city
    return icao


def classify_truth_alignment(temp: Dict[str, Any], nightly: Dict[str, Any], active: Dict[str, Any]) -> Dict[str, str]:
    divergence = _clean(
        active.get("divergence_status")
        or nightly.get("divergence_status")
        or temp.get("source_divergence_status")
    )
    truth_status = _clean(active.get("current_truth_status") or nightly.get("current_truth_status"))
    classification = _lower(temp.get("classification"))
    decision_ladder = _clean(temp.get("decision_ladder") or nightly.get("current_truth_status"))

    if divergence and divergence not in {"aligned", "not_applicable"}:
        return _dimension("block", f"truth divergence is {divergence}", "truth_mismatch")
    if truth_status in {"market_confirmed", "direct_observation"} or classification == "safe":
        return _dimension("pass", "truth path is aligned and confirmed enough for this layer")
    if truth_status in {"pending_confirmation", "display_only"}:
        return _dimension("watch", f"truth status is {truth_status}", "truth_not_final")
    if classification in {"watch", "needs manual review", "candidate"}:
        return _dimension("watch", f"temperature audit classification is {classification}", "truth_needs_review")
    if classification in {"broken", "blocked"}:
        return _dimension("block", f"temperature audit classification is {classification}", "truth_broken")
    if decision_ladder in {"market_confirmed", "confirmed"}:
        return _dimension("watch", "decision ladder is present but truth classification is not strong", "truth_needs_review")
    return _dimension("watch", "truth evidence is incomplete", "truth_evidence_missing")


def classify_alert_timing(nightly: Dict[str, Any], active: Dict[str, Any]) -> Dict[str, str]:
    severity = _clean(active.get("alert_timing_severity") or nightly.get("alert_timing_severity"))
    verdict = _clean(active.get("alert_timing_verdict") or nightly.get("alert_timing_verdict"))
    recommendation = _clean(active.get("alert_timing_recommendation") or nightly.get("alert_timing_recommendation"))

    sev = _severity(severity)
    if sev >= SEVERITY_LEVEL["high"]:
        return _dimension("block", f"alert timing severity is {severity}: {verdict}", "alert_timing")
    if sev == SEVERITY_LEVEL["medium"]:
        return _dimension("watch", f"alert timing needs monitoring: {verdict or recommendation}", "alert_timing_watch")
    if sev == SEVERITY_LEVEL["low"]:
        return _dimension("pass", f"alert timing is acceptable: {verdict or recommendation}")
    if verdict in {"confirm_on_time", "blocked_correctly", "early_or_on_time"}:
        return _dimension("pass", f"alert timing verdict is {verdict}")
    return _dimension("watch", "alert timing evidence is incomplete", "alert_timing_missing")


def classify_support_noise(nightly: Dict[str, Any], active: Dict[str, Any]) -> Dict[str, str]:
    severity = _clean(active.get("support_noise_severity") or nightly.get("support_severity"))
    verdict = _clean(active.get("support_noise_verdict") or nightly.get("support_verdict"))
    score = _safe_float(active.get("support_noise_score") or nightly.get("support_noise_score"))

    sev = _severity(severity)
    if sev >= SEVERITY_LEVEL["high"] or (score is not None and score >= 5):
        return _dimension("block", f"support noise is too high: severity={severity}, score={score}", "support_noise")
    if sev == SEVERITY_LEVEL["medium"] or (score is not None and score >= 3):
        return _dimension("watch", f"support noise needs shadow/support-only handling: {verdict}", "support_noise_watch")
    if sev == SEVERITY_LEVEL["low"] or (score is not None and score <= 2):
        return _dimension("pass", "support layers are not dominating the decision")
    return _dimension("watch", "support noise evidence is incomplete", "support_noise_missing")


def classify_verification_strength(source: Dict[str, Any], city_status: Dict[str, Any]) -> Dict[str, str]:
    evidence_status = _lower(source.get("evidence_status") or city_status.get("evidence_state"))
    usable_n = _safe_int(source.get("usable_verified_sample_size")) or 0
    reliability_score = _safe_float(source.get("reliability_score"))
    reliability_bucket = _lower(source.get("reliability_bucket") or city_status.get("reliability_bucket"))
    weak_sample = _lower(source.get("weak_sample_flag")) == "true"

    if evidence_status == "verified" and usable_n >= 10 and not weak_sample and reliability_bucket in {"medium", "high"} and (reliability_score or 0.0) >= 0.60:
        return _dimension("pass", "verified sample is strong enough for promotion consideration")
    if evidence_status == "verified" and usable_n >= 5 and not weak_sample and (reliability_score is None or reliability_score >= 0.45):
        return _dimension("watch", "verified sample exists but is not strong enough for ready", "verification_strength")
    if evidence_status in {"verified", "live_support_seen"} and usable_n >= 5:
        return _dimension("watch", "verification exists but reliability is weak or limited", "verification_limited")
    return _dimension("block", "verification sample is too thin or missing", "verification_missing")


def classify_settlement_maturity(temp: Dict[str, Any], nightly: Dict[str, Any], active: Dict[str, Any]) -> Dict[str, str]:
    label = _lower(active.get("settlement_verification_label") or nightly.get("settlement_verification_label"))
    state = _lower(active.get("settlement_verification_state") or nightly.get("current_source_state"))
    resolution_mode = _lower(temp.get("resolution_mode"))

    if label in {"primary-ready", "verified_direct"} or state in {"verified_direct", "verified_finalized"}:
        return _dimension("pass", "settlement/direct truth maturity is primary-ready")
    if "noaa" in resolution_mode and _lower(temp.get("classification")) == "safe":
        return _dimension("pass", "direct observation city has safe truth classification")
    if "mismatch" in state or "mismatch" in label:
        return _dimension("block", f"settlement state is {state or label}", "settlement_mismatch")
    if label == "needs verification" or state == "needs_verification":
        return _dimension("watch", "settlement path still needs verification", "settlement_needs_verification")
    return _dimension("watch", "settlement maturity evidence is incomplete", "settlement_unknown")


def classify_backtest_maturity(backtest: Dict[str, Any], promotion: Dict[str, Any]) -> Dict[str, str]:
    guard_status = _lower(backtest.get("backtest_guard_status") or promotion.get("backtest_guard_status"))
    promotion_status = _lower(promotion.get("promotion_status"))
    global_gate = _lower(promotion.get("global_calibration_gate_status"))
    matched_n = _safe_int(backtest.get("matched_closeout_days")) or _safe_int(promotion.get("station_day_n")) or 0

    if guard_status == "support_ready" and promotion_status == "promotion_candidate":
        return _dimension("pass", "backtest evidence is eligible for controlled shadow promotion")
    if global_gate == "blocked":
        return _dimension("watch", "global backtest calibration gate is blocked", "global_backtest_gate")
    if guard_status == "watch_support":
        return _dimension("watch", "backtest is support/watch only", "backtest_watch")
    if guard_status in {"gate", "insufficient_history"}:
        return _dimension("block", f"backtest guard is {guard_status}", "backtest_gate")
    if matched_n < 8:
        return _dimension("block", "not enough matched closeout days for promotion", "backtest_history")
    return _dimension("watch", "backtest maturity evidence is incomplete", "backtest_unknown")


def _status_from_dimensions(dimensions: Dict[str, Dict[str, str]], backtest_global_blocked: bool) -> Tuple[str, List[str], List[str]]:
    level = STATUS_LEVEL["ready"]
    blockers: List[str] = []
    downgrades: List[str] = []

    severe_shadow_blockers = {"truth_alignment", "settlement_maturity"}
    for name, dimension in dimensions.items():
        status = dimension["status"]
        blocker = dimension.get("blocker") or name
        if status == "block":
            blockers.append(f"{name}:{dimension['reason']}")
            if name in severe_shadow_blockers:
                level = _cap_status(level, "shadow_only")
                downgrades.append(f"{blocker}->shadow_only")
            else:
                level = _cap_status(level, "watch")
                downgrades.append(f"{name}->watch")
        elif status == "watch":
            blockers.append(f"{name}:{dimension['reason']}")
            level = _cap_status(level, "gate")
            downgrades.append(f"{blocker}->gate")

    if backtest_global_blocked and level > STATUS_LEVEL["gate"]:
        level = _cap_status(level, "gate")
        blockers.append("global_backtest_gate:runtime calibration gate is blocked")
        downgrades.append("global_backtest_gate->gate")

    return LEVEL_STATUS[level], blockers, downgrades


def _next_status(current_status: str) -> str:
    level = STATUS_LEVEL.get(current_status, 0)
    if level >= STATUS_LEVEL["ready"]:
        return "ready"
    return LEVEL_STATUS[level + 1]


def _upgrade_requirements(current_status: str, dimensions: Dict[str, Dict[str, str]], backtest_global_blocked: bool) -> List[str]:
    requirements: List[str] = []
    target = _next_status(current_status)
    for name, dimension in dimensions.items():
        if dimension["status"] != "pass":
            requirements.append(f"{name}: {dimension['reason']}")
    if target == "ready" and backtest_global_blocked:
        requirements.append("global_backtest_gate: rerun walk-forward and unblock calibration gate before ready")
    if not requirements:
        requirements.append("hold current status and keep monitoring")
    return requirements


def evaluate_city_promotion(
    icao: str,
    *,
    evidence: Dict[str, Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    city_status = evidence.get("city_status", {}).get(icao, {})
    temp = evidence.get("temperature", {}).get(icao, {})
    nightly = evidence.get("nightly", {}).get(icao, {})
    active = evidence.get("active", {}).get(icao, {})
    source = evidence.get("source_reliability", {}).get(icao, {})
    backtest = evidence.get("backtest_dashboard", {}).get(icao, {})
    promotion = evidence.get("backtest_promotion", {}).get(icao, {})

    dimensions = {
        "truth_alignment": classify_truth_alignment(temp, nightly, active),
        "alert_timing_quality": classify_alert_timing(nightly, active),
        "support_noise": classify_support_noise(nightly, active),
        "verification_strength": classify_verification_strength(source, city_status),
        "settlement_maturity": classify_settlement_maturity(temp, nightly, active),
        "backtest_maturity": classify_backtest_maturity(backtest, promotion),
    }
    backtest_global_blocked = _lower(promotion.get("global_calibration_gate_status")) == "blocked"
    status, blockers, downgrade_triggers = _status_from_dimensions(dimensions, backtest_global_blocked)
    next_status = _next_status(status)
    requirements = _upgrade_requirements(status, dimensions, backtest_global_blocked)

    pass_count = len([dimension for dimension in dimensions.values() if dimension["status"] == "pass"])
    watch_count = len([dimension for dimension in dimensions.values() if dimension["status"] == "watch"])
    block_count = len([dimension for dimension in dimensions.values() if dimension["status"] == "block"])
    readiness_score = max(0, round((pass_count * 2 + watch_count - block_count * 2) / (len(dimensions) * 2), 3))

    return {
        "icao": icao,
        "city": _city_name(icao, evidence),
        "current_status": status,
        "next_status": next_status,
        "readiness_score": readiness_score,
        "truth_alignment": dimensions["truth_alignment"]["status"],
        "truth_alignment_reason": dimensions["truth_alignment"]["reason"],
        "alert_timing_quality": dimensions["alert_timing_quality"]["status"],
        "alert_timing_reason": dimensions["alert_timing_quality"]["reason"],
        "support_noise": dimensions["support_noise"]["status"],
        "support_noise_reason": dimensions["support_noise"]["reason"],
        "verification_strength": dimensions["verification_strength"]["status"],
        "verification_reason": dimensions["verification_strength"]["reason"],
        "settlement_maturity": dimensions["settlement_maturity"]["status"],
        "settlement_reason": dimensions["settlement_maturity"]["reason"],
        "backtest_maturity": dimensions["backtest_maturity"]["status"],
        "backtest_reason": dimensions["backtest_maturity"]["reason"],
        "blockers": "; ".join(blockers),
        "downgrade_triggers": "; ".join(downgrade_triggers),
        "required_to_upgrade": "; ".join(requirements),
        "do_not_use_for": _do_not_use_for(status),
        "source_rows_used": ",".join(sorted(name for name, index in evidence.items() if icao in index)),
    }


def _do_not_use_for(status: str) -> str:
    if status == "ready":
        return "no automatic runtime retune without separate release gate"
    if status == "gate":
        return "no full live rollout; controlled shadow/canary review only"
    if status == "watch":
        return "no hard alerts or trading expansion from this promotion layer"
    return "no live promotion, no hard alerts, no trading expansion"


def build_city_promotion_rows(repo_root: Path) -> List[Dict[str, Any]]:
    evidence = load_promotion_evidence(repo_root)
    rows = [evaluate_city_promotion(icao, evidence=evidence) for icao in _all_icaos(evidence)]
    rows.sort(key=lambda row: (STATUS_LEVEL.get(str(row.get("current_status")), 0), str(row.get("icao"))))
    return rows


def render_promotion_engine_spec() -> str:
    return "\n".join(
        [
            "# Promotion Engine Spec",
            "",
            "## Purpose",
            "",
            "The promotion engine assigns each city to `shadow_only`, `watch`, `gate`, or `ready` from evidence only.",
            "It does not change the temperature truth contract, alerts, thresholds, Telegram visibility, or settlement logic.",
            "",
            "## Ladder",
            "",
            "- `shadow_only`: evidence is missing, mismatched, or unsafe for live promotion.",
            "- `watch`: the city can be monitored, but support layers or verification are not mature enough.",
            "- `gate`: core evidence is mostly usable, but a formal release gate or downgrade trigger still blocks ready.",
            "- `ready`: all required dimensions pass; still no runtime retune without a separate release gate.",
            "",
            "## Evidence dimensions",
            "",
            "- `truth_alignment`: proxy/source/market truth alignment and temperature decision state.",
            "- `alert_timing_quality`: detection, pre-alert, pending alert, and confirmed alert timing.",
            "- `support_noise`: model/range/historical/PWS/odds support noise.",
            "- `verification_strength`: verified sample size, reliability score, and weak-sample status.",
            "- `settlement_maturity`: direct/settlement-source maturity and mismatch state.",
            "- `backtest_maturity`: backtest guard, closeout depth, and global calibration gate.",
            "",
            "## Downgrade logic",
            "",
            "- Truth or settlement mismatch can force `shadow_only`.",
            "- High/critical alert timing, support noise, verification weakness, or backtest gate caps the city at `watch`.",
            "- Watch-level dimensions cap the city at `gate`.",
            "- A blocked global calibration gate prevents `ready` even if city-level metrics improve.",
            "",
        ]
    )


def render_promotion_thresholds() -> str:
    return "\n".join(
        [
            "# Promotion Thresholds",
            "",
            "| Dimension | Pass | Watch | Block |",
            "| --- | --- | --- | --- |",
            "| Truth alignment | confirmed/aligned or safe direct truth | aligned but candidate/display-only | source divergence or broken truth |",
            "| Alert timing | low severity or confirm-on-time | medium severity or incomplete timing | high/critical severity, detection missing, or confirmed alert missing |",
            "| Support noise | severity low or score <= 2 | severity medium or score 3-4 | severity high/critical or score >= 5 |",
            "| Verification strength | verified, n >= 10, medium/high reliability, score >= 0.60 | verified, n >= 5, score >= 0.45 | thin, weak, missing, or low reliability evidence |",
            "| Settlement maturity | primary-ready, verified direct/finalized, or safe direct truth | needs verification or unknown maturity | mismatch detected |",
            "| Backtest maturity | support_ready and promotion_candidate | watch_support or global calibration gate blocked | gate, insufficient history, or too few closeouts |",
            "",
            "Support layers can explain or cap promotion, but they cannot promote a city by themselves.",
            "",
        ]
    )


def render_city_upgrade_blockers(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# City Upgrade Blockers",
        "",
        "| ICAO | City | Current | Next | Main blockers | Required to upgrade |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {current} | {next_status} | {blockers} | {required} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                current=row.get("current_status") or "",
                next_status=row.get("next_status") or "",
                blockers=row.get("blockers") or "none",
                required=row.get("required_to_upgrade") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def build_city_promotion_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    generated_at = datetime.now(timezone.utc)
    rows = build_city_promotion_rows(root)

    matrix_path = root / CITY_PROMOTION_MATRIX_PATH
    spec_path = root / PROMOTION_ENGINE_SPEC_PATH
    thresholds_path = root / PROMOTION_THRESHOLDS_PATH
    blockers_path = root / CITY_UPGRADE_BLOCKERS_PATH

    _write_csv(matrix_path, rows)
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(render_promotion_engine_spec(), encoding="utf-8")
    thresholds_path.write_text(render_promotion_thresholds(), encoding="utf-8")
    blockers_path.write_text(
        f"_Generated at {generated_at.isoformat(timespec='seconds')} UTC_\n\n"
        + render_city_upgrade_blockers(rows),
        encoding="utf-8",
    )

    return {
        "spec_path": str(spec_path),
        "matrix_path": str(matrix_path),
        "thresholds_path": str(thresholds_path),
        "blockers_path": str(blockers_path),
        "rows": rows,
    }


__all__ = [
    "build_city_promotion_outputs",
    "build_city_promotion_rows",
    "evaluate_city_promotion",
    "classify_truth_alignment",
    "classify_alert_timing",
    "classify_support_noise",
    "classify_verification_strength",
    "classify_settlement_maturity",
    "classify_backtest_maturity",
]
