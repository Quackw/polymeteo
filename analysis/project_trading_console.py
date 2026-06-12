from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: internal trading console surface built from operator, readiness, settlement, and edge evidence.
"""

import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


OPERATOR_CITY_PANEL_PATH = Path("reports/analysis/operator_city_panel.csv")
CITY_PROMOTION_MATRIX_PATH = Path("reports/analysis/city_promotion_matrix.csv")
CITY_SETTLEMENT_PROFILE_PATH = Path("reports/analysis/city_settlement_profile.csv")
ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
ACTIVE_TRADING_ACTION_PLAN_PATH = Path("reports/analysis/active_trading_action_plan.csv")
CURRENT_POSITIONING_MATRIX_PATH = Path("reports/analysis/current_positioning_matrix.csv")
MARKET_EDGE_CITY_REGIME_MATRIX_PATH = Path("reports/analysis/market_edge_city_regime_matrix.csv")
SIGNAL_QUALITY_CITY_MATRIX_PATH = Path("reports/analysis/signal_quality_city_matrix.csv")
NIGHTLY_ACTION_MAP_PATH = Path("reports/analysis/nightly_action_map.csv")
PREVIEW_GATE_BLOCKERS_PATH = Path("reports/trading_readiness/01_preview_gate_blockers.csv")

TRADING_CONSOLE_SPEC_PATH = Path("reports/analysis/trading_console_spec.md")
TRADING_CONSOLE_CITY_MATRIX_PATH = Path("reports/analysis/trading_console_city_matrix.csv")
OPERATOR_RECOMMENDATION_SURFACE_PATH = Path("reports/analysis/operator_recommendation_surface.md")
TRADING_PRIORITY_BOARD_PATH = Path("reports/analysis/trading_priority_board.md")

SEVERITY_RANK = {
    "ok": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

ACTION_RANK = {
    "do_not_touch": 0,
    "blocked": 1,
    "shadow_only": 2,
    "fix_next": 3,
    "watch_only": 4,
    "controlled_gate": 5,
    "trade_candidate": 6,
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


def _all_icaos(evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> List[str]:
    icaos = set()
    for rows in evidence.values():
        icaos.update(rows.keys())
    return sorted(icaos)


def _first_non_empty(*values: Any) -> str:
    for value in values:
        text = _clean(value)
        if text:
            return text
    return ""


def _city_name(icao: str, evidence: Dict[str, Dict[str, Dict[str, Any]]]) -> str:
    for rows in evidence.values():
        city = _clean(rows.get(icao, {}).get("city"))
        if city:
            return city
    return icao


def load_trading_console_evidence(repo_root: Path) -> Dict[str, Dict[str, Dict[str, Any]]]:
    signal_rows = _read_csv_rows(repo_root / SIGNAL_QUALITY_CITY_MATRIX_PATH)
    best_signal_by_city: Dict[str, Dict[str, Any]] = {}
    for row in signal_rows:
        icao = _clean(row.get("icao")).upper()
        if not icao:
            continue
        candidate_score = _safe_float(row.get("average_score")) or 0.0
        current_score = _safe_float(best_signal_by_city.get(icao, {}).get("average_score")) or -1.0
        if candidate_score > current_score:
            best_signal_by_city[icao] = dict(row)

    return {
        "operator": _index_by_icao(_read_csv_rows(repo_root / OPERATOR_CITY_PANEL_PATH)),
        "promotion": _index_by_icao(_read_csv_rows(repo_root / CITY_PROMOTION_MATRIX_PATH)),
        "settlement": _index_by_icao(_read_csv_rows(repo_root / CITY_SETTLEMENT_PROFILE_PATH)),
        "active": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_TRUTH_ALIGNMENT_PATH)),
        "action_plan": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_ACTION_PLAN_PATH)),
        "positioning": _index_by_icao(_read_csv_rows(repo_root / CURRENT_POSITIONING_MATRIX_PATH)),
        "market_edge": _index_by_icao(_read_csv_rows(repo_root / MARKET_EDGE_CITY_REGIME_MATRIX_PATH)),
        "signal_quality": best_signal_by_city,
        "nightly_action": _index_by_icao(_read_csv_rows(repo_root / NIGHTLY_ACTION_MAP_PATH)),
        "preview_blockers": _index_by_icao(_read_csv_rows(repo_root / PREVIEW_GATE_BLOCKERS_PATH)),
    }


def _truth_ready(operator: Dict[str, Any], promotion: Dict[str, Any], active: Dict[str, Any]) -> bool:
    truth_alignment = _lower(_first_non_empty(operator.get("truth_alignment"), promotion.get("truth_alignment")))
    truth_state = _lower(_first_non_empty(operator.get("truth_state"), active.get("current_truth_status")))
    divergence = _lower(active.get("divergence_status"))
    return truth_alignment == "pass" and truth_state in {"market_confirmed", "direct_observation"} and divergence in {"", "aligned"}


def _settlement_ready(operator: Dict[str, Any], settlement: Dict[str, Any], active: Dict[str, Any]) -> bool:
    settlement_state = _lower(_first_non_empty(operator.get("settlement_state"), active.get("settlement_verification_state")))
    profile = _lower(settlement.get("settlement_profile"))
    mismatch = _lower(settlement.get("mismatch_frequency"))
    return settlement_state in {"verified_direct", "verified_finalized"} and profile == "stable settlement city" and mismatch in {"", "none_seen"}


def _policy_allows_live(active: Dict[str, Any], positioning: Dict[str, Any]) -> bool:
    trading_status = _lower(active.get("trading_status"))
    preview_status = _lower(active.get("preview_status"))
    execution_mode = _lower(positioning.get("execution_mode"))
    decision = _lower(positioning.get("decision"))
    return trading_status in {"ready", "active", "trade_candidate"} or preview_status == "allow" or execution_mode in {"allow", "canary"} or decision in {"watch", "trade"}


def _support_noise_score(operator: Dict[str, Any], active: Dict[str, Any], promotion: Dict[str, Any]) -> str:
    return _first_non_empty(
        active.get("support_noise_score"),
        "5" if _lower(operator.get("support_noise")) == "block" or _lower(promotion.get("support_noise")) == "block" else "",
        "3" if _lower(operator.get("support_noise")) == "watch" or _lower(promotion.get("support_noise")) == "watch" else "",
        "0",
    )


def _edge_score(
    operator: Dict[str, Any],
    promotion: Dict[str, Any],
    settlement: Dict[str, Any],
    active: Dict[str, Any],
    positioning: Dict[str, Any],
    market_edge: Dict[str, Any],
    signal_quality: Dict[str, Any],
) -> float:
    score = 0.0
    score += (_safe_float(operator.get("readiness_score")) or _safe_float(promotion.get("readiness_score")) or 0.0) * 45.0
    if _truth_ready(operator, promotion, active):
        score += 20.0
    if _settlement_ready(operator, settlement, active):
        score += 15.0
    if _lower(operator.get("alert_timing_grade")) in {"low", "pass"} or _lower(promotion.get("alert_timing_quality")) == "pass":
        score += 8.0
    elif _lower(operator.get("alert_timing_grade")) == "medium":
        score += 3.0
    if _lower(operator.get("support_noise")) == "watch":
        score -= 4.0
    if _lower(operator.get("support_noise")) == "block":
        score -= 12.0
    signal_led_rate = _safe_float(market_edge.get("signal_led_rate")) or 0.0
    score += min(signal_led_rate * 12.0, 8.0)
    score += min((_safe_float(signal_quality.get("average_score")) or 0.0) * 5.0, 5.0)
    if _lower(positioning.get("execution_mode")) == "reject" or _lower(positioning.get("decision")) == "no trade":
        score -= 10.0
    if _lower(operator.get("severity")) == "critical":
        score = min(score, 5.0)
    return round(max(score, 0.0), 2)


def _trading_actionability(
    operator: Dict[str, Any],
    promotion: Dict[str, Any],
    settlement: Dict[str, Any],
    active: Dict[str, Any],
    positioning: Dict[str, Any],
) -> str:
    severity = _lower(operator.get("severity"))
    recommendation = _lower(operator.get("recommendation"))
    last_mismatch = _lower(operator.get("last_critical_mismatch"))
    promotion_status = _lower(promotion.get("current_status"))
    support_noise = _lower(operator.get("support_noise"))
    policy_live = _policy_allows_live(active, positioning)

    if severity == "critical" or last_mismatch:
        return "do_not_touch"
    if _lower(settlement.get("mismatch_frequency")) == "active_mismatch":
        return "do_not_touch"
    if recommendation == "gate" or _lower(operator.get("truth_alignment")) in {"block", "watch"}:
        return "blocked"
    if promotion_status == "shadow_only" or _lower(active.get("trading_status")) == "shadow_only":
        if _truth_ready(operator, promotion, active) and _settlement_ready(operator, settlement, active) and recommendation in {"monitor", "fix next"}:
            return "watch_only"
        return "shadow_only"
    if recommendation == "fix next":
        return "fix_next"
    if _truth_ready(operator, promotion, active) and _settlement_ready(operator, settlement, active) and policy_live and support_noise != "block":
        return "trade_candidate"
    if _truth_ready(operator, promotion, active) and _settlement_ready(operator, settlement, active):
        return "controlled_gate"
    return "watch_only"


def _console_bucket(actionability: str, operator: Dict[str, Any], promotion: Dict[str, Any]) -> str:
    recommendation = _lower(operator.get("recommendation"))
    if actionability == "trade_candidate":
        return "best_candidates_now"
    if actionability == "controlled_gate":
        return "best_candidates_now"
    if _lower(operator.get("severity")) == "critical":
        return "critical_cities"
    if actionability in {"do_not_touch", "blocked", "shadow_only"}:
        return "blocked_cities"
    if recommendation == "fix next" or actionability == "fix_next":
        return "promotion_candidates"
    if actionability == "watch_only" and recommendation in {"monitor", "ready"} and _lower(operator.get("truth_alignment")) == "pass":
        return "best_candidates_now"
    if _lower(promotion.get("next_status")) == "ready" or _lower(promotion.get("current_status")) == "gate":
        return "promotion_candidates"
    return "do_not_touch"


def _operator_recommendation(actionability: str, operator: Dict[str, Any], settlement: Dict[str, Any], active: Dict[str, Any]) -> str:
    if actionability == "trade_candidate":
        return "trade candidate only if external release gate explicitly allows it"
    if actionability == "controlled_gate":
        return "best watch candidate; keep controlled gate until policy/backtest clears"
    if actionability == "fix_next":
        return "fix alert timing before broader trading use"
    if actionability == "do_not_touch":
        return _first_non_empty(operator.get("last_critical_mismatch"), settlement.get("do_not_promote_reason"), "do not touch")
    if actionability == "blocked":
        return _first_non_empty(operator.get("main_risk"), settlement.get("next_action"), "keep gated")
    if actionability == "shadow_only":
        return _first_non_empty(active.get("trading_status_reason"), "shadow-only; collect evidence")
    return _first_non_empty(operator.get("operator_next_action"), "monitor")


def build_trading_console_rows(repo_root: Path) -> List[Dict[str, Any]]:
    evidence = load_trading_console_evidence(repo_root)
    rows: List[Dict[str, Any]] = []

    for icao in _all_icaos(evidence):
        operator = evidence["operator"].get(icao, {})
        promotion = evidence["promotion"].get(icao, {})
        settlement = evidence["settlement"].get(icao, {})
        active = evidence["active"].get(icao, {})
        action_plan = evidence["action_plan"].get(icao, {})
        positioning = evidence["positioning"].get(icao, {})
        market_edge = evidence["market_edge"].get(icao, {})
        signal_quality = evidence["signal_quality"].get(icao, {})
        nightly_action = evidence["nightly_action"].get(icao, {})
        preview_blocker = evidence["preview_blockers"].get(icao, {})

        edge_score = _edge_score(operator, promotion, settlement, active, positioning, market_edge, signal_quality)
        actionability = _trading_actionability(operator, promotion, settlement, active, positioning)
        bucket = _console_bucket(actionability, operator, promotion)
        recommendation = _operator_recommendation(actionability, operator, settlement, active)

        rows.append(
            {
                "icao": icao,
                "city": _city_name(icao, evidence),
                "city_status": _first_non_empty(operator.get("current_status"), promotion.get("current_status"), action_plan.get("trading_status"), "unknown"),
                "truth_alignment": _first_non_empty(operator.get("truth_alignment"), promotion.get("truth_alignment"), "unknown"),
                "truth_state": _first_non_empty(operator.get("truth_state"), active.get("current_truth_status"), "unknown"),
                "readiness": _first_non_empty(operator.get("readiness_label"), promotion.get("current_status"), "unknown"),
                "readiness_score": _first_non_empty(operator.get("readiness_score"), promotion.get("readiness_score"), "0"),
                "last_alert_timing_quality": _first_non_empty(operator.get("alert_timing_grade"), active.get("alert_timing_severity"), promotion.get("alert_timing_quality"), "unknown"),
                "settlement_risk": _first_non_empty(settlement.get("settlement_profile"), "unknown"),
                "settlement_conflict_severity": _first_non_empty(settlement.get("conflict_severity"), "unknown"),
                "support_noise_score": _support_noise_score(operator, active, promotion),
                "support_noise": _first_non_empty(operator.get("support_noise"), promotion.get("support_noise"), active.get("support_noise_severity"), "unknown"),
                "operator_recommendation": recommendation,
                "operator_surface_recommendation": _first_non_empty(operator.get("recommendation"), "unknown"),
                "trading_actionability": actionability,
                "console_bucket": bucket,
                "edge_score": edge_score,
                "market_edge_profile": _first_non_empty(positioning.get("edge_profile"), nightly_action.get("edge_profile"), "unknown"),
                "signal_led_rate": _first_non_empty(market_edge.get("signal_led_rate"), "0"),
                "signal_quality_family": _first_non_empty(signal_quality.get("signal_family"), "unknown"),
                "signal_quality_score": _first_non_empty(signal_quality.get("average_score"), "0"),
                "policy_gate_status": _first_non_empty(active.get("policy_gate_status"), "unknown"),
                "preview_status": _first_non_empty(active.get("preview_status"), "unknown"),
                "preview_blocker_classification": _first_non_empty(preview_blocker.get("classification"), "unknown"),
                "manual_watch_bucket": _first_non_empty(preview_blocker.get("manual_watch_bucket"), "unknown"),
                "preview_pressure_class": _first_non_empty(preview_blocker.get("pressure_class"), "unknown"),
                "preview_blocking_gates": _first_non_empty(preview_blocker.get("blocking_gates"), active.get("preview_blocking_gates"), "unknown"),
                "preview_blocker_action": _first_non_empty(preview_blocker.get("recommended_action"), "unknown"),
                "preview_blocker_rationale": _first_non_empty(preview_blocker.get("rationale"), ""),
                "preview_false_positive_block": _first_non_empty(preview_blocker.get("is_false_positive_block"), "unknown"),
                "trading_status": _first_non_empty(active.get("trading_status"), action_plan.get("trading_status"), "unknown"),
                "main_risk": _first_non_empty(operator.get("main_risk"), settlement.get("next_action"), positioning.get("rationale")),
                "do_not_touch_reason": _first_non_empty(
                    operator.get("last_critical_mismatch"),
                    settlement.get("do_not_promote_reason"),
                    promotion.get("do_not_use_for"),
                    positioning.get("what_not_to_do"),
                ),
                "source_rows_used": ",".join(sorted(name for name, indexed in evidence.items() if icao in indexed)),
            }
        )

    rows.sort(
        key=lambda row: (
            -ACTION_RANK.get(_lower(row.get("trading_actionability")), 0),
            -float(row.get("edge_score") or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return rows


def render_trading_console_spec() -> str:
    return "\n".join(
        [
            "# Trading Console Spec",
            "",
            "This is an internal operator/trading surface, not a Telegram card and not a truth source.",
            "It prioritizes cities from existing truth, readiness, settlement, alert timing, support-noise, and market-edge evidence.",
            "",
            "## Hard Rules",
            "",
            "- The console never changes live truth, settlement confirmation, alerts, or Telegram output.",
            "- Support and edge evidence can improve prioritization, but cannot promote a city to final truth.",
            "- Truth mismatch and settlement active mismatch force `do_not_touch`.",
            "- `best_candidates_now` means best internal watch/control candidates unless a separate release gate allows live trading.",
            "",
            "## Buckets",
            "",
            "- `best_candidates_now`: strongest aligned cities to watch first.",
            "- `blocked_cities`: gated by truth, settlement, shadow policy, or weak maturity.",
            "- `critical_cities`: active mismatch or critical operator severity.",
            "- `promotion_candidates`: close to useful, but blocked by timing/policy/backtest.",
            "- `do_not_touch`: no operator action except monitoring/audit.",
            "",
            "## Preview Gate Blocker Labels",
            "",
            "- `REAL_BLOCK`: current block looks legitimate and should stay enforced.",
            "- `POLICY_REVIEW_CANDIDATE`: city may be useful for observation, but policy keeps it shadow-only.",
            "- `WATCH_ONLY_CANDIDATE`: closest canary/manual-watch candidate; still no execution.",
            "- `manual_watch_bucket` is advisory for operator workflow only and does not enable trading.",
            "",
        ]
    )


def _rows_for_bucket(rows: Sequence[Dict[str, Any]], bucket: str) -> List[Dict[str, Any]]:
    return [row for row in rows if row.get("console_bucket") == bucket]


def render_operator_recommendation_surface(rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    lines = [
        "# Operator Recommendation Surface",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "| ICAO | City | Actionability | Edge | Recommendation | Main risk |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        edge = _clean(row.get("edge_score"))
        lines.append(
            "| {icao} | {city} | {actionability} | {edge} | {recommendation} | {risk} |".format(
                icao=row.get("icao") or "",
                city=row.get("city") or "",
                actionability=row.get("trading_actionability") or "",
                edge=edge,
                recommendation=(
                    f"{row.get('operator_recommendation') or ''} "
                    f"[{row.get('preview_blocker_classification') or 'unknown'} / {row.get('manual_watch_bucket') or 'unknown'}]"
                ),
                risk=row.get("main_risk") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_trading_priority_board(rows: Sequence[Dict[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    counts = Counter(str(row.get("console_bucket") or "unknown") for row in rows)
    actionability_counts = Counter(str(row.get("trading_actionability") or "unknown") for row in rows)
    lines = [
        "# Trading Priority Board",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "## Bucket Counts",
        "",
    ]
    for bucket in ["best_candidates_now", "blocked_cities", "critical_cities", "promotion_candidates", "do_not_touch"]:
        lines.append(f"- `{bucket}`: `{counts.get(bucket, 0)}`")
    lines.append("")
    lines.append("## Actionability Counts")
    lines.append("")
    for actionability in ["trade_candidate", "controlled_gate", "watch_only", "fix_next", "blocked", "shadow_only", "do_not_touch"]:
        lines.append(f"- `{actionability}`: `{actionability_counts.get(actionability, 0)}`")
    lines.append("")

    for bucket in ["best_candidates_now", "promotion_candidates", "critical_cities", "blocked_cities", "do_not_touch"]:
        lines.extend([f"## {bucket}", ""])
        bucket_rows = _rows_for_bucket(rows, bucket)
        if not bucket_rows:
            lines.append("- none")
            lines.append("")
            continue
        for row in bucket_rows[:8]:
            edge = _clean(row.get("edge_score"))
            labels = "{classification}/{bucket}".format(
                classification=row.get("preview_blocker_classification") or "unknown",
                bucket=row.get("manual_watch_bucket") or "unknown",
            )
            lines.append(
                "- `{icao}` {city}: {actionability}, edge `{edge}`, `{labels}`, {recommendation}".format(
                    icao=row.get("icao") or "",
                    city=row.get("city") or "",
                    actionability=row.get("trading_actionability") or "",
                    edge=edge,
                    labels=labels,
                    recommendation=row.get("operator_recommendation") or "",
                )
            )
        lines.append("")
    return "\n".join(lines)


def build_trading_console_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    rows = build_trading_console_rows(root)

    spec_path = root / TRADING_CONSOLE_SPEC_PATH
    matrix_path = root / TRADING_CONSOLE_CITY_MATRIX_PATH
    recommendation_path = root / OPERATOR_RECOMMENDATION_SURFACE_PATH
    priority_path = root / TRADING_PRIORITY_BOARD_PATH

    _write_csv(matrix_path, rows)
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(render_trading_console_spec(), encoding="utf-8")
    recommendation_path.write_text(render_operator_recommendation_surface(rows, generated_at), encoding="utf-8")
    priority_path.write_text(render_trading_priority_board(rows, generated_at), encoding="utf-8")

    return {
        "spec_path": str(spec_path),
        "matrix_path": str(matrix_path),
        "recommendation_path": str(recommendation_path),
        "priority_path": str(priority_path),
        "rows": rows,
    }


__all__ = [
    "build_trading_console_outputs",
    "build_trading_console_rows",
    "render_trading_console_spec",
    "render_operator_recommendation_surface",
    "render_trading_priority_board",
]
