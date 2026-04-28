from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: internal operator surface consolidating city readiness, truth, support, and alert timing.
"""

import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


CITY_PROMOTION_MATRIX_PATH = Path("reports/analysis/city_promotion_matrix.csv")
CITY_STATUS_MATRIX_PATH = Path("reports/analysis/city_status_matrix.csv")
ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
NIGHTLY_CASES_PATH = Path("reports/analysis/nightly_cases.csv")
SETTLEMENT_ALIGNMENT_PATH = Path("reports/analysis/settlement_alignment.csv")
SOURCE_CITY_RELIABILITY_PATH = Path("reports/analysis/source_city_reliability.csv")

OPERATOR_DASHBOARD_SPEC_PATH = Path("reports/analysis/operator_dashboard_spec.md")
OPERATOR_CITY_PANEL_PATH = Path("reports/analysis/operator_city_panel.csv")
OPERATOR_PRIORITY_QUEUE_PATH = Path("reports/analysis/operator_priority_queue.md")
SYSTEM_HEALTH_SURFACE_PATH = Path("reports/analysis/system_health_surface.md")

SEVERITY_ORDER = {
    "ok": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

RECOMMENDATION_ORDER = {
    "ready": 0,
    "monitor": 1,
    "shadow": 2,
    "gate": 3,
    "fix next": 4,
}


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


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
        icao = _clean(row.get("icao")).upper()
        if icao:
            indexed[icao] = dict(row)
    return indexed


def _severity_rank(value: Any) -> int:
    return SEVERITY_ORDER.get(_lower(value), 0)


def _highest_severity(*values: Any) -> str:
    best = "ok"
    for value in values:
        candidate = _lower(value)
        if _severity_rank(candidate) > _severity_rank(best):
            best = candidate
    return best


def _dimension_to_severity(value: Any) -> str:
    dimension = _lower(value)
    if dimension == "block":
        return "high"
    if dimension == "watch":
        return "medium"
    if dimension == "pass":
        return "ok"
    return "medium"


def _first_non_empty(*values: Any) -> str:
    for value in values:
        text = _clean(value)
        if text:
            return text
    return ""


def load_operator_dashboard_evidence(repo_root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    return {
        "promotion": _index_by_icao(_read_csv_rows(repo_root / CITY_PROMOTION_MATRIX_PATH)),
        "city_status": _index_by_icao(_read_csv_rows(repo_root / CITY_STATUS_MATRIX_PATH)),
        "active": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH)),
        "nightly": _index_by_icao(_read_csv_rows(repo_root / NIGHTLY_CASES_PATH)),
        "settlement": _index_by_icao(_read_csv_rows(repo_root / SETTLEMENT_ALIGNMENT_PATH)),
        "source_reliability": _index_by_icao(_read_csv_rows(repo_root / SOURCE_CITY_RELIABILITY_PATH)),
    }


def _all_icaos(evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> List[str]:
    icaos = set()
    for source_rows in evidence.values():
        icaos.update(source_rows.keys())
    return sorted(icaos)


def _city_name(icao: str, evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> str:
    for source_rows in evidence.values():
        city = _clean(source_rows.get(icao, {}).get("city"))
        if city:
            return city
    return icao


def _last_critical_mismatch(active: Dict[str, Any], nightly: Dict[str, Any], settlement: Dict[str, Any]) -> str:
    divergence = _first_non_empty(
        active.get("divergence_status"),
        nightly.get("divergence_status"),
        settlement.get("source_divergence_status"),
    )
    settlement_state = _first_non_empty(
        active.get("settlement_verification_state"),
        nightly.get("current_source_state"),
        settlement.get("settlement_source_status"),
    )
    severity = _first_non_empty(nightly.get("divergence_severity"))

    if divergence and divergence not in {"aligned", "not_applicable"}:
        return f"truth divergence: {divergence}"
    if "mismatch" in _lower(settlement_state):
        return f"settlement mismatch: {settlement_state}"
    if _lower(severity) == "critical":
        verdict = _first_non_empty(nightly.get("divergence_verdict"), nightly.get("final_audit_verdict"))
        return verdict or "critical divergence"
    return ""


def _main_risk(promotion: Dict[str, Any], active: Dict[str, Any], nightly: Dict[str, Any]) -> str:
    mismatch = _first_non_empty(active.get("divergence_status"), nightly.get("divergence_status"))
    if mismatch and mismatch not in {"aligned", "not_applicable"}:
        return f"truth mismatch: {mismatch}"
    if _lower(promotion.get("settlement_maturity")) == "block":
        return _first_non_empty(promotion.get("settlement_reason"), "settlement blocked")
    if _lower(promotion.get("truth_alignment")) == "watch":
        return _first_non_empty(promotion.get("truth_alignment_reason"), "truth is not final")
    if _lower(promotion.get("settlement_maturity")) == "watch":
        return _first_non_empty(promotion.get("settlement_reason"), "settlement still needs verification")
    if _lower(promotion.get("alert_timing_quality")) == "block":
        return _first_non_empty(promotion.get("alert_timing_reason"), "alert timing blocked")
    if _lower(promotion.get("support_noise")) == "block":
        return _first_non_empty(promotion.get("support_noise_reason"), "support noise too high")
    if _lower(promotion.get("verification_strength")) != "pass":
        return _first_non_empty(promotion.get("verification_reason"), "verification still limited")
    if _lower(promotion.get("backtest_maturity")) != "pass":
        return _first_non_empty(promotion.get("backtest_reason"), "backtest gate still active")
    return "no critical risk"


def _recommendation(
    promotion: Dict[str, Any],
    active: Dict[str, Any],
    nightly: Dict[str, Any],
    settlement: Dict[str, Any],
) -> str:
    status = _lower(promotion.get("current_status"))
    truth = _lower(promotion.get("truth_alignment"))
    settlement_dim = _lower(promotion.get("settlement_maturity"))
    alert = _lower(promotion.get("alert_timing_quality"))
    support = _lower(promotion.get("support_noise"))
    active_next = _lower(active.get("operator_next_action"))
    mismatch = _last_critical_mismatch(active, nightly, settlement)

    if status == "ready" and not mismatch:
        return "ready"
    if active_next in {"fix_alert_timing", "fix next"}:
        return "fix next"
    if active_next == "keep_gated":
        return "gate"
    if mismatch or truth == "block" or settlement_dim == "block":
        return "gate"
    if alert == "block" and truth != "block" and settlement_dim != "block":
        if truth == "pass" and settlement_dim == "pass":
            return "fix next"
        return "gate"
    if truth == "watch" or settlement_dim == "watch":
        return "gate"
    if status == "shadow_only" or support == "block":
        return "shadow"
    return "monitor"


def _operator_severity(
    promotion: Dict[str, Any],
    active: Dict[str, Any],
    nightly: Dict[str, Any],
    settlement: Dict[str, Any],
) -> str:
    if _last_critical_mismatch(active, nightly, settlement):
        return "critical"
    if _lower(promotion.get("alert_timing_quality")) == "block":
        return "high"
    if _lower(promotion.get("support_noise")) == "block":
        return "high"
    return _highest_severity(
        nightly.get("overall_severity"),
        active.get("alert_timing_severity"),
        active.get("support_noise_severity"),
        _dimension_to_severity(promotion.get("truth_alignment")),
        _dimension_to_severity(promotion.get("settlement_maturity")),
        _dimension_to_severity(promotion.get("verification_strength")),
        _dimension_to_severity(promotion.get("backtest_maturity")),
    )


def _support_maturity(active: Dict[str, Any], nightly: Dict[str, Any], promotion: Dict[str, Any]) -> str:
    label = _first_non_empty(active.get("support_maturity_label"), nightly.get("support_maturity_label"))
    noise = _lower(promotion.get("support_noise"))
    if label:
        return label
    if noise == "pass":
        return "support-clean"
    if noise == "watch":
        return "support-only"
    if noise == "block":
        return "noisy-support"
    return "unknown"


def build_operator_city_panel_rows(repo_root: Path) -> List[Dict[str, Any]]:
    evidence = load_operator_dashboard_evidence(repo_root)
    rows: List[Dict[str, Any]] = []

    for icao in _all_icaos(evidence):
        promotion = evidence["promotion"].get(icao, {})
        active = evidence["active"].get(icao, {})
        nightly = evidence["nightly"].get(icao, {})
        settlement = evidence["settlement"].get(icao, {})
        city_status = evidence["city_status"].get(icao, {})
        source = evidence["source_reliability"].get(icao, {})

        recommendation = _recommendation(promotion, active, nightly, settlement)
        severity = _operator_severity(promotion, active, nightly, settlement)
        current_status = _first_non_empty(promotion.get("current_status"), city_status.get("actionability"), "watch")
        truth_state = _first_non_empty(
            active.get("current_truth_status"),
            nightly.get("current_truth_status"),
            settlement.get("truth_status"),
            promotion.get("truth_alignment"),
        )
        settlement_state = _first_non_empty(
            active.get("settlement_verification_state"),
            nightly.get("current_source_state"),
            settlement.get("settlement_source_status"),
            promotion.get("settlement_maturity"),
        )
        alert_timing_grade = _first_non_empty(
            active.get("alert_timing_severity"),
            nightly.get("alert_timing_severity"),
            promotion.get("alert_timing_quality"),
        )
        readiness_label = _first_non_empty(promotion.get("current_status"), active.get("trading_status"))
        main_risk = _main_risk(promotion, active, nightly)

        rows.append(
            {
                "icao": icao,
                "city": _city_name(icao, evidence),
                "current_status": current_status,
                "truth_state": truth_state,
                "settlement_state": settlement_state,
                "truth_alignment": _first_non_empty(promotion.get("truth_alignment"), "unknown"),
                "support_maturity": _support_maturity(active, nightly, promotion),
                "support_noise": _first_non_empty(promotion.get("support_noise"), active.get("support_noise_severity"), "unknown"),
                "alert_timing_grade": alert_timing_grade,
                "readiness_label": readiness_label,
                "readiness_score": _clean(promotion.get("readiness_score")),
                "severity": severity,
                "recommendation": recommendation,
                "main_risk": main_risk,
                "last_critical_mismatch": _last_critical_mismatch(active, nightly, settlement),
                "operator_next_action": _first_non_empty(
                    active.get("operator_next_action"),
                    recommendation,
                ),
                "trade_use": _trade_use_label(current_status, recommendation),
                "do_not_use_for": _first_non_empty(promotion.get("do_not_use_for")),
                "source_rows_used": _first_non_empty(promotion.get("source_rows_used"), source.get("evidence_status")),
            }
        )

    rows.sort(
        key=lambda row: (
            -SEVERITY_ORDER.get(_lower(row.get("severity")), 0),
            -RECOMMENDATION_ORDER.get(_lower(row.get("recommendation")), 0),
            str(row.get("icao") or ""),
        )
    )
    return rows


def _trade_use_label(current_status: str, recommendation: str) -> str:
    status = _lower(current_status)
    rec = _lower(recommendation)
    if rec == "ready" and status == "ready":
        return "possible_trade_use"
    if status == "gate" and rec in {"monitor", "ready"}:
        return "controlled_gate_only"
    if rec in {"gate", "shadow", "fix next"}:
        return "too_early"
    return "watch_only"


def render_operator_dashboard_spec() -> str:
    return "\n".join(
        [
            "# Operator Dashboard Spec",
            "",
            "## Purpose",
            "",
            "This is an internal operator surface, not a public Telegram card.",
            "It consolidates city readiness, truth alignment, support noise, alert timing, and last critical mismatch in one place.",
            "",
            "## Inputs",
            "",
            "- `city_promotion_matrix.csv` for readiness and upgrade blockers.",
            "- `active_trading_truth_alignment.csv` for active city truth, timing, and support details.",
            "- `nightly_cases.csv` for audit severity and last mismatch context.",
            "- `settlement_alignment.csv` for proxy vs settlement-source alignment.",
            "- `city_status_matrix.csv` and `source_city_reliability.csv` for maturity context.",
            "",
            "## Recommendation labels",
            "",
            "- `ready`: evidence passes, no critical mismatch is visible.",
            "- `monitor`: usable for observation, but not automatic promotion.",
            "- `shadow`: support layers are too noisy or the city is shadow-only.",
            "- `gate`: truth or settlement mismatch blocks escalation.",
            "- `fix next`: alert timing is the primary operational blocker.",
            "",
            "Truth and settlement fields are never promoted by support evidence.",
            "",
        ]
    )


def render_operator_priority_queue(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Operator Priority Queue",
        "",
        "| Priority | ICAO | City | Severity | Recommendation | Main risk | Next action |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for index, row in enumerate(rows, start=1):
        if _lower(row.get("recommendation")) == "ready":
            continue
        lines.append(
            "| {idx} | {icao} | {city} | {severity} | {recommendation} | {risk} | {action} |".format(
                idx=index,
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                severity=row.get("severity") or "",
                recommendation=row.get("recommendation") or "",
                risk=row.get("main_risk") or "",
                action=row.get("operator_next_action") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_system_health_surface(rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    status_counts = Counter(_clean(row.get("current_status")) for row in rows)
    recommendation_counts = Counter(_clean(row.get("recommendation")) for row in rows)
    severity_counts = Counter(_clean(row.get("severity")) for row in rows)
    critical_rows = [row for row in rows if _lower(row.get("severity")) == "critical"]
    fix_next_rows = [row for row in rows if _lower(row.get("recommendation")) == "fix next"]
    ready_rows = [row for row in rows if _lower(row.get("recommendation")) == "ready"]

    verdict = "OK"
    if critical_rows:
        verdict = "GATED"
    elif fix_next_rows:
        verdict = "NEEDS_TIMING_FIX"

    lines = [
        "# System Health Surface",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        f"- Operator verdict: **{verdict}**.",
        f"- Cities covered: `{len(rows)}`.",
        f"- Ready recommendations: `{len(ready_rows)}`.",
        f"- Critical rows: `{len(critical_rows)}`.",
        f"- Fix-next rows: `{len(fix_next_rows)}`.",
        "",
        "## Status Counts",
        "",
    ]
    for key, count in sorted(status_counts.items()):
        lines.append(f"- `{key or 'unknown'}`: `{count}`")

    lines.extend(["", "## Recommendation Counts", ""])
    for key, count in sorted(recommendation_counts.items()):
        lines.append(f"- `{key or 'unknown'}`: `{count}`")

    lines.extend(["", "## Severity Counts", ""])
    for key, count in sorted(severity_counts.items(), key=lambda item: SEVERITY_ORDER.get(item[0], 0), reverse=True):
        lines.append(f"- `{key or 'unknown'}`: `{count}`")

    lines.extend(["", "## Top Risks", ""])
    for row in rows[:5]:
        lines.append(
            "- `{icao}` {city}: {recommendation} / {severity} - {risk}".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                recommendation=row.get("recommendation") or "",
                severity=row.get("severity") or "",
                risk=row.get("main_risk") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def build_operator_dashboard_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    rows = build_operator_city_panel_rows(root)

    spec_path = root / OPERATOR_DASHBOARD_SPEC_PATH
    panel_path = root / OPERATOR_CITY_PANEL_PATH
    queue_path = root / OPERATOR_PRIORITY_QUEUE_PATH
    health_path = root / SYSTEM_HEALTH_SURFACE_PATH

    _write_csv(panel_path, rows)
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(render_operator_dashboard_spec(), encoding="utf-8")
    queue_path.write_text(
        f"_Generated at {generated_at.isoformat(timespec='seconds')} UTC_\n\n"
        + render_operator_priority_queue(rows),
        encoding="utf-8",
    )
    health_path.write_text(render_system_health_surface(rows, generated_at), encoding="utf-8")

    return {
        "spec_path": str(spec_path),
        "panel_path": str(panel_path),
        "queue_path": str(queue_path),
        "health_path": str(health_path),
        "rows": rows,
    }


__all__ = [
    "build_operator_dashboard_outputs",
    "build_operator_city_panel_rows",
    "render_operator_dashboard_spec",
    "render_operator_priority_queue",
    "render_system_health_surface",
]
