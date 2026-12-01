from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


P0_WATCHLIST_CITIES = ["RJTT", "ZSPD", "UUWW", "EFHK", "LTFM", "EGLC", "LTAC", "LLBG"]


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


def _pct(value) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def _metric(value, digits: int = 2) -> str:
    if value in (None, ""):
        return ""
    return f"{float(value):.{digits}f}"


def _decision_posture(tag: str) -> str:
    if tag == "no-trade":
        return "не торговать по source-driven edge до свежего подтверждения"
    if tag == "low-trust":
        return "использовать только осторожный brief, без агрессивного доверия к confidence"
    if tag == "caution":
        return "работать только по базовому сценарию; не усиливать confidence без нового support"
    if tag == "improving":
        return "не включать uplift широко; ждать повторного support на новом closeout"
    return "обычный мониторинг, без эскалации"


def _pilot_status(additional_source_needed: object) -> str:
    text = str(additional_source_needed or "").strip().lower()
    if not text or text == "none yet":
        return "pilot not needed yet"
    if "higher-frequency airport obs" in text:
        return "SPECI/AUTO pilot relevant"
    return "pilot candidate exists"


def _source_parts(text: object) -> List[str]:
    return [part.strip() for part in str(text or "").split("/") if part.strip()]


def _city_rank(icao: str) -> int:
    try:
        return P0_WATCHLIST_CITIES.index(icao)
    except ValueError:
        return len(P0_WATCHLIST_CITIES)


def _brief_action_label(row: Dict) -> str:
    weak = str(row.get("current_weak_sources") or "")
    cause = str(row.get("source_cause") or "")
    if "PWS/nearby" in weak and any(flag in cause for flag in ["pws_metar_divergence", "consensus_mixed", "consensus_local_bias_detected"]):
        return "closeout verify"
    if "PWS/nearby" in weak:
        return "PWS audit"
    if "models / TAF" in weak:
        return "model weighting"
    if "nowcast / WU" in weak:
        return "nowcast check"
    if "models / METAR" in weak:
        return "stale-METAR check"
    if "nowcast / METAR" in weak:
        return "nowcast verify"
    if "nowcast / TAF" in weak:
        return "nowcast loop"
    return "source verify"


def _brief_blocker(row: Dict) -> str:
    evidence = str(row.get("evidence_state") or "")
    weak = str(row.get("current_weak_sources") or "") or "source fragility"
    cause = str(row.get("source_cause") or "")
    cause_text = cause if cause else weak
    if evidence == "live_row_no_positive_support_yet":
        return f"{cause_text} открыт, live support нет."
    if evidence == "backfill_only":
        return f"{cause_text} опирается только на backfill."
    if evidence == "live_support_seen":
        return f"{cause_text} активен, support узкий."
    return f"{cause_text} остаётся активным блокером."


def _brief_action(row: Dict) -> str:
    action = str(row.get("recommended_immediate_fix") or row.get("tomorrow_action") or "").strip()
    return action.rstrip(".") + "." if action else "Нужна ручная проверка источников."


def _brief_guard(row: Dict) -> str:
    weak = str(row.get("current_weak_sources") or "")
    cause = str(row.get("source_cause") or "")
    evidence = str(row.get("evidence_state") or "")
    if "PWS/nearby" in weak and ("pws_metar_divergence" in cause or "consensus_mixed" in cause):
        return "без агрессивного brief при mixed/divergence сигнале."
    if "PWS/nearby" in weak and evidence == "live_row_no_positive_support_yet":
        return "без uplift до подтверждения live support."
    if "models / TAF" in weak:
        return "не использовать как actionable до снятия block."
    if "nowcast / WU" in weak:
        return "без confidence uplift, пока block активен."
    if row.get("ops_tag") == "no-trade":
        return "не торговать по source-driven edge до свежего подтверждения."
    return str(row.get("decision_posture") or "").rstrip(".") + "."


def _watch_exit_condition(row: Dict) -> str:
    weak = str(row.get("current_weak_sources") or "")
    if weak == "nowcast / METAR":
        return "nowcast согласован с realized weather 2 дня подряд."
    if weak == "nowcast / TAF":
        return "повторный closeout с live support без nowcast conflict."
    if weak == "models / METAR":
        return "1 подтверждённый closeout без stale-METAR alert и с контролируемым model spread."
    if weak == "models / TAF":
        return "повторный closeout с TAF support и без model-spread escalation."
    if weak == "nowcast / WU":
        return "1 подтверждённый closeout с live support без nowcast conflict."
    if weak == "PWS/nearby / nowcast":
        return "1 подтверждённый closeout без PWS divergence и mixed consensus."
    if weak == "PWS/nearby / TAF":
        return "1 подтверждённый closeout с live support без PWS divergence."
    return "1 подтверждённый closeout без active source conflict."


def _improving_summary(row: Dict) -> str:
    if row.get("evidence_state") == "live_support_seen":
        return "есть live support, но подтверждение остаётся узким."
    return "есть локальное улучшение, но evidence ещё ограничен."


def _upgrade_condition(row: Dict) -> str:
    weak = str(row.get("current_weak_sources") or "")
    if weak == "nowcast / WU":
        return "1 подтверждённый closeout с live support без nowcast conflict."
    if weak == "models / TAF":
        return "повторный closeout с TAF support и устойчивым model weighting."
    if weak == "PWS/nearby / nowcast":
        return "1 подтверждённый closeout без PWS divergence и mixed consensus."
    return "1 подтверждённый closeout с live support без активного source conflict."


def _action_score(row: Dict) -> int:
    score = 0
    if row.get("ops_tag") == "no-trade":
        score += 120
    elif row.get("ops_tag") == "low-trust":
        score += 80
    weak = str(row.get("current_weak_sources") or "")
    cause = str(row.get("source_cause") or "")
    if row.get("evidence_state") == "live_row_no_positive_support_yet":
        score += 35
    if any(flag in cause for flag in ["pws_metar_divergence", "consensus_mixed", "consensus_local_bias_detected", "consensus_local_hotspot", "taf_conflict", "wu_metar_divergence"]):
        score += 30
    if "PWS/nearby" in weak:
        score += 25
    if "models / TAF" in weak:
        score += 20
    if "nowcast / WU" in weak:
        score += 15
    if row.get("current_spread_risk") in {"medium", "high"}:
        score += 10
    return score


def _latest_vs_previous_stats(verification_rows: Sequence[Dict]) -> Dict[str, object]:
    by_date: Dict[str, List[Dict]] = {}
    for row in verification_rows:
        date_local = str(row.get("date_local") or "")
        if not date_local:
            continue
        by_date.setdefault(date_local, []).append(row)
    dates = sorted(by_date)
    if not dates:
        return {}
    latest = by_date[dates[-1]]
    previous = by_date[dates[-2]] if len(dates) > 1 else []

    def _share(rows: Sequence[Dict], field: str, expected: object = True) -> float:
        if not rows:
            return 0.0
        return sum(1 for row in rows if row.get(field) == expected) / len(rows)

    def _grade_share(rows: Sequence[Dict], grade: str) -> float:
        if not rows:
            return 0.0
        return sum(1 for row in rows if str(row.get("verification_quality_grade") or "").upper() == grade) / len(rows)

    return {
        "latest_date": dates[-1],
        "previous_date": dates[-2] if len(dates) > 1 else None,
        "latest_b_share": _grade_share(latest, "B"),
        "previous_b_share": _grade_share(previous, "B"),
        "latest_c_share": _grade_share(latest, "C"),
        "latest_taf_share": _share(latest, "taf_support_flag"),
        "previous_taf_share": _share(previous, "taf_support_flag"),
        "latest_pws_share": _share(latest, "pws_supported_flag"),
        "previous_pws_share": _share(previous, "pws_supported_flag"),
    }


def build_morning_brief_v2(
    *,
    watchlist_rows: Sequence[Dict],
    verification_rows: Sequence[Dict],
    completeness_rows: Sequence[Dict],
) -> str:
    no_trade_rows = [row for row in watchlist_rows if row.get("ops_tag") == "no-trade"]
    low_trust_rows = [row for row in watchlist_rows if row.get("ops_tag") == "low-trust"]
    improving_rows = [row for row in watchlist_rows if row.get("ops_tag") == "improving"]
    action_today = sorted(low_trust_rows, key=lambda row: (-_action_score(row), _city_rank(row["icao"])))[:4]
    action_today_icaos = {row["icao"] for row in action_today}
    monitor_only = [row for row in low_trust_rows if row["icao"] not in action_today_icaos]

    watch_candidates = sorted(monitor_only + [row for row in no_trade_rows if row["icao"] not in action_today_icaos], key=lambda row: _city_rank(row["icao"]))[:3]
    focus_line = " | ".join(f"{row['icao']} → {_brief_action_label(row)}" for row in action_today) or "monitor only"
    stats = _latest_vs_previous_stats(verification_rows)
    critical_changes: List[str] = []
    for row in action_today:
        if "consensus_mixed" in str(row.get("source_cause") or ""):
            critical_changes.append(f"{row['icao']} mixed consensus активен: нужен ручной closeout before uplift.")
        elif row.get("evidence_state") == "live_row_no_positive_support_yet":
            critical_changes.append(f"{row['icao']} остаётся без positive live support: guard сохраняется на сегодня.")
    if stats:
        critical_changes.append(
            f"Live monitor на {stats['latest_date']}: {stats['latest_c_share'] * 100:.1f}% C; доверие к live verification сегодня ниже."
        )
        if stats.get("previous_date") is not None and stats["latest_taf_share"] < stats["previous_taf_share"]:
            critical_changes.append(
                f"TAF visibility упал {stats['previous_taf_share'] * 100:.1f}% → {stats['latest_taf_share'] * 100:.1f}%: TAF-support снова операционно слабый."
            )
    critical_changes = critical_changes[:4]
    background_changes = [
        f"Rows stored: {len(verification_rows)}; sparse leaders: {', '.join(row['field_name'] for row in completeness_rows[:3])}.",
    ]
    if stats and stats.get("latest_pws_share", 0) > stats.get("previous_pws_share", 0):
        background_changes.append(
            f"PWS visibility немного выросла {stats['previous_pws_share'] * 100:.1f}% → {stats['latest_pws_share'] * 100:.1f}%, но posture это не меняет."
        )

    lines = [
        f"🎯 ФОКУС: {focus_line}",
        "Всё остальное — monitor only.",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"NO-TRADE: {', '.join(row['icao'] for row in no_trade_rows) if no_trade_rows else 'нет.'}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "LOW-TRUST / ACTION TODAY:",
        "",
    ]
    if action_today:
        for row in action_today:
            prefix = f"{row['icao']} (P0)" if row["icao"] in P0_WATCHLIST_CITIES else row["icao"]
            lines.extend(
                [
                    f"- {prefix}: {_brief_blocker(row)}",
                    f"  → action: {_brief_action(row)}",
                    f"  → guard: {_brief_guard(row)}",
                    "",
                ]
            )
    else:
        lines.append("- нет.")
        lines.append("")

    lines.extend(["━━━━━━━━━━━━━━━━━━━━━━━━", "LOW-TRUST / MONITOR ONLY:", ""])
    if monitor_only:
        for row in monitor_only:
            lines.append(f"- {row['icao']}: {_brief_blocker(row)}")
    else:
        lines.append("- нет.")
    lines.extend(["", "━━━━━━━━━━━━━━━━━━━━━━━━", "WATCH:", ""])
    if watch_candidates:
        for row in watch_candidates:
            lines.extend(
                [
                    f"- {row['icao']}: {_brief_blocker(row)}",
                    f"  → exit condition: {_watch_exit_condition(row)}",
                    "",
                ]
            )
    else:
        lines.append("- нет.")
        lines.append("")

    lines.extend(["━━━━━━━━━━━━━━━━━━━━━━━━", "IMPROVING:", ""])
    if improving_rows:
        for row in improving_rows:
            lines.extend(
                [
                    f"- {row['icao']}: {_improving_summary(row)}",
                    f"  → upgrade condition: {_upgrade_condition(row)}",
                    f"  → guard: {_brief_guard(row)}",
                    "",
                ]
            )
    else:
        lines.append("- нет.")
        lines.append("")

    lines.extend(["━━━━━━━━━━━━━━━━━━━━━━━━", "КРИТИЧЕСКИЕ ИЗМЕНЕНИЯ:", ""])
    for item in critical_changes or ["- нет новых критических изменений."]:
        lines.append(item if item.startswith("- ") else f"- {item}")
    lines.extend(["", "ТЕХНИЧЕСКИЕ / ФОНОВЫЕ:", ""])
    for item in background_changes:
        lines.append(item if item.startswith("- ") else f"- {item}")
    lines.extend(["", "━━━━━━━━━━━━━━━━━━━━━━━━", "GUARDS (не трогать):", ""])
    lines.extend(
        [
            "- Не трактовать improving как разрешение без повторного подтверждённого closeout.",
            "- Не использовать агрессивный brief по любому low-trust P0.",
            "- Не снимать guard с action-city, пока его exit или upgrade condition не выполнен.",
        ]
    )
    return "\n".join(lines)


def load_runtime_snapshot(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def select_operational_verification_by_city(rows: Sequence[Dict]) -> Dict[str, Dict]:
    grouped: Dict[str, List[Dict]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip()
        if not icao:
            continue
        grouped.setdefault(icao, []).append(row)

    selected: Dict[str, Dict] = {}
    for icao, items in grouped.items():
        items = sorted(
            items,
            key=lambda row: (
                str(row.get("date_local") or ""),
                1 if not str(row.get("row_id") or "").startswith("backfill:") else 0,
                str(row.get("issued_at_utc") or ""),
            ),
        )
        selected[icao] = items[-1]
    return selected


def build_city_watchlist_rows(
    *,
    action_rows: Sequence[Dict],
    reliability_rows: Sequence[Dict],
    latest_verification_by_city: Dict[str, Dict],
    upgrade_rows: Sequence[Dict],
    runtime_snapshot: Dict,
) -> List[Dict]:
    action_by_city = {row["icao"]: row for row in action_rows}
    reliability_by_city = {row["icao"]: row for row in reliability_rows}
    upgrade_by_city = {row["icao"]: row for row in upgrade_rows}
    runtime_cities = (runtime_snapshot or {}).get("cities") or {}
    rows: List[Dict] = []
    priority_rank = {"no-trade": 0, "low-trust": 1, "caution": 2, "watch": 3, "improving": 4}
    for icao in P0_WATCHLIST_CITIES:
        action = action_by_city.get(icao, {})
        reliability = reliability_by_city.get(icao, {})
        latest_verification = latest_verification_by_city.get(icao, {})
        runtime_city = runtime_cities.get(icao, {})
        upgrade = upgrade_by_city.get(icao, {})
        model_spread = latest_verification.get("model_spread_at_issue")
        if model_spread is None:
            spread_risk = "unknown"
        elif float(model_spread) >= 2.5:
            spread_risk = "high"
        elif float(model_spread) >= 1.2:
            spread_risk = "medium"
        else:
            spread_risk = "low"
        metar_age = runtime_city.get("metar_age_min")
        if metar_age is None:
            stale_risk = "unknown"
        elif float(metar_age) >= 30:
            stale_risk = "high"
        elif float(metar_age) >= 20:
            stale_risk = "medium"
        else:
            stale_risk = "low"
        latest_grade = latest_verification.get("verification_quality_grade")
        runtime_grade = runtime_city.get("source_quality_grade")
        latest_row_id = str(latest_verification.get("row_id") or "")
        source_cause = (
            ", ".join(latest_verification.get("source_conflict_flags_at_issue") or [])
            or runtime_city.get("source_quality_summary")
            or reliability.get("reliability_caution")
            or ""
        )
        evidence_state = "no_verified_rows"
        if latest_verification:
            if latest_row_id.startswith("backfill:"):
                evidence_state = "backfill_only"
            elif any(latest_verification.get(flag) is True for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag", "nearby_supported_flag")):
                evidence_state = "live_support_seen"
            else:
                evidence_state = "live_row_no_positive_support_yet"
        ops_tag = "watch"
        if latest_grade in {"D", "F"} or stale_risk == "high":
            ops_tag = "no-trade"
        elif spread_risk == "high" or runtime_grade in {"C", "D"} or reliability.get("reliability_bucket") == "low":
            ops_tag = "low-trust"
        elif evidence_state == "backfill_only":
            ops_tag = "caution"
        elif evidence_state == "live_support_seen":
            ops_tag = "improving"
        tomorrow_action = action.get("fix_first") or "continue live verification accumulation"
        decision_posture = _decision_posture(ops_tag)
        pilot_status = _pilot_status(upgrade.get("additional_source_needed"))
        operator_summary = (
            f"{ops_tag}: {tomorrow_action}"
            if action.get("fix_first")
            else f"{ops_tag}: watch source quality and verification support"
        )
        rows.append(
            {
                "icao": icao,
                "current_weak_sources": " / ".join(
                    [item for item in [action.get("weak_source"), action.get("secondary_weak_source")] if item]
                ),
                "latest_verification_quality": latest_grade,
                "current_spread_risk": spread_risk,
                "stale_risk": stale_risk,
                "recommended_immediate_fix": action.get("fix_first"),
                "pilot_source_would_help": upgrade.get("additional_source_needed"),
                "runtime_source_quality_grade": runtime_grade,
                "reliability_bucket": reliability.get("reliability_bucket"),
                "usable_verified_sample": reliability.get("usable_verified_sample_size"),
                "ops_tag": ops_tag,
                "source_cause": source_cause,
                "operator_summary": operator_summary,
                "evidence_state": evidence_state,
                "tomorrow_action": tomorrow_action,
                "decision_posture": decision_posture,
                "pilot_status": pilot_status,
                "priority_rank": priority_rank.get(ops_tag, 9),
            }
        )
    rows.sort(key=lambda row: (row.get("priority_rank", 9), row["icao"]))
    return rows


def build_source_alert_rows(
    *,
    watchlist_rows: Sequence[Dict],
    calibration_overconfident_rows: Sequence[Dict],
) -> List[Dict]:
    overconfident_cities = {row["segment_value"] for row in calibration_overconfident_rows if (row.get("overconfidence_rate_after") or 0) > 0}
    alerts = []
    for row in watchlist_rows:
        reasons = []
        if row.get("current_spread_risk") == "high":
            reasons.append("high_spread")
        if row.get("stale_risk") == "high":
            reasons.append("stale_obs")
        if row.get("latest_verification_quality") in {"D", "F"}:
            reasons.append("weak_verified_row")
        if row.get("icao") in overconfident_cities:
            reasons.append("overconfident_city")
        if not reasons:
            continue
        alerts.append(
            {
                "icao": row["icao"],
                "alert_level": "P0" if row["icao"] in P0_WATCHLIST_CITIES else "P1",
                "ops_tag": row.get("ops_tag"),
                "reasons": ",".join(reasons),
                "recommended_immediate_fix": row.get("recommended_immediate_fix"),
                "source_cause": row.get("source_cause"),
                "tomorrow_action": row.get("tomorrow_action"),
            }
        )
    return alerts


def build_verification_completeness_report(
    *,
    verification_rows: Sequence[Dict],
    completeness_rows: Sequence[Dict],
    grade_rows: Sequence[Dict],
) -> str:
    rows = list(verification_rows)
    usable_rows = [row for row in rows if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}]
    live_rows = [row for row in rows if not str(row.get("row_id") or "").startswith("backfill:")]
    backfill_rows = [row for row in rows if str(row.get("row_id") or "").startswith("backfill:")]
    return "\n".join(
        [
            "# Verification completeness report",
            "",
            "## Executive summary",
            f"- Verification rows available: **{len(rows)}**.",
            f"- Live rows: **{len(live_rows)}**. Backfill rows: **{len(backfill_rows)}**.",
            f"- Calibration-usable rows (`A/B/C`): **{len(usable_rows)}**.",
            f"- Current coverage gap is concentrated in **TAF/WU/PWS support** and **peak timing error**.",
            f"- `realized_rain_flag` and `realized_ts_flag` are already complete enough for daily operational verification.",
            "",
            "## Sparse-field analysis",
            render_table(
                ["Field", "Non-null rate", "Cities affected", "Cause", "Fix first"],
                [
                    [
                        row["field_name"],
                        _pct(row["non_null_rate"]),
                        row["cities_affected"] or "-",
                        row["cause"],
                        row["fix_first"],
                    ]
                    for row in completeness_rows
                ],
            ),
            "",
            "## Verification quality grades",
            render_table(
                ["Grade", "Rows", "Rate"],
                [
                    [
                        row["verification_quality_grade"],
                        row["row_count"],
                        _pct(row["row_rate"]),
                    ]
                    for row in grade_rows
                ],
            ),
            "",
            "## Operational rule",
            "- `D/F` rows stay bootstrap/supporting evidence only and should not drive calibration as primary evidence.",
        ]
    ) + "\n"


def build_daily_source_report(
    *,
    runtime_snapshot: Dict,
    verification_rows: Sequence[Dict],
    completeness_rows: Sequence[Dict],
    calibration: Dict[str, object],
    watchlist_rows: Sequence[Dict],
    action_rows: Sequence[Dict],
    source_candidates: Sequence[Dict],
) -> str:
    latest_rows = {}
    for row in verification_rows:
        latest_rows[row["icao"]] = row
    live_rows = [row for row in verification_rows if not str(row.get("row_id") or "").startswith("backfill:")]
    backfill_rows = [row for row in verification_rows if str(row.get("row_id") or "").startswith("backfill:")]
    runtime_cities = (runtime_snapshot or {}).get("cities") or {}
    fragile_today = [
        (icao, row)
        for icao, row in runtime_cities.items()
        if row.get("source_quality_grade") in {"C", "D"} or (row.get("metar_age_min") or 0) >= 30
    ]
    fragile_today = sorted(fragile_today, key=lambda item: (item[1].get("source_quality_grade") or "Z", -(item[1].get("metar_age_min") or 0)))

    city_drift = [row for row in (calibration.get("city_level_confidence_drift") or []) if (row.get("overconfidence_rate_after") or 0) > 0]
    city_drift = sorted(city_drift, key=lambda row: (-(row.get("overconfidence_rate_after") or 0), row.get("segment_value")))[:6]
    pilot_next = [row for row in source_candidates if row.get("pilot_recommendation") == "run pilot"][:3]
    action_p0 = [row for row in action_rows if row.get("severity") == "P0"]
    conflict_cities = sorted(
        [
            (icao, latest_rows.get(icao, {}))
            for icao in latest_rows
            if latest_rows.get(icao, {}).get("source_conflict_flags_at_issue")
        ],
        key=lambda item: -len(item[1].get("source_conflict_flags_at_issue") or []),
    )[:6]
    manual_review_rows = [
        row
        for row in watchlist_rows
        if row.get("latest_verification_quality") in {"D", "F"} or row.get("usable_verified_sample") in (None, 0, 1, 2)
    ]

    top_actions = watchlist_rows[:5]
    return "\n".join(
        [
            "# Source quality daily report",
            "",
            "## Tomorrow operator brief",
            build_morning_brief_v2(
                watchlist_rows=watchlist_rows,
                verification_rows=verification_rows,
                completeness_rows=completeness_rows,
            ),
            "",
            "## Operator summary",
            render_table(
                ["ICAO", "Tag", "Evidence", "Weak sources", "Action"],
                [
                    [
                        row["icao"],
                        row.get("ops_tag"),
                        row.get("evidence_state"),
                        row["current_weak_sources"] or "-",
                        row.get("recommended_immediate_fix") or "-",
                    ]
                    for row in watchlist_rows
                ],
            ),
            "",
            "## Source-fragile cities today",
            render_table(
                ["ICAO", "Runtime quality", "METAR age", "Summary"],
                [
                    [
                        icao,
                        row.get("source_quality_grade"),
                        row.get("metar_age_min"),
                        row.get("source_quality_summary"),
                    ]
                    for icao, row in fragile_today[:8]
                ],
            ),
            "",
            "## Verification accumulation",
            f"- Rows currently stored: **{len(verification_rows)}**.",
            f"- Live rows: **{len(live_rows)}**; backfill rows: **{len(backfill_rows)}**.",
            f"- Calibration-usable rows: **{sum(1 for row in verification_rows if str(row.get('verification_quality_grade') or '').upper() in {'A','B','C'})}**.",
            f"- Sparse leaders: **{', '.join(row['field_name'] for row in completeness_rows[:3])}**.",
            f"- Latest verification rows added are currently concentrated in: **{', '.join(sorted(latest_rows.keys())[:8])}**.",
            "",
            "## Confidence overconfidence watch",
            render_table(
                ["ICAO", "Overconf before", "Overconf after", "Sample", "Caution"],
                [
                    [
                        row["segment_value"],
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        row.get("sample_size"),
                        row.get("reliability_caution"),
                    ]
                    for row in city_drift
                ],
            ),
            "",
            "## Strongest source conflicts",
            render_table(
                ["ICAO", "Latest grade", "Conflict flags"],
                [
                    [
                        icao,
                        row.get("verification_quality_grade"),
                        ", ".join(row.get("source_conflict_flags_at_issue") or []),
                    ]
                    for icao, row in conflict_cities
                ],
            ),
            "",
            "## P0 watchlist",
            render_table(
                ["ICAO", "Tag", "Evidence", "Weak sources", "Latest grade", "Spread risk", "Stale risk", "Pilot", "Immediate fix"],
                [
                    [
                        row["icao"],
                        row.get("ops_tag"),
                        row.get("evidence_state"),
                        row["current_weak_sources"],
                        row["latest_verification_quality"],
                        row["current_spread_risk"],
                        row["stale_risk"],
                        row["pilot_status"],
                        row["recommended_immediate_fix"],
                    ]
                    for row in watchlist_rows
                ],
            ),
            "",
            "## Cities needing manual review",
            render_table(
                ["ICAO", "Weak sources", "Latest grade", "Usable sample", "Immediate fix"],
                [
                    [
                        row["icao"],
                        row["current_weak_sources"],
                        row["latest_verification_quality"],
                        row["usable_verified_sample"],
                        row["recommended_immediate_fix"],
                    ]
                    for row in manual_review_rows
                ],
            ),
            "",
            "## Highest-priority remediation cities",
            render_table(
                ["ICAO", "Weak source", "Failure type", "Fix first"],
                [
                    [
                        row["icao"],
                        row["weak_source"],
                        row["failure_type"],
                        row["fix_first"],
                    ]
                    for row in action_p0
                ],
            ),
            "",
            "## Pilot sources worth activating next",
            render_table(
                ["Source", "Priority", "Recommendation", "Best cities", "Expected uplift"],
                [
                    [
                        row["source_name"],
                        row["priority"],
                        row["pilot_recommendation"],
                        row["best_cities"],
                        row["expected_uplift"],
                    ]
                    for row in pilot_next
                ],
            ),
        ]
    ) + "\n"
