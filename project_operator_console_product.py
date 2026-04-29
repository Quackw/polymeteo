from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: compact operator product layer for daily console summary, edge ranking, trend changes, repair queue, and why-not-trade reasons.
"""

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


TRADING_CONSOLE_CITY_MATRIX_PATH = Path("reports/analysis/trading_console_city_matrix.csv")
OPERATOR_CITY_PANEL_PATH = Path("reports/analysis/operator_city_panel.csv")
ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
CITY_SETTLEMENT_PROFILE_PATH = Path("reports/analysis/city_settlement_profile.csv")

OPERATOR_CONSOLE_DAILY_SUMMARY_PATH = Path("reports/analysis/operator_console_daily_summary.md")
CITY_EDGE_RANKING_PATH = Path("reports/analysis/city_edge_ranking.csv")
TREND_CHANGE_LOG_PATH = Path("reports/analysis/trend_change_log.md")
REPAIR_QUEUE_PATH = Path("reports/analysis/repair_queue.md")
WHY_NOT_TRADE_REASONS_PATH = Path("reports/analysis/why_not_trade_reasons.csv")
OPERATOR_CONSOLE_STATE_PATH = Path("runtime/operator_console_state.json")

ACTION_RANK = {
    "do_not_touch": 0,
    "blocked": 1,
    "shadow_only": 2,
    "fix_next": 3,
    "watch_only": 4,
    "controlled_gate": 5,
    "trade_candidate": 6,
}

EDGE_BUCKET_RANK = {
    "do not trade": 0,
    "low confidence": 1,
    "watch": 2,
    "high potential": 3,
}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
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


def load_operator_console_evidence(repo_root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    return {
        "console": _index_by_icao(_read_csv_rows(repo_root / TRADING_CONSOLE_CITY_MATRIX_PATH)),
        "operator": _index_by_icao(_read_csv_rows(repo_root / OPERATOR_CITY_PANEL_PATH)),
        "active": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH)),
        "settlement": _index_by_icao(_read_csv_rows(repo_root / CITY_SETTLEMENT_PROFILE_PATH)),
    }


def _all_icaos(evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> List[str]:
    icaos = set()
    for rows in evidence.values():
        icaos.update(rows.keys())
    return sorted(icaos)


def _city_name(icao: str, evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> str:
    for rows in evidence.values():
        city = _clean(rows.get(icao, {}).get("city"))
        if city:
            return city
    return icao


def classify_why_not_trade(console: Dict[str, Any], operator: Dict[str, Any], active: Dict[str, Any], settlement: Dict[str, Any]) -> Tuple[str, str, str]:
    actionability = _lower(console.get("trading_actionability"))
    if actionability == "trade_candidate":
        return "none", "trade candidate behind external release gate", ""

    truth_alignment = _lower(console.get("truth_alignment") or operator.get("truth_alignment"))
    truth_state = _lower(console.get("truth_state") or operator.get("truth_state") or active.get("current_truth_status"))
    settlement_profile = _lower(console.get("settlement_risk") or settlement.get("settlement_profile"))
    settlement_state = _lower(active.get("settlement_verification_state") or operator.get("settlement_state"))
    support_noise = _lower(console.get("support_noise") or operator.get("support_noise"))
    alert_timing = _lower(console.get("last_alert_timing_quality") or active.get("alert_timing_severity"))
    policy_gate = _lower(console.get("policy_gate_status") or active.get("policy_gate_status"))
    preview_status = _lower(console.get("preview_status") or active.get("preview_status"))
    mismatch = _lower(operator.get("last_critical_mismatch") or settlement.get("mismatch_frequency"))
    recommendation = _lower(console.get("operator_surface_recommendation") or operator.get("recommendation"))

    secondary: List[str] = []
    if policy_gate and policy_gate != "unknown":
        secondary.append(f"policy={policy_gate}")
    if alert_timing in {"high", "medium"}:
        secondary.append(f"alert_timing={alert_timing}")
    if support_noise in {"block", "watch"}:
        secondary.append(f"support={support_noise}")
    if settlement_profile:
        secondary.append(f"settlement={settlement_profile}")

    if "mismatch" in mismatch or truth_alignment == "block":
        return "truth mismatch", _first_non_empty(operator.get("last_critical_mismatch"), console.get("main_risk"), "truth mismatch"), "; ".join(secondary)
    if truth_state == "display_only" or truth_alignment == "watch":
        return "display_only", "truth is display-only / not market-confirmed", "; ".join(secondary)
    if "open-day support" in settlement_profile or settlement_state == "needs_verification":
        return "settlement not final", "settlement source is support/open-day only", "; ".join(secondary)
    if "shadow" in policy_gate or preview_status == "blocked" or _lower(console.get("trading_status")) == "shadow_only":
        if recommendation == "fix next" or "fix" in _lower(console.get("operator_recommendation")):
            return "alert timing", "truth is usable, but alert/pre-alert timing needs repair before broader use", "; ".join(secondary)
        return "policy gate", "preview/trading policy gate is still closed", "; ".join(secondary)
    if alert_timing == "high" or recommendation == "fix next":
        return "alert timing", "alert timing or confirmed-alert path is not strong enough", "; ".join(secondary)
    if support_noise == "block":
        return "support noise", "support layers are too noisy for action", "; ".join(secondary)
    return "not enough evidence", _first_non_empty(console.get("main_risk"), "evidence is not mature enough for trade action"), "; ".join(secondary)


def classify_edge_bucket(console: Dict[str, Any], reason_code: str) -> str:
    actionability = _lower(console.get("trading_actionability"))
    edge = _safe_float(console.get("edge_score")) or 0.0
    truth_alignment = _lower(console.get("truth_alignment"))

    if actionability == "do_not_touch" or reason_code == "truth mismatch":
        return "do not trade"
    if actionability == "blocked" or truth_alignment in {"block", "watch"}:
        return "low confidence"
    if actionability in {"trade_candidate", "controlled_gate"}:
        return "high potential"
    if actionability == "watch_only" and edge >= 55:
        return "high potential"
    if actionability == "watch_only" or edge >= 35:
        return "watch"
    return "low confidence"


def operator_status_confidence(console: Dict[str, Any], operator: Dict[str, Any], settlement: Dict[str, Any], reason_code: str) -> Tuple[int, str, str]:
    source_count = len([part for part in _clean(console.get("source_rows_used")).split(",") if part])
    score = 35
    if source_count >= 6:
        score += 20
    elif source_count >= 3:
        score += 10
    if _lower(console.get("truth_alignment")) in {"pass", "block"}:
        score += 12
    if _lower(settlement.get("settlement_profile")) in {"stable settlement city", "mismatch-prone city", "open-day support city"}:
        score += 10
    if _lower(operator.get("severity")) == "critical" or reason_code == "truth mismatch":
        score += 10
    if _lower(console.get("policy_gate_status")) in {"unknown", ""}:
        score -= 8
    if _lower(console.get("trading_status")) in {"unknown", ""}:
        score -= 5
    score = max(0, min(score, 100))

    if score >= 75:
        bucket = "high"
    elif score >= 55:
        bucket = "medium"
    else:
        bucket = "limited"

    decision_risk = "high" if reason_code in {"truth mismatch", "display_only", "settlement not final"} else "medium"
    if bucket == "high" and reason_code in {"policy gate", "alert timing", "none"}:
        decision_risk = "controlled"

    return score, bucket, decision_risk


def build_city_edge_ranking_rows(repo_root: Path) -> List[Dict[str, Any]]:
    evidence = load_operator_console_evidence(repo_root)
    rows: List[Dict[str, Any]] = []
    for icao in _all_icaos(evidence):
        console = evidence["console"].get(icao, {})
        operator = evidence["operator"].get(icao, {})
        active = evidence["active"].get(icao, {})
        settlement = evidence["settlement"].get(icao, {})
        reason_code, compact_reason, secondary = classify_why_not_trade(console, operator, active, settlement)
        edge_bucket = classify_edge_bucket(console, reason_code)
        status_confidence, status_confidence_bucket, decision_risk = operator_status_confidence(console, operator, settlement, reason_code)
        edge_score = _safe_float(console.get("edge_score")) or 0.0
        rows.append(
            {
                "rank": 0,
                "icao": icao,
                "city": _city_name(icao, evidence),
                "edge_bucket": edge_bucket,
                "operational_edge_score": edge_score,
                "operator_status_confidence": status_confidence,
                "operator_status_confidence_bucket": status_confidence_bucket,
                "decision_risk": decision_risk,
                "trading_actionability": _first_non_empty(console.get("trading_actionability"), "unknown"),
                "console_bucket": _first_non_empty(console.get("console_bucket"), "unknown"),
                "why_not_trade_code": reason_code,
                "compact_reason": compact_reason,
                "secondary_blockers": secondary,
                "city_status": _first_non_empty(console.get("city_status"), operator.get("current_status"), "unknown"),
                "truth_alignment": _first_non_empty(console.get("truth_alignment"), operator.get("truth_alignment"), "unknown"),
                "truth_state": _first_non_empty(console.get("truth_state"), operator.get("truth_state"), "unknown"),
                "settlement_risk": _first_non_empty(console.get("settlement_risk"), settlement.get("settlement_profile"), "unknown"),
                "alert_timing": _first_non_empty(console.get("last_alert_timing_quality"), active.get("alert_timing_severity"), "unknown"),
                "support_noise": _first_non_empty(console.get("support_noise"), operator.get("support_noise"), "unknown"),
                "support_noise_score": _first_non_empty(console.get("support_noise_score"), active.get("support_noise_score"), "0"),
                "operator_recommendation": _first_non_empty(console.get("operator_recommendation"), operator.get("operator_next_action")),
                "preview_blocker_classification": _first_non_empty(console.get("preview_blocker_classification"), "unknown"),
                "manual_watch_bucket": _first_non_empty(console.get("manual_watch_bucket"), "unknown"),
                "preview_pressure_class": _first_non_empty(console.get("preview_pressure_class"), "unknown"),
                "preview_blocking_gates": _first_non_empty(console.get("preview_blocking_gates"), "unknown"),
                "preview_blocker_action": _first_non_empty(console.get("preview_blocker_action"), "unknown"),
                "source_rows_used": _first_non_empty(console.get("source_rows_used")),
            }
        )

    rows.sort(
        key=lambda row: (
            -EDGE_BUCKET_RANK.get(str(row.get("edge_bucket")), 0),
            -float(row.get("operational_edge_score") or 0.0),
            -int(row.get("operator_status_confidence") or 0),
            str(row.get("icao") or ""),
        )
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    return rows


def build_why_not_trade_rows(edge_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "why_not_trade_code": row.get("why_not_trade_code"),
            "compact_reason": row.get("compact_reason"),
            "secondary_blockers": row.get("secondary_blockers"),
            "trading_actionability": row.get("trading_actionability"),
            "edge_bucket": row.get("edge_bucket"),
            "operator_status_confidence_bucket": row.get("operator_status_confidence_bucket"),
            "preview_blocker_classification": row.get("preview_blocker_classification"),
            "manual_watch_bucket": row.get("manual_watch_bucket"),
            "preview_pressure_class": row.get("preview_pressure_class"),
            "preview_blocking_gates": row.get("preview_blocking_gates"),
        }
        for row in edge_rows
    ]


def build_repair_queue_rows(edge_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in edge_rows:
        reason = _lower(row.get("why_not_trade_code"))
        timing = _lower(row.get("alert_timing"))
        recommendation = _lower(row.get("operator_recommendation"))
        if reason != "alert timing" and timing != "high" and "fix" not in recommendation:
            continue
        edge = _safe_float(row.get("operational_edge_score")) or 0.0
        truth_ready = _lower(row.get("truth_alignment")) == "pass" and _lower(row.get("truth_state")) == "market_confirmed"
        if truth_ready and edge >= 55:
            priority = "P0"
            expected_impact = "high"
            repair_action = "repair pre-alert/confirmed-alert timing before broader use"
        elif truth_ready:
            priority = "P1"
            expected_impact = "medium"
            repair_action = "shadow replay alert timing and confirm missing transition path"
        else:
            priority = "P2"
            expected_impact = "low until truth clears"
            repair_action = "keep shadow; fix timing only after truth/settlement verification improves"
        rows.append(
            {
                "priority": priority,
                "icao": row.get("icao"),
                "city": row.get("city"),
                "broken_area": "alert_timing",
                "observed_issue": _first_non_empty(row.get("alert_timing"), row.get("compact_reason")),
                "expected_impact": expected_impact,
                "repair_action": repair_action,
                "keep_shadow": "True" if row.get("trading_actionability") != "trade_candidate" else "False",
                "edge_score": row.get("operational_edge_score"),
            }
        )
    rows.sort(key=lambda row: (row["priority"], -float(row.get("edge_score") or 0.0), str(row.get("icao") or "")))

    # Keep the repair queue actionable. Broad blocked-city reasons remain in
    # why_not_trade_reasons.csv; this queue should show what to fix first.
    urgent_rows = [row for row in rows if row.get("priority") in {"P0", "P1"}]
    shadow_hold_rows = [row for row in rows if row.get("priority") == "P2"]
    return urgent_rows + shadow_hold_rows[:1]


def _load_previous_state(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _state_from_rows(rows: Sequence[Dict[str, Any]], generated_at: datetime) -> Dict[str, Any]:
    return {
        "generated_at": generated_at.isoformat(timespec="seconds"),
        "cities": {
            str(row.get("icao")): {
                "edge_bucket": row.get("edge_bucket"),
                "trading_actionability": row.get("trading_actionability"),
                "why_not_trade_code": row.get("why_not_trade_code"),
                "alert_timing": row.get("alert_timing"),
                "support_noise": row.get("support_noise"),
                "truth_alignment": row.get("truth_alignment"),
                "settlement_risk": row.get("settlement_risk"),
                "operator_status_confidence_bucket": row.get("operator_status_confidence_bucket"),
            }
            for row in rows
        },
    }


def build_trend_change_rows(edge_rows: Sequence[Dict[str, Any]], previous_state: Dict[str, Any]) -> List[Dict[str, Any]]:
    previous_cities = previous_state.get("cities") if isinstance(previous_state.get("cities"), dict) else {}
    if not previous_cities:
        return [
            {
                "icao": "-",
                "city": "-",
                "change_type": "baseline_initialized",
                "previous": "",
                "current": "current state captured for next comparison",
                "operator_note": "no prior operator console state was available",
            }
        ]

    rows: List[Dict[str, Any]] = []
    for row in edge_rows:
        icao = str(row.get("icao"))
        prev = previous_cities.get(icao)
        if not prev:
            rows.append(
                {
                    "icao": icao,
                    "city": row.get("city"),
                    "change_type": "new_city",
                    "previous": "",
                    "current": row.get("trading_actionability"),
                    "operator_note": "city appeared in console state",
                }
            )
            continue

        prev_action = str(prev.get("trading_actionability") or "")
        cur_action = str(row.get("trading_actionability") or "")
        prev_rank = ACTION_RANK.get(prev_action, 0)
        cur_rank = ACTION_RANK.get(cur_action, 0)
        if cur_rank > prev_rank:
            rows.append({"icao": icao, "city": row.get("city"), "change_type": "city_improved", "previous": prev_action, "current": cur_action, "operator_note": "actionability moved up"})
        elif cur_rank < prev_rank:
            rows.append({"icao": icao, "city": row.get("city"), "change_type": "city_worsened", "previous": prev_action, "current": cur_action, "operator_note": "actionability moved down"})
        elif cur_action in {"blocked", "shadow_only", "do_not_touch"}:
            rows.append({"icao": icao, "city": row.get("city"), "change_type": "city_stayed_gated", "previous": prev_action, "current": cur_action, "operator_note": row.get("compact_reason")})

        prev_reason = str(prev.get("why_not_trade_code") or "")
        cur_reason = str(row.get("why_not_trade_code") or "")
        if prev_reason != "truth mismatch" and cur_reason == "truth mismatch":
            rows.append({"icao": icao, "city": row.get("city"), "change_type": "new_mismatch_appeared", "previous": prev_reason, "current": cur_reason, "operator_note": "truth mismatch now blocks action"})

        for field, change_type in [("alert_timing", "alert_timing_drift_changed"), ("support_noise", "support_noise_changed")]:
            previous_value = str(prev.get(field) or "")
            current_value = str(row.get(field) or "")
            if previous_value != current_value:
                rows.append({"icao": icao, "city": row.get("city"), "change_type": change_type, "previous": previous_value, "current": current_value, "operator_note": "operator surface input changed"})

    if not rows:
        rows.append({"icao": "-", "city": "-", "change_type": "no_meaningful_change", "previous": "", "current": "", "operator_note": "city statuses are stable vs previous snapshot"})
    return rows


def render_operator_console_daily_summary(edge_rows: Sequence[Dict[str, Any]], repair_rows: Sequence[Dict[str, Any]], trend_rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    watch_now = [row for row in edge_rows if row.get("edge_bucket") == "high potential"][:3]
    fix_now = repair_rows[:3]
    do_not_touch = [row for row in edge_rows if row.get("trading_actionability") == "do_not_touch"][:3]
    blocked = [row for row in edge_rows if row.get("trading_actionability") == "blocked"][:3]
    counts = Counter(str(row.get("trading_actionability")) for row in edge_rows)
    trend_head = trend_rows[:3]

    lines = [
        "# Operator Console Daily Summary",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        f"- Trade candidates: `{counts.get('trade_candidate', 0)}`.",
        f"- Watch now: `{', '.join(row.get('icao') or '' for row in watch_now) or 'none'}`.",
        f"- Fix first: `{', '.join(row.get('icao') or '' for row in fix_now) or 'none'}`.",
        f"- Do not touch: `{', '.join(row.get('icao') or '' for row in do_not_touch) or 'none'}`.",
        "",
        "## Watch Now",
        "",
    ]
    if watch_now:
        for row in watch_now:
            lines.append(
                f"- `{row.get('icao')}` {row.get('city')}: {row.get('edge_bucket')}, edge `{row.get('operational_edge_score')}`, "
                f"action `{row.get('trading_actionability')}`, label `{row.get('preview_blocker_classification')}/{row.get('manual_watch_bucket')}`."
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Fix", ""])
    if fix_now:
        for row in fix_now:
            lines.append(f"- `{row.get('icao')}` {row.get('city')}: {row.get('repair_action')} ({row.get('expected_impact')}).")
    else:
        lines.append("- none")

    lines.extend(["", "## Do Not Touch", ""])
    if do_not_touch:
        for row in do_not_touch:
            lines.append(f"- `{row.get('icao')}` {row.get('city')}: {row.get('compact_reason')}.")
    else:
        lines.append("- none")

    lines.extend(["", "## Blocked", ""])
    if blocked:
        for row in blocked:
            lines.append(
                f"- `{row.get('icao')}` {row.get('city')}: {row.get('compact_reason')} "
                f"(`{row.get('preview_blocker_classification')}/{row.get('manual_watch_bucket')}`)."
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Changes", ""])
    for row in trend_head:
        lines.append(f"- `{row.get('change_type')}` {row.get('icao')}: {row.get('operator_note')}.")
    lines.append("")
    return "\n".join(lines)


def render_trend_change_log(trend_rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    lines = [
        "# Trend Change Log",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "| ICAO | City | Change | Previous | Current | Note |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in trend_rows:
        lines.append(
            "| {icao} | {city} | {change} | {previous} | {current} | {note} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                change=row.get("change_type") or "",
                previous=row.get("previous") or "",
                current=row.get("current") or "",
                note=row.get("operator_note") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_repair_queue(repair_rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    lines = [
        "# Repair Queue",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "| Priority | ICAO | City | Broken area | Issue | Impact | Action | Shadow? |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    if not repair_rows:
        lines.append("| - | - | - | - | none | - | monitor | - |")
    for row in repair_rows:
        lines.append(
            "| {priority} | {icao} | {city} | {area} | {issue} | {impact} | {action} | {shadow} |".format(
                priority=row.get("priority") or "",
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                area=row.get("broken_area") or "",
                issue=row.get("observed_issue") or "",
                impact=row.get("expected_impact") or "",
                action=row.get("repair_action") or "",
                shadow=row.get("keep_shadow") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def build_operator_console_product_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    edge_rows = build_city_edge_ranking_rows(root)
    why_rows = build_why_not_trade_rows(edge_rows)
    repair_rows = build_repair_queue_rows(edge_rows)
    state_path = root / OPERATOR_CONSOLE_STATE_PATH
    previous_state = _load_previous_state(state_path)
    trend_rows = build_trend_change_rows(edge_rows, previous_state)
    new_state = _state_from_rows(edge_rows, generated_at)

    summary_path = root / OPERATOR_CONSOLE_DAILY_SUMMARY_PATH
    edge_path = root / CITY_EDGE_RANKING_PATH
    trend_path = root / TREND_CHANGE_LOG_PATH
    repair_path = root / REPAIR_QUEUE_PATH
    why_path = root / WHY_NOT_TRADE_REASONS_PATH

    _write_csv(edge_path, edge_rows)
    _write_csv(why_path, why_rows)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(render_operator_console_daily_summary(edge_rows, repair_rows, trend_rows, generated_at), encoding="utf-8")
    trend_path.write_text(render_trend_change_log(trend_rows, generated_at), encoding="utf-8")
    repair_path.write_text(render_repair_queue(repair_rows, generated_at), encoding="utf-8")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(new_state, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    return {
        "summary_path": str(summary_path),
        "edge_ranking_path": str(edge_path),
        "trend_path": str(trend_path),
        "repair_queue_path": str(repair_path),
        "why_not_trade_path": str(why_path),
        "state_path": str(state_path),
        "edge_rows": edge_rows,
        "trend_rows": trend_rows,
        "repair_rows": repair_rows,
    }


__all__ = [
    "build_operator_console_product_outputs",
    "build_city_edge_ranking_rows",
    "build_why_not_trade_rows",
    "build_repair_queue_rows",
    "build_trend_change_rows",
    "classify_why_not_trade",
    "classify_edge_bucket",
    "operator_status_confidence",
]
