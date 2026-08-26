#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.telegram_weather_card import build_telegram_weather_card  # noqa: E402
from scripts.build_global_card_audit import (  # noqa: E402
    _build_representative_scenarios,
    _build_supported_city_snapshots,
)


REPORTS_DIR = ROOT / "reports" / "analysis"
RUNTIME_TRADE_FEED = ROOT / "runtime" / "polytrade_signals.json"

CALIBRATION_MD = REPORTS_DIR / "reasoning_confidence_calibration.md"
CASES_CSV = REPORTS_DIR / "reasoning_confidence_cases.csv"
MISFIT_MD = REPORTS_DIR / "confidence_misfit_register.md"
PATTERNS_MD = REPORTS_DIR / "city_reasoning_patterns.md"


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_trade_feed_rows() -> List[Dict[str, Any]]:
    if not RUNTIME_TRADE_FEED.exists():
        return []
    payload = json.loads(RUNTIME_TRADE_FEED.read_text(encoding="utf-8"))
    return list(payload.get("cities") or [])


def _supported_snapshot_map() -> Dict[str, Dict[str, Any]]:
    return {row["icao"]: row for row in _build_supported_city_snapshots()}


def _overlay_trade_row(base_snapshot: Dict[str, Any], row: Dict[str, Any]) -> Dict[str, Any]:
    snapshot = dict(base_snapshot)

    def maybe_set(snapshot_key: str, row_key: str) -> None:
        value = row.get(row_key)
        if value is not None:
            snapshot[snapshot_key] = value

    maybe_set("temperature_c", "current_temp")
    maybe_set("day_max_c", "day_max")
    maybe_set("forecast_max_c", "predicted_max")
    maybe_set("next_level_target_c", "next_level_target_c")
    maybe_set("confidence", "confidence")
    maybe_set("temperature_phase", "temperature_phase")
    maybe_set("market_reference_max_c", "market_reference_max_c")
    maybe_set("market_reference_bucket", "market_reference_bucket")
    maybe_set("market_reference_source", "market_reference_source")
    maybe_set("market_reference_status", "market_reference_status")
    maybe_set("market_reference_finalized", "market_reference_finalized")
    maybe_set("temperature_truth_max_c", "temperature_truth_max_c")
    maybe_set("temperature_truth_status", "temperature_truth_status")
    maybe_set("temperature_truth_contract_status", "temperature_truth_contract_status")
    maybe_set("temperature_decision_ladder", "temperature_decision_ladder")
    maybe_set("temperature_alert_status", "temperature_alert_status")
    maybe_set("temperature_source_divergence_status", "temperature_source_divergence_status")
    maybe_set("temperature_truth_watchlist", "temperature_truth_watchlist")
    maybe_set("confidence_reason", "confidence_reason")

    snapshot["model_max_avg"] = row.get("model_max_avg")
    low = _safe_float(row.get("model_range_low_c"))
    high = _safe_float(row.get("model_range_high_c"))
    if low is not None and high is not None:
        snapshot["model_max_range"] = [low, high]
    if row.get("model_maxes") is not None:
        snapshot["model_maxes"] = dict(row.get("model_maxes") or {})

    phase = str(snapshot.get("temperature_phase") or "")
    if phase in {"closing_day", "past_peak"}:
        snapshot["past_peak"] = True
        snapshot["closeout_mode"] = True
        snapshot["peak_locked"] = True
    elif phase:
        snapshot["past_peak"] = False
        snapshot["closeout_mode"] = False

    return snapshot


def _reasoning_sentences(reasoning: str) -> List[str]:
    chunks = re.split(r"(?<=[.!?])\s+", str(reasoning or "").strip())
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def _conclusion_class(conclusion: str) -> str:
    if conclusion == "Температура будет расти.":
        return "rise"
    if conclusion == "Температура будет стоять на месте.":
        return "flat"
    if conclusion == "Температура может слегка добрать, но сильного роста не видно.":
        return "weak_lift"
    return "unknown"


def _reasoning_class(reasoning: str) -> str:
    text = (reasoning or "").lower()
    if any(
        phrase in text
        for phrase in (
            "день рабочим",
            "ход пока не сломан",
            "есть запас",
            "локальный ход вверх ещё держится",
        )
    ):
        return "rise"
    if any(
        phrase in text
        for phrase in (
            "запас вверх уже короткий",
            "небольшой запас вверх остаётся",
            "сильное ускорение отсюда выглядит маловероятным",
        )
    ):
        return "weak_lift"
    if any(
        phrase in text
        for phrase in (
            "не показывает чистого импульса вверх",
            "лучше не считать финальным",
            "не делают сценарий сильным",
            "лучше держать осторожным",
            "уже позади",
        )
    ):
        return "flat"
    return "unknown"


def _reasoning_relation(reasoning: str, conclusion: str) -> str:
    reasoning_clean = (reasoning or "").strip().rstrip(".").lower()
    conclusion_clean = (conclusion or "").strip().rstrip(".").lower()
    if conclusion_clean and conclusion_clean in reasoning_clean:
        return "too_similar"

    r_class = _reasoning_class(reasoning)
    c_class = _conclusion_class(conclusion)
    if r_class == "unknown" or c_class == "unknown":
        return "unclear"
    if r_class == c_class:
        return "aligned"
    if {r_class, c_class} == {"flat", "weak_lift"}:
        return "mild_tension"
    return "divergent"


def _primary_group(snapshot: Dict[str, Any], card: Dict[str, Any]) -> Tuple[str, List[str]]:
    scenario = card["scenario"]
    tags: List[str] = []
    truth = str(scenario.get("market_truth_mode") or "")
    if truth == "source_mismatch":
        tags.append("source-divergent")
    if scenario.get("confidence_band") == "low":
        tags.append("low-confidence")
    if scenario.get("near_cap_flag") or scenario.get("post_peak_flag"):
        tags.append("near-peak/closeout")
    if scenario.get("sun_state") in {"strong", "moderate"} and scenario.get("cloud_block_state") in {"open", "light"}:
        tags.append("clear/sunny")
    if scenario.get("day_regime") in {"cloud_suppressed", "wet_suppressed", "mixed", "wind_limited"}:
        tags.append("cloudy/mixed")

    conclusion_class = _conclusion_class(card["conclusion"])
    if conclusion_class == "weak_lift":
        tags.append("weak-rise")
    elif conclusion_class == "flat":
        tags.append("flat/standstill")

    primary = tags[0] if tags else "mixed/other"
    return primary, tags or ["mixed/other"]


def _confidence_issues(card: Dict[str, Any]) -> List[str]:
    scenario = card["scenario"]
    band = str(scenario.get("confidence_band") or "")
    truth_mode = str(scenario.get("market_truth_mode") or "")
    notes = set(scenario.get("confidence_notes") or [])
    issues: List[str] = []

    if truth_mode == "source_mismatch" and band != "low":
        issues.append("confidence_too_high_for_source_mismatch")
    if truth_mode in {"proxy_only", "pending_confirmation"} and band == "high":
        issues.append("confidence_too_high_for_unconfirmed_max")
    if band == "low" and card["conclusion"] == "Температура будет расти.":
        issues.append("low_confidence_allows_hard_rise")
    if "model_divergence_notable" in notes and band == "high":
        issues.append("model_divergence_not_reflected")
    if "range_hint_tension" in notes and band == "high":
        issues.append("range_tension_not_reflected")
    return issues


def _card_issues(snapshot: Dict[str, Any], card: Dict[str, Any]) -> List[str]:
    issues = _confidence_issues(card)
    reasoning = str(card.get("reasoning") or "")
    sentences = _reasoning_sentences(reasoning)
    relation = _reasoning_relation(reasoning, str(card.get("conclusion") or ""))

    if len(sentences) < 2:
        issues.append("reasoning_too_short")
    if len(sentences) > 3:
        issues.append("reasoning_too_long")
    if len(reasoning) > 320:
        issues.append("reasoning_too_dense")
    if relation == "too_similar":
        issues.append("reasoning_repeats_conclusion")
    elif relation == "divergent":
        issues.append("reasoning_conclusion_divergence")

    if card["conclusion"] == "Температура будет расти." and "не показывает чистого импульса вверх" in reasoning.lower():
        issues.append("rise_reasoning_too_negative")
    if card["conclusion"] == "Температура будет стоять на месте." and "ход пока не сломан" in reasoning.lower():
        issues.append("flat_reasoning_too_bullish")
    if card["conclusion"] == "Температура может слегка добрать, но сильного роста не видно." and "лучше не считать финальным" not in reasoning.lower():
        truth_mode = str(card["scenario"].get("market_truth_mode") or "")
        if truth_mode in {"proxy_only", "pending_confirmation"} and "без подтверждения по рыночному источнику" not in reasoning.lower():
            issues.append("weak_lift_missing_truth_caution")
    return issues


def _status_for_row(issues: List[str]) -> str:
    if not issues:
        return "stable"
    if any(
        issue in issues
        for issue in (
            "confidence_too_high_for_source_mismatch",
            "confidence_too_high_for_unconfirmed_max",
            "reasoning_conclusion_divergence",
        )
    ):
        return "watch"
    return "needs_tuning"


def _build_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    supported_map = _supported_snapshot_map()
    live_rows = {str(row.get("icao") or "").upper(): row for row in _load_trade_feed_rows()}

    for icao, base_snapshot in supported_map.items():
        source_type = "supported-live"
        snapshot = base_snapshot
        if icao in live_rows:
            snapshot = _overlay_trade_row(base_snapshot, live_rows[icao])
        card = build_telegram_weather_card(snapshot, mode="standard")
        primary_group, groups = _primary_group(snapshot, card)
        issues = _card_issues(snapshot, card)
        diagnostics = card["scenario"].get("support_diagnostics") or {}
        model_summary = diagnostics.get("model_summary") or {}
        range_shadow = diagnostics.get("range_shadow") or {}
        reasoning = str(card.get("reasoning") or "")
        rows.append(
            {
                "sample_id": icao,
                "sample_type": source_type,
                "icao": icao,
                "city": snapshot.get("city_name") or icao,
                "primary_group": primary_group,
                "groups": "|".join(groups),
                "truth_mode": card["scenario"].get("market_truth_mode"),
                "truth_status": card["scenario"].get("market_truth_status"),
                "confidence_raw": snapshot.get("confidence"),
                "confidence_band": card["scenario"].get("confidence_band"),
                "confidence_notes": "|".join(card["scenario"].get("confidence_notes") or []),
                "reasoning": reasoning,
                "reasoning_sentence_count": len(_reasoning_sentences(reasoning)),
                "reasoning_relation": _reasoning_relation(reasoning, card["conclusion"]),
                "conclusion": card["conclusion"],
                "model_divergence": model_summary.get("model_divergence"),
                "model_spread_c": model_summary.get("model_spread_c"),
                "range_state": range_shadow.get("range_state"),
                "range_relation": diagnostics.get("range_relation"),
                "issues": "|".join(issues),
                "status": _status_for_row(issues),
            }
        )

    for idx, snapshot in enumerate(_build_representative_scenarios(), start=1):
        card = build_telegram_weather_card(snapshot, mode="standard")
        primary_group, groups = _primary_group(snapshot, card)
        issues = _card_issues(snapshot, card)
        diagnostics = card["scenario"].get("support_diagnostics") or {}
        model_summary = diagnostics.get("model_summary") or {}
        range_shadow = diagnostics.get("range_shadow") or {}
        reasoning = str(card.get("reasoning") or "")
        rows.append(
            {
                "sample_id": f"rep-{idx:02d}",
                "sample_type": "representative-fixture",
                "icao": snapshot.get("icao"),
                "city": snapshot.get("city_name") or snapshot.get("icao"),
                "primary_group": primary_group,
                "groups": "|".join(groups),
                "truth_mode": card["scenario"].get("market_truth_mode"),
                "truth_status": card["scenario"].get("market_truth_status"),
                "confidence_raw": snapshot.get("confidence"),
                "confidence_band": card["scenario"].get("confidence_band"),
                "confidence_notes": "|".join(card["scenario"].get("confidence_notes") or []),
                "reasoning": reasoning,
                "reasoning_sentence_count": len(_reasoning_sentences(reasoning)),
                "reasoning_relation": _reasoning_relation(reasoning, card["conclusion"]),
                "conclusion": card["conclusion"],
                "model_divergence": model_summary.get("model_divergence"),
                "model_spread_c": model_summary.get("model_spread_c"),
                "range_state": range_shadow.get("range_state"),
                "range_relation": diagnostics.get("range_relation"),
                "issues": "|".join(issues),
                "status": _status_for_row(issues),
            }
        )

    rows.sort(key=lambda row: (row["sample_type"], str(row["icao"]), str(row["city"])))
    return rows


def _write_csv(rows: List[Dict[str, Any]]) -> None:
    fieldnames = [
        "sample_id",
        "sample_type",
        "icao",
        "city",
        "primary_group",
        "groups",
        "truth_mode",
        "truth_status",
        "confidence_raw",
        "confidence_band",
        "confidence_notes",
        "reasoning",
        "reasoning_sentence_count",
        "reasoning_relation",
        "conclusion",
        "model_divergence",
        "model_spread_c",
        "range_state",
        "range_relation",
        "issues",
        "status",
    ]
    with CASES_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_calibration_report(rows: List[Dict[str, Any]]) -> None:
    status_counts = Counter(str(row["status"]) for row in rows)
    band_counts = Counter(str(row["confidence_band"]) for row in rows)
    relation_counts = Counter(str(row["reasoning_relation"]) for row in rows)
    issue_counts = Counter()
    for row in rows:
        for issue in str(row["issues"] or "").split("|"):
            if issue:
                issue_counts[issue] += 1

    lines = [
        "# Reasoning & Confidence Calibration",
        "",
        "- Audit покрывает supported live cities и representative fixtures по разным режимам дня.",
        f"- Всего sample rows: {len(rows)}",
        f"- Stable: {status_counts.get('stable', 0)}",
        f"- Needs tuning: {status_counts.get('needs_tuning', 0)}",
        f"- Watch: {status_counts.get('watch', 0)}",
        "",
        "## Confidence bands",
        "",
        f"- High: {band_counts.get('high', 0)}",
        f"- Medium: {band_counts.get('medium', 0)}",
        f"- Low: {band_counts.get('low', 0)}",
        "",
        "## Reasoning relation to conclusion",
        "",
        f"- Aligned: {relation_counts.get('aligned', 0)}",
        f"- Mild tension: {relation_counts.get('mild_tension', 0)}",
        f"- Too similar: {relation_counts.get('too_similar', 0)}",
        f"- Divergent: {relation_counts.get('divergent', 0)}",
        "",
        "## Main calibration rules",
        "",
        "- Reasoning держится в 2–3 коротких предложениях и объясняет путь к выводу вместо его повтора.",
        "- Confidence не может оставаться высокой при `proxy_only`, `pending_confirmation`, `source_mismatch` или заметном support-layer tension.",
        "- Model divergence и range tension только понижают confidence; settlement truth остаётся главным.",
        "- Similar regimes now reuse one vocabulary family, so suppressed / mixed / near-cap дни читаются ровнее между городами.",
        "",
        "## Most frequent issues",
        "",
    ]
    if not issue_counts:
        lines.append("- Существенных misfit-случаев после калибровки не осталось.")
    else:
        for issue, count in issue_counts.most_common(8):
            lines.append(f"- `{issue}`: {count}")
    lines.append("")
    CALIBRATION_MD.write_text("\n".join(lines), encoding="utf-8")


def _write_misfit_register(rows: List[Dict[str, Any]]) -> None:
    misfits = [row for row in rows if row["issues"]]
    lines = [
        "# Confidence Misfit Register",
        "",
        "- В этот список попадают только случаи, где confidence или reasoning ещё выглядят неровно.",
        "",
    ]
    if not misfits:
        lines.append("- Существенных misfit-случаев не найдено.")
        lines.append("")
        MISFIT_MD.write_text("\n".join(lines), encoding="utf-8")
        return

    for row in misfits:
        lines.extend(
            [
                f"## {row['icao']} {row['city']} ({row['sample_type']})",
                "",
                f"- Group: `{row['primary_group']}`",
                f"- Confidence: raw `{row['confidence_raw']}` -> band `{row['confidence_band']}`",
                f"- Truth: `{row['truth_mode']}` / `{row['truth_status']}`",
                f"- Reasoning: {row['reasoning']}",
                f"- Conclusion: {row['conclusion']}",
                f"- Issues: `{row['issues']}`",
                "",
            ]
        )
    MISFIT_MD.write_text("\n".join(lines), encoding="utf-8")


def _write_patterns_report(rows: List[Dict[str, Any]]) -> None:
    group_rows: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        group_rows[str(row["primary_group"] or "mixed/other")].append(row)

    lines = [
        "# City Reasoning Patterns",
        "",
        "- Группы нужны, чтобы похожие погодные режимы звучали одинаково по структуре и тону.",
        "",
    ]

    for group in sorted(group_rows):
        subset = group_rows[group]
        band_counts = Counter(str(row["confidence_band"]) for row in subset)
        first_sentence_counts = Counter(
            _reasoning_sentences(str(row["reasoning"] or ""))[0] if _reasoning_sentences(str(row["reasoning"] or "")) else "—"
            for row in subset
        )
        lines.extend(
            [
                f"## {group}",
                "",
                f"- Samples: {len(subset)}",
                f"- Confidence split: high {band_counts.get('high', 0)}, medium {band_counts.get('medium', 0)}, low {band_counts.get('low', 0)}",
                "- Common reasoning openings:",
            ]
        )
        for sentence, count in first_sentence_counts.most_common(3):
            lines.append(f"  - `{sentence}` ({count})")
        lines.append("- Example cities:")
        for row in subset[:4]:
            lines.append(f"  - {row['icao']} {row['city']}: {row['conclusion']}")
        lines.append("")

    PATTERNS_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    rows = _build_rows()
    _write_csv(rows)
    _write_calibration_report(rows)
    _write_misfit_register(rows)
    _write_patterns_report(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
