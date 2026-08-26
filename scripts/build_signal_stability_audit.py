#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forecast.project_model_signal import build_model_signal_summary  # noqa: E402
from forecast.project_range_hint import build_range_hint  # noqa: E402
from core.telegram_weather_card import build_telegram_weather_card, render_telegram_weather_card  # noqa: E402
from scripts.build_global_card_audit import _build_supported_city_snapshots  # noqa: E402


REPORTS_DIR = ROOT / "reports" / "analysis"
RUNTIME_TRADE_FEED = ROOT / "runtime" / "polytrade_signals.json"

CITY_MD_PATH = REPORTS_DIR / "signal_stability_by_city.md"
CITY_CSV_PATH = REPORTS_DIR / "signal_stability_by_city.csv"
DRIFT_CASES_PATH = REPORTS_DIR / "signal_drift_cases.md"
GROUP_CONSISTENCY_PATH = REPORTS_DIR / "city_group_consistency.md"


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
    maybe_set("temperature_truth_bucket", "temperature_truth_bucket")
    maybe_set("temperature_truth_source", "temperature_truth_source")
    maybe_set("temperature_truth_status", "temperature_truth_status")
    maybe_set("temperature_truth_contract_status", "temperature_truth_contract_status")
    maybe_set("temperature_decision_ladder", "temperature_decision_ladder")
    maybe_set("temperature_alert_status", "temperature_alert_status")
    maybe_set("temperature_source_divergence_c", "temperature_source_divergence_c")
    maybe_set("temperature_source_divergence_status", "temperature_source_divergence_status")
    maybe_set("temperature_truth_watchlist", "temperature_truth_watchlist")
    maybe_set("temperature_truth_reason", "temperature_truth_reason")
    maybe_set("temperature_hard_max_alert_allowed", "temperature_hard_max_alert_allowed")

    snapshot["model_max_avg"] = row.get("model_max_avg")
    low = _safe_float(row.get("model_range_low_c"))
    high = _safe_float(row.get("model_range_high_c"))
    if low is not None and high is not None:
        snapshot["model_max_range"] = [low, high]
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


def _model_shadow(row: Dict[str, Any]) -> Dict[str, Any]:
    return build_model_signal_summary(
        row.get("model_maxes"),
        model_avg=row.get("model_max_avg"),
        model_range=(row.get("model_range_low_c"), row.get("model_range_high_c")),
    )


def _range_shadow(row: Dict[str, Any]) -> Dict[str, Any]:
    return build_range_hint(
        proxy_max_c=row.get("day_max"),
        forecast_max_c=row.get("predicted_max"),
        market_reference_max_c=row.get("market_reference_max_c"),
        next_level_c=row.get("next_level_target_c"),
        truth_status=row.get("temperature_truth_contract_status"),
        alert_status=row.get("temperature_alert_status"),
        decision_ladder=row.get("temperature_decision_ladder"),
        confidence=row.get("confidence"),
        temperature_phase=row.get("temperature_phase"),
    )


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
    if any(phrase in text for phrase in ("может дотянуться выше", "окно для добора пока живое", "ещё может расти", "ещё есть запас", "текущий ход пока держится")):
        return "rise"
    if any(phrase in text for phrase in ("небольшой запас вверх", "слегка добрать", "ограниченный хвост", "место для роста", "небольшой хвост")):
        return "weak_lift"
    if any(phrase in text for phrase in ("почти упёрся", "дальше важнее удержание", "новый рост маловероятен", "день нейтральным", "хрупкий", "быстрый рост без улучшения фона не виден", "идёт к закрытию", "источники спорят")):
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


def _range_class(range_state: str) -> str:
    return {
        "soft_rise": "rise",
        "weak_lift": "weak_lift",
        "flat": "flat",
        "neutral": "flat",
    }.get(str(range_state or ""), "unknown")


def _group_tags(snapshot: Dict[str, Any], card: Dict[str, Any]) -> Tuple[str, List[str]]:
    scenario = card["scenario"]
    tags: List[str] = []
    truth = str(snapshot.get("temperature_truth_contract_status") or "")
    if truth == "blocked_by_source_mismatch":
        tags.append("source-divergent")
    if scenario.get("confidence_band") == "low":
        tags.append("low-confidence")
    if scenario.get("near_cap_flag") or scenario.get("post_peak_flag") or str(snapshot.get("temperature_phase") or "") in {"closing_day", "past_peak"}:
        tags.append("near-peak/closeout")
    if scenario.get("sun_state") in {"strong", "moderate"} and scenario.get("cloud_block_state") in {"open", "light"}:
        tags.append("clear/sunny")
    if scenario.get("cloud_block_state") in {"moderate", "material"} or scenario.get("day_regime") in {"mixed", "cloud_suppressed", "wet_suppressed"}:
        tags.append("cloudy/mixed")

    conclusion_class = _conclusion_class(card["conclusion"])
    if conclusion_class == "weak_lift":
        tags.append("weak-rise")
    elif conclusion_class == "flat":
        tags.append("flat/standstill")

    primary = tags[0] if tags else "mixed/other"
    return primary, tags or ["mixed/other"]


def _settlement_logic_state(row: Dict[str, Any]) -> str:
    truth = str(row.get("temperature_truth_contract_status") or "")
    alert = str(row.get("temperature_alert_status") or "")
    divergence = str(row.get("temperature_source_divergence_status") or "")
    hard_allowed = bool(row.get("temperature_hard_max_alert_allowed"))
    if truth == "blocked_by_source_mismatch" and divergence != "aligned" and not hard_allowed:
        return "stable_block"
    if truth == "pending_confirmation" and alert == "pending_settlement_confirmation" and not hard_allowed:
        return "stable_pending"
    if truth == "display_only" and alert == "proxy_observation_only" and not hard_allowed:
        return "stable_proxy_only"
    if truth == "market_confirmed" and hard_allowed:
        return "stable_confirmed"
    return "check"


def _issues_for_city(row: Dict[str, Any], card: Dict[str, Any], model_shadow: Dict[str, Any], range_shadow: Dict[str, Any]) -> List[str]:
    issues: List[str] = []
    truth = str(row.get("temperature_truth_contract_status") or "")
    relation = _reasoning_relation(card["reasoning"], card["conclusion"])
    if relation == "too_similar":
        issues.append("reasoning_vs_conclusion_too_similar")
    elif relation == "divergent":
        issues.append("reasoning_vs_conclusion_divergent")

    if truth in {"display_only", "pending_confirmation", "blocked_by_source_mismatch"} and range_shadow.get("range_state") != "neutral":
        issues.append("range_hint_too_bold_for_truth_state")
    range_class = _range_class(str(range_shadow.get("range_state") or ""))
    conclusion_class = _conclusion_class(card["conclusion"])
    if truth == "market_confirmed" and range_class not in {"unknown", conclusion_class}:
        issues.append("range_hint_vs_conclusion_tension")
    elif truth in {"display_only", "pending_confirmation"} and range_class == "flat" and conclusion_class in {"rise", "weak_lift"}:
        issues.append("range_hint_more_cautious_than_card")
    if truth == "market_confirmed" and model_shadow.get("model_divergence") == "notable":
        issues.append("model_spread_high_on_confirmed_city")
    if _settlement_logic_state(row) == "check":
        issues.append("settlement_logic_needs_check")

    rendered = render_telegram_weather_card(card["raw_snapshot"], mode="standard")
    if card.get("historical_hint_visible") and "<b>Исторический хвост:</b>" not in rendered:
        issues.append("historical_hint_missing")
    if not card.get("historical_hint_visible") and "<b>Исторический хвост:</b>" in rendered:
        issues.append("historical_hint_should_be_hidden")
    if "<b>Почему:</b>" not in rendered:
        issues.append("reasoning_missing")
    return issues


def _support_layer_value(row: Dict[str, Any], model_shadow: Dict[str, Any], range_shadow: Dict[str, Any]) -> str:
    truth = str(row.get("temperature_truth_contract_status") or "")
    conclusion_class = _conclusion_class(build_telegram_weather_card(_overlay_trade_row(_supported_snapshot_map()[str(row.get("icao") or "")], row), mode="standard")["conclusion"])
    range_class = _range_class(str(range_shadow.get("range_state") or ""))
    if truth == "blocked_by_source_mismatch":
        return "audit_only"
    if truth in {"display_only", "pending_confirmation"}:
        return "shadow_only"
    if model_shadow.get("model_divergence") == "notable":
        return "audit_only"
    if range_class == conclusion_class and range_shadow.get("range_state") in {"soft_rise", "weak_lift", "flat"}:
        return "helpful_shadow"
    return "mixed_shadow"


def _stability_status(row: Dict[str, Any], issues: List[str]) -> str:
    truth = str(row.get("temperature_truth_contract_status") or "")
    major_issues = {
        "reasoning_vs_conclusion_divergent",
        "settlement_logic_needs_check",
        "range_hint_vs_conclusion_tension",
        "range_hint_too_bold_for_truth_state",
        "model_spread_high_on_confirmed_city",
    }
    if truth == "market_confirmed" and not issues:
        return "stable"
    if truth == "market_confirmed" and any(issue in major_issues for issue in issues):
        return "watch"
    if truth in {"display_only", "pending_confirmation"} and not issues:
        return "shadow_only"
    if truth in {"display_only", "pending_confirmation"} and all(issue == "range_hint_more_cautious_than_card" for issue in issues):
        return "shadow_only"
    if truth == "blocked_by_source_mismatch":
        return "watch"
    return "watch"


def build_city_rows() -> List[Dict[str, Any]]:
    trade_rows = {str(row.get("icao") or ""): row for row in _load_trade_feed_rows()}
    base_rows = _supported_snapshot_map()
    city_rows: List[Dict[str, Any]] = []

    for icao in sorted(base_rows):
        base_snapshot = base_rows[icao]
        trade_row = trade_rows.get(icao, {})
        snapshot = _overlay_trade_row(base_snapshot, trade_row)
        card = build_telegram_weather_card(snapshot, mode="standard")
        model_shadow = _model_shadow(trade_row)
        range_shadow = _range_shadow(trade_row)
        primary_group, tags = _group_tags(snapshot, card)
        issues = _issues_for_city(trade_row, card, model_shadow, range_shadow)
        city_rows.append(
            {
                "icao": icao,
                "city": snapshot.get("city_name"),
                "primary_group": primary_group,
                "group_tags": "; ".join(tags),
                "truth_status": trade_row.get("temperature_truth_contract_status"),
                "settlement_logic_state": _settlement_logic_state(trade_row),
                "proxy_max_c": trade_row.get("day_max"),
                "market_reference_max_c": trade_row.get("market_reference_max_c"),
                "settlement_source_max_c": trade_row.get("wu_history_summary_max_c") or trade_row.get("market_reference_max_c"),
                "confidence": trade_row.get("confidence"),
                "card_confidence_band": card["scenario"].get("confidence_band"),
                "reasoning": card["reasoning"],
                "reasoning_class": _reasoning_class(card["reasoning"]),
                "conclusion": card["conclusion"],
                "conclusion_class": _conclusion_class(card["conclusion"]),
                "reasoning_relation": _reasoning_relation(card["reasoning"], card["conclusion"]),
                "model_agreement": model_shadow.get("model_agreement"),
                "model_divergence": model_shadow.get("model_divergence"),
                "model_spread_c": model_shadow.get("model_spread_c"),
                "range_state": range_shadow.get("range_state"),
                "range_hint": range_shadow.get("range_hint"),
                "support_layer_value": _support_layer_value(trade_row, model_shadow, range_shadow),
                "issues": "; ".join(issues),
                "stability_status": _stability_status(trade_row, issues),
                "recommendation": (
                    "leave_as_is"
                    if _stability_status(trade_row, issues) == "stable"
                    else "keep_shadow_only"
                    if _stability_status(trade_row, issues) == "shadow_only"
                    else "watch_and_tighten"
                ),
            }
        )

    return city_rows


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _render_city_report(rows: List[Dict[str, Any]]) -> str:
    status_counts = Counter(str(row["stability_status"]) for row in rows)
    group_counts = Counter(str(row["primary_group"]) for row in rows)
    issue_counts = Counter()
    for row in rows:
        for issue in [part.strip() for part in str(row["issues"]).split(";") if part.strip()]:
            issue_counts[issue] += 1

    lines = [
        "# Signal Stability By City",
        "",
        f"- Городов: {len(rows)}",
        f"- Stable: {status_counts.get('stable', 0)}",
        f"- Shadow-only: {status_counts.get('shadow_only', 0)}",
        f"- Watch: {status_counts.get('watch', 0)}",
        "",
        "## Primary groups",
        "",
    ]
    for group, count in sorted(group_counts.items()):
        lines.append(f"- {group}: {count}")
    lines.extend(["", "## Main drift signals", ""])
    if not issue_counts:
        lines.append("- Явных drift-case не найдено.")
    else:
        for issue, count in issue_counts.most_common():
            lines.append(f"- {issue}: {count}")
    lines.extend(["", "## Per-city view", "", "| ICAO | City | Group | Truth | Confidence | Model | Range | Conclusion | Stability | Recommendation |", "|---|---|---|---|---|---|---|---|---|---|"])
    for row in rows:
        lines.append(
            "| {icao} | {city} | {group} | {truth} | {conf} / {band} | {model} ({spread}) | {range_state} | {conclusion} | {stability} | {rec} |".format(
                icao=row["icao"],
                city=row["city"],
                group=row["primary_group"],
                truth=row["truth_status"],
                conf=row["confidence"],
                band=row["card_confidence_band"],
                model=row["model_agreement"],
                spread=row["model_spread_c"],
                range_state=row["range_state"],
                conclusion=row["conclusion"],
                stability=row["stability_status"],
                rec=row["recommendation"],
            )
        )
    lines.append("")
    return "\n".join(lines)


def _render_drift_cases(rows: List[Dict[str, Any]]) -> str:
    lines = ["# Signal Drift Cases", ""]
    drift_rows = [row for row in rows if row["issues"]]
    if not drift_rows:
        lines.append("- Drift cases не обнаружены.")
        lines.append("")
        return "\n".join(lines)

    for row in drift_rows:
        lines.extend(
            [
                f"## {row['icao']} {row['city']}",
                "",
                f"- Truth: `{row['truth_status']}`",
                f"- Groups: `{row['group_tags']}`",
                f"- Reasoning: {row['reasoning']}",
                f"- Conclusion: {row['conclusion']}",
                f"- Model: `{row['model_agreement']}` spread `{row['model_spread_c']}`",
                f"- Range: `{row['range_state']}` -> {row['range_hint']}",
                f"- Issues: {row['issues']}",
                f"- Recommendation: `{row['recommendation']}`",
                "",
            ]
        )
    return "\n".join(lines)


def _render_group_consistency(rows: List[Dict[str, Any]]) -> str:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        for group in [part.strip() for part in str(row["group_tags"]).split(";") if part.strip()]:
            grouped[group].append(row)

    lines = ["# City Group Consistency", ""]
    for group in sorted(grouped):
        subset = grouped[group]
        city_list = ", ".join(str(row["icao"]) for row in subset)
        conclusion_counts = Counter(str(row["conclusion_class"]) for row in subset)
        range_counts = Counter(str(row["range_state"]) for row in subset)
        model_counts = Counter(str(row["model_agreement"]) for row in subset)
        stability_counts = Counter(str(row["stability_status"]) for row in subset)
        lines.extend(
            [
                f"## {group}",
                "",
                f"- Cities: {city_list}",
                f"- Conclusion pattern: {dict(conclusion_counts)}",
                f"- Range pattern: {dict(range_counts)}",
                f"- Model pattern: {dict(model_counts)}",
                f"- Stability: {dict(stability_counts)}",
            ]
        )

        notes: List[str] = []
        if group == "source-divergent":
            notes.append("Truth contract already does the right thing: cities stay blocked and range remains neutral.")
        if group == "low-confidence":
            notes.append("Confidence stays appropriately soft; support layers should remain shadow-only here.")
        if group in {"clear/sunny", "weak-rise"} and stability_counts.get("stable", 0) >= 1:
            notes.append("This is the cleanest area for future canary checks because output stays readable without extra layers.")
        if any("watch" == row["stability_status"] for row in subset):
            notes.append("This group still has drift cases worth tightening before any richer support wording returns.")
        if not notes:
            notes.append("Group behavior is broadly consistent on the current snapshot.")
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    rows = build_city_rows()
    _write_csv(CITY_CSV_PATH, rows)
    CITY_MD_PATH.write_text(_render_city_report(rows), encoding="utf-8")
    DRIFT_CASES_PATH.write_text(_render_drift_cases(rows), encoding="utf-8")
    GROUP_CONSISTENCY_PATH.write_text(_render_group_consistency(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
