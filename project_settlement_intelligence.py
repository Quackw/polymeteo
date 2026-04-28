from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: city-specific settlement intelligence and mismatch registry.
"""

import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


SETTLEMENT_ALIGNMENT_PATH = Path("reports/analysis/settlement_alignment.csv")
NIGHTLY_CASES_PATH = Path("reports/analysis/nightly_cases.csv")
SOURCE_CITY_RELIABILITY_PATH = Path("reports/analysis/source_city_reliability.csv")
CITY_PROMOTION_MATRIX_PATH = Path("reports/analysis/city_promotion_matrix.csv")
OPERATOR_CITY_PANEL_PATH = Path("reports/analysis/operator_city_panel.csv")
TEMPERATURE_REGRESSION_AUDIT_PATH = Path("reports/analysis/temperature_regression_audit.csv")
SOURCE_CLOSEOUT_AUDIT_SUMMARY_PATH = Path("reports/analysis/source_closeout_audit_summary.csv")
BACKTEST_CITY_DASHBOARD_PATH = Path("reports/analysis/backtest_city_dashboard.csv")

SETTLEMENT_INTELLIGENCE_MAP_PATH = Path("reports/analysis/settlement_intelligence_map.md")
CITY_SETTLEMENT_PROFILE_PATH = Path("reports/analysis/city_settlement_profile.csv")
MISMATCH_REGISTRY_V2_PATH = Path("reports/analysis/mismatch_registry_v2.md")
SETTLEMENT_RISK_BUCKETS_PATH = Path("reports/analysis/settlement_risk_buckets.md")

SEVERITY_ORDER = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

PROFILE_ORDER = {
    "mismatch-prone city": 0,
    "verification-weak city": 1,
    "open-day support city": 2,
    "stable settlement city": 3,
}


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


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
    return int(round(number))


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


def _first_non_empty(*values: Any) -> str:
    for value in values:
        text = _clean(value)
        if text:
            return text
    return ""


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


def load_settlement_intelligence_evidence(repo_root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    return {
        "settlement": _index_by_icao(_read_csv_rows(repo_root / SETTLEMENT_ALIGNMENT_PATH)),
        "nightly": _index_by_icao(_read_csv_rows(repo_root / NIGHTLY_CASES_PATH)),
        "source_reliability": _index_by_icao(_read_csv_rows(repo_root / SOURCE_CITY_RELIABILITY_PATH)),
        "promotion": _index_by_icao(_read_csv_rows(repo_root / CITY_PROMOTION_MATRIX_PATH)),
        "operator": _index_by_icao(_read_csv_rows(repo_root / OPERATOR_CITY_PANEL_PATH)),
        "temperature": _index_by_icao(_read_csv_rows(repo_root / TEMPERATURE_REGRESSION_AUDIT_PATH)),
        "closeout": _index_by_icao(_read_csv_rows(repo_root / SOURCE_CLOSEOUT_AUDIT_SUMMARY_PATH)),
        "backtest": _index_by_icao(_read_csv_rows(repo_root / BACKTEST_CITY_DASHBOARD_PATH)),
    }


def classify_direct_verification_maturity(
    settlement: Dict[str, Any],
    nightly: Dict[str, Any],
    source: Dict[str, Any],
    promotion: Dict[str, Any],
) -> str:
    resolution_mode = _lower(settlement.get("resolution_mode"))
    settlement_state = _lower(
        _first_non_empty(
            nightly.get("current_source_state"),
            settlement.get("settlement_source_status"),
            promotion.get("settlement_maturity"),
        )
    )
    evidence_status = _lower(source.get("evidence_status"))
    usable_n = _safe_int(source.get("usable_verified_sample_size")) or 0
    reliability_bucket = _lower(source.get("reliability_bucket"))
    reliability_score = _safe_float(source.get("reliability_score")) or 0.0

    if resolution_mode and resolution_mode != "wu_daily_history_finalized":
        return "direct-primary-ready"
    if settlement_state in {"verified_direct", "verified_finalized"}:
        return "direct-primary-ready"
    if evidence_status == "verified" and usable_n >= 10 and reliability_bucket in {"medium", "high"} and reliability_score >= 0.60:
        return "verified-history"
    if evidence_status == "verified" and usable_n >= 5:
        return "limited-history"
    return "weak-or-missing"


def classify_wu_settlement_reliance(settlement: Dict[str, Any], source: Dict[str, Any], temperature: Dict[str, Any]) -> str:
    resolution_mode = _lower(_first_non_empty(settlement.get("resolution_mode"), temperature.get("resolution_mode")))
    settlement_source = _lower(settlement.get("settlement_source_source"))
    wu_support_rate = _safe_float(source.get("wu_support_rate"))

    if resolution_mode == "wu_daily_history_finalized" or "wu" in settlement_source:
        return "high"
    if wu_support_rate is not None and wu_support_rate >= 0.75:
        return "medium"
    return "low"


def classify_mismatch_frequency(
    settlement: Dict[str, Any],
    nightly: Dict[str, Any],
    temperature: Dict[str, Any],
    source: Dict[str, Any],
    operator: Dict[str, Any],
) -> str:
    divergence = _lower(
        _first_non_empty(
            settlement.get("source_divergence_status"),
            nightly.get("divergence_status"),
            temperature.get("source_divergence_status"),
        )
    )
    last_mismatch = _lower(operator.get("last_critical_mismatch"))
    false_upside_rate = _safe_float(source.get("false_upside_after_closeout_rate")) or 0.0
    resolution_mode = _lower(_first_non_empty(settlement.get("resolution_mode"), temperature.get("resolution_mode")))
    settlement_source = _lower(settlement.get("settlement_source_source"))
    settlement_reliant = resolution_mode == "wu_daily_history_finalized" or "wu" in settlement_source

    if divergence and divergence not in {"aligned", "not_applicable"}:
        return "active_mismatch"
    if last_mismatch:
        return "active_mismatch"
    if settlement_reliant and false_upside_rate >= 0.10:
        return "recurrent_risk"
    if settlement_reliant and false_upside_rate > 0:
        return "occasional_risk"
    return "none_seen"


def classify_conflict_severity(
    settlement: Dict[str, Any],
    nightly: Dict[str, Any],
    promotion: Dict[str, Any],
    operator: Dict[str, Any],
    mismatch_frequency: str,
) -> str:
    divergence_severity = _lower(nightly.get("divergence_severity"))
    operator_severity = _lower(operator.get("severity"))

    if mismatch_frequency == "active_mismatch" or divergence_severity == "critical" or operator_severity == "critical":
        return "critical"
    if _lower(promotion.get("settlement_maturity")) == "block":
        return "critical"
    if mismatch_frequency == "recurrent_risk":
        return "high"
    if _lower(settlement.get("truth_status")) in {"pending_confirmation", "display_only"}:
        return "medium"
    if _lower(promotion.get("settlement_maturity")) == "watch":
        return "medium"
    return "low"


def classify_settlement_profile(
    *,
    direct_maturity: str,
    wu_reliance: str,
    mismatch_frequency: str,
    conflict_severity: str,
    settlement: Dict[str, Any],
    promotion: Dict[str, Any],
) -> str:
    settlement_finalized = _lower(settlement.get("settlement_source_finalized")) == "true"
    settlement_status = _lower(settlement.get("settlement_source_status"))

    if mismatch_frequency in {"active_mismatch", "recurrent_risk"} or conflict_severity in {"critical", "high"}:
        return "mismatch-prone city"
    if direct_maturity == "weak-or-missing" or _lower(promotion.get("verification_strength")) == "block":
        return "verification-weak city"
    if wu_reliance == "high" and (not settlement_finalized or settlement_status == "wu_source_open_day"):
        return "open-day support city"
    if direct_maturity in {"direct-primary-ready", "verified-history"} and conflict_severity == "low":
        return "stable settlement city"
    return "verification-weak city"


def _next_action(profile: str, conflict_severity: str, mismatch_frequency: str, promotion: Dict[str, Any]) -> str:
    if profile == "mismatch-prone city":
        if mismatch_frequency == "active_mismatch":
            return "gate market use and close live-vs-settlement discrepancy"
        return "keep gated until repeated finalized closeouts clear mismatch risk"
    if profile == "open-day support city":
        return "use settlement source as open-day support only; wait finalized closeout"
    if profile == "verification-weak city":
        return "collect finalized closeouts and strengthen city-specific verification"
    if profile == "stable settlement city":
        if _lower(promotion.get("backtest_maturity")) != "pass":
            return "monitor; do not expand until backtest gate clears"
        return "monitor stable behavior"
    return f"monitor settlement risk: {conflict_severity}"


def _do_not_promote_reason(profile: str, conflict_severity: str, mismatch_frequency: str) -> str:
    if profile == "stable settlement city":
        return ""
    if profile == "mismatch-prone city":
        return f"{mismatch_frequency} / {conflict_severity} conflict"
    if profile == "open-day support city":
        return "open-day settlement support is not finalized truth"
    return "verification is too weak for confident settlement behavior"


def evaluate_city_settlement_profile(
    icao: str,
    *,
    evidence: Dict[str, Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    settlement = evidence.get("settlement", {}).get(icao, {})
    nightly = evidence.get("nightly", {}).get(icao, {})
    source = evidence.get("source_reliability", {}).get(icao, {})
    promotion = evidence.get("promotion", {}).get(icao, {})
    operator = evidence.get("operator", {}).get(icao, {})
    temperature = evidence.get("temperature", {}).get(icao, {})
    closeout = evidence.get("closeout", {}).get(icao, {})
    backtest = evidence.get("backtest", {}).get(icao, {})

    direct_maturity = classify_direct_verification_maturity(settlement, nightly, source, promotion)
    wu_reliance = classify_wu_settlement_reliance(settlement, source, temperature)
    mismatch_frequency = classify_mismatch_frequency(settlement, nightly, temperature, source, operator)
    conflict_severity = classify_conflict_severity(settlement, nightly, promotion, operator, mismatch_frequency)
    profile = classify_settlement_profile(
        direct_maturity=direct_maturity,
        wu_reliance=wu_reliance,
        mismatch_frequency=mismatch_frequency,
        conflict_severity=conflict_severity,
        settlement=settlement,
        promotion=promotion,
    )

    divergence_status = _first_non_empty(
        settlement.get("source_divergence_status"),
        nightly.get("divergence_status"),
        temperature.get("source_divergence_status"),
        "unknown",
    )
    settlement_state = _first_non_empty(
        nightly.get("current_source_state"),
        settlement.get("settlement_source_status"),
        promotion.get("settlement_maturity"),
        "unknown",
    )
    truth_status = _first_non_empty(
        nightly.get("current_truth_status"),
        settlement.get("truth_status"),
        operator.get("truth_state"),
        "unknown",
    )

    return {
        "icao": icao,
        "city": _city_name(icao, evidence),
        "settlement_profile": profile,
        "direct_verification_maturity": direct_maturity,
        "wu_settlement_reliance": wu_reliance,
        "mismatch_frequency": mismatch_frequency,
        "conflict_severity": conflict_severity,
        "truth_status": truth_status,
        "settlement_state": settlement_state,
        "divergence_status": divergence_status,
        "proxy_max_c": _first_non_empty(settlement.get("proxy_max_c"), nightly.get("proxy_max_c"), temperature.get("proxy_max_c")),
        "market_reference_max_c": _first_non_empty(settlement.get("market_reference_max_c"), nightly.get("market_reference_max_c")),
        "settlement_source_max_c": _first_non_empty(settlement.get("settlement_source_max_c"), nightly.get("settlement_source_max_c"), temperature.get("settlement_source_max_c")),
        "settlement_source_finalized": _first_non_empty(settlement.get("settlement_source_finalized"), "unknown"),
        "false_upside_after_closeout_rate": _first_non_empty(source.get("false_upside_after_closeout_rate"), "unknown"),
        "usable_verified_sample_size": _first_non_empty(source.get("usable_verified_sample_size"), closeout.get("finalized_count"), "0"),
        "reliability_bucket": _first_non_empty(source.get("reliability_bucket"), "unknown"),
        "matched_closeout_days": _first_non_empty(backtest.get("matched_closeout_days"), closeout.get("finalized_count"), "0"),
        "last_critical_mismatch": _first_non_empty(operator.get("last_critical_mismatch")),
        "next_action": _next_action(profile, conflict_severity, mismatch_frequency, promotion),
        "do_not_promote_reason": _do_not_promote_reason(profile, conflict_severity, mismatch_frequency),
        "source_rows_used": ",".join(sorted(name for name, rows in evidence.items() if icao in rows)),
    }


def build_city_settlement_profile_rows(repo_root: Path) -> List[Dict[str, Any]]:
    evidence = load_settlement_intelligence_evidence(repo_root)
    rows = [evaluate_city_settlement_profile(icao, evidence=evidence) for icao in _all_icaos(evidence)]
    rows.sort(
        key=lambda row: (
            PROFILE_ORDER.get(str(row.get("settlement_profile")), 99),
            -SEVERITY_ORDER.get(_lower(row.get("conflict_severity")), 0),
            str(row.get("icao") or ""),
        )
    )
    return rows


def render_settlement_intelligence_map(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Settlement Intelligence Map",
        "",
        "This is a city-specific settlement behavior layer. It does not change live truth, alerts, or market confirmation.",
        "",
        "| ICAO | City | Profile | Mismatch | Severity | Settlement state | Next action |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {profile} | {mismatch} | {severity} | {state} | {action} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                profile=row.get("settlement_profile") or "",
                mismatch=row.get("mismatch_frequency") or "",
                severity=row.get("conflict_severity") or "",
                state=row.get("settlement_state") or "",
                action=row.get("next_action") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_mismatch_registry_v2(rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    mismatch_rows = [
        row
        for row in rows
        if row.get("settlement_profile") == "mismatch-prone city"
        or row.get("mismatch_frequency") in {"active_mismatch", "recurrent_risk", "occasional_risk"}
    ]
    lines = [
        "# Mismatch Registry V2",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "| ICAO | City | Frequency | Severity | Proxy | Market reference | Settlement source | Reason | Next action |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in mismatch_rows:
        reason = row.get("last_critical_mismatch") or row.get("do_not_promote_reason") or row.get("divergence_status")
        lines.append(
            "| {icao} | {city} | {frequency} | {severity} | {proxy} | {market} | {settlement} | {reason} | {action} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                frequency=row.get("mismatch_frequency") or "",
                severity=row.get("conflict_severity") or "",
                proxy=row.get("proxy_max_c") or "",
                market=row.get("market_reference_max_c") or "",
                settlement=row.get("settlement_source_max_c") or "",
                reason=reason,
                action=row.get("next_action") or "",
            )
        )
    if not mismatch_rows:
        lines.append("| - | - | none_seen | low | - | - | - | no active mismatch | monitor |")
    lines.append("")
    return "\n".join(lines)


def render_settlement_risk_buckets(rows: Sequence[Dict[str, Any]]) -> str:
    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        buckets[str(row.get("settlement_profile") or "unknown")].append(dict(row))

    counts = Counter(str(row.get("settlement_profile") or "unknown") for row in rows)
    lines = [
        "# Settlement Risk Buckets",
        "",
        "## Counts",
        "",
    ]
    for profile in PROFILE_ORDER:
        lines.append(f"- `{profile}`: `{counts.get(profile, 0)}`")
    for profile in sorted(counts):
        if profile not in PROFILE_ORDER:
            lines.append(f"- `{profile}`: `{counts[profile]}`")

    lines.append("")
    for profile in PROFILE_ORDER:
        profile_rows = buckets.get(profile, [])
        lines.extend([f"## {profile}", ""])
        if not profile_rows:
            lines.append("- none")
            lines.append("")
            continue
        for row in profile_rows:
            lines.append(
                "- `{icao}` {city}: {severity}, {mismatch}; {action}".format(
                    icao=row.get("icao") or "",
                    city=row.get("city") or "",
                    severity=row.get("conflict_severity") or "",
                    mismatch=row.get("mismatch_frequency") or "",
                    action=row.get("next_action") or "",
                )
            )
        lines.append("")
    return "\n".join(lines)


def build_settlement_intelligence_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    rows = build_city_settlement_profile_rows(root)

    profile_path = root / CITY_SETTLEMENT_PROFILE_PATH
    map_path = root / SETTLEMENT_INTELLIGENCE_MAP_PATH
    registry_path = root / MISMATCH_REGISTRY_V2_PATH
    buckets_path = root / SETTLEMENT_RISK_BUCKETS_PATH

    _write_csv(profile_path, rows)
    map_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.write_text(
        f"_Generated at {generated_at.isoformat(timespec='seconds')} UTC_\n\n"
        + render_settlement_intelligence_map(rows),
        encoding="utf-8",
    )
    registry_path.write_text(render_mismatch_registry_v2(rows, generated_at), encoding="utf-8")
    buckets_path.write_text(render_settlement_risk_buckets(rows), encoding="utf-8")

    return {
        "map_path": str(map_path),
        "profile_csv_path": str(profile_path),
        "registry_path": str(registry_path),
        "risk_buckets_path": str(buckets_path),
        "rows": rows,
    }


__all__ = [
    "build_settlement_intelligence_outputs",
    "build_city_settlement_profile_rows",
    "evaluate_city_settlement_profile",
    "classify_direct_verification_maturity",
    "classify_wu_settlement_reliance",
    "classify_mismatch_frequency",
    "classify_conflict_severity",
    "classify_settlement_profile",
]
