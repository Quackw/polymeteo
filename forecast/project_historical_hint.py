"""ARCH_TAG: live
ARCH_ROLE: shared historical/backtest support layer for card narration, /pm diagnostics, and nightly audits; never overrides settlement truth.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from project_paths import BASE_DIR

CITY_HISTORY_PROFILE_PATH = (
    BASE_DIR / "reports" / "analysis" / "polymeteo_city_disposition_table.csv"
)
_CITY_HISTORY_PROFILE_CACHE: Dict[str, Any] = {"mtime_ns": None, "rows": {}}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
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


def load_city_history_profiles() -> Dict[str, Dict[str, str]]:
    path = CITY_HISTORY_PROFILE_PATH
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return {}

    if _CITY_HISTORY_PROFILE_CACHE["mtime_ns"] == mtime_ns:
        return dict(_CITY_HISTORY_PROFILE_CACHE["rows"])

    rows: Dict[str, Dict[str, str]] = {}
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                icao = str(row.get("icao") or "").strip().upper()
                if icao:
                    rows[icao] = dict(row)
    except OSError:
        rows = {}

    _CITY_HISTORY_PROFILE_CACHE["mtime_ns"] = mtime_ns
    _CITY_HISTORY_PROFILE_CACHE["rows"] = rows
    return dict(rows)


def get_city_history_profile(snapshot: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    override = snapshot.get("historical_profile_override")
    if isinstance(override, dict) and override:
        return dict(override)

    icao = str(snapshot.get("icao") or "").strip().upper()
    if not icao:
        return None
    return load_city_history_profiles().get(icao)


def _confidence_band(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"high", "medium", "low"}:
        return text
    score = _safe_float(value)
    if score is None:
        return "unknown"
    if score >= 75:
        return "high"
    if score >= 60:
        return "medium"
    return "low"


def _conclusion_class(text: Any) -> str:
    clean = str(text or "").strip()
    if clean == "Температура будет расти.":
        return "rise"
    if clean == "Температура будет стоять на месте.":
        return "flat"
    if clean == "Температура может слегка добрать, но сильного роста не видно.":
        return "weak_lift"
    return "unknown"


def _history_quality_from_profile(profile: Dict[str, Any]) -> str:
    station_day_n = _safe_int(profile.get("station_day_n")) or 0
    reliability = str(profile.get("statistical_reliability") or "").strip().lower()
    stability = str(profile.get("stability_status") or "").strip().lower()
    confidence_status = str(profile.get("confidence_status") or "").strip().lower()
    trust_level = str(profile.get("trust_level") or "").strip().lower()

    if station_day_n < 3:
        return "insufficient"
    if reliability in {"", "low", "insufficient_data"}:
        return "insufficient"
    if confidence_status in {"miscalibrated", "insufficient_data"} and station_day_n < 6:
        return "weak"
    if stability in {"insufficient_data", "fragile"}:
        return "weak"
    if station_day_n >= 6 and reliability == "medium" and trust_level in {"medium", "high"}:
        return "usable"
    if station_day_n >= 5 and reliability == "medium":
        return "usable"
    return "weak"


def _pattern_bias_from_profile(profile: Dict[str, Any], history_quality: str) -> str:
    if history_quality == "insufficient":
        return "insufficient"

    signal_status = str(profile.get("signal_status") or "").strip().lower()
    stability = str(profile.get("stability_status") or "").strip().lower()
    worst_peak_regime = str(profile.get("worst_peak_regime") or "").strip().lower()
    confidence_status = str(profile.get("confidence_status") or "").strip().lower()
    contract_hit_rate = _safe_float(profile.get("contract_hit_rate")) or 0.0
    closeout_consistency = _safe_float(profile.get("closeout_consistency")) or 0.0

    late_day_fragile = worst_peak_regime == "past_peak_or_locked"
    stable_or_mixed = stability in {"stable", "mixed"}
    clean_growth_history = (
        stable_or_mixed
        and not late_day_fragile
        and confidence_status not in {"miscalibrated", "insufficient_data"}
        and signal_status in {"last_better", "best_better"}
        and contract_hit_rate >= 0.7
    )
    weak_lift_history = (
        stable_or_mixed
        and signal_status in {"last_better", "best_better"}
        and contract_hit_rate >= 0.55
    )

    if clean_growth_history:
        return "rise"
    if late_day_fragile or closeout_consistency >= 0.45:
        if weak_lift_history and closeout_consistency < 0.7:
            return "weak_lift"
        return "hold"
    if weak_lift_history:
        return "weak_lift"
    if signal_status == "roughly_equal":
        return "hold"
    return "hold"


def _relation_to_live(pattern_bias: str, live_class: str) -> str:
    if pattern_bias == "insufficient" or live_class == "unknown":
        return "insufficient"
    if live_class == "rise" and pattern_bias in {"hold", "weak_lift"}:
        return "warning"
    if live_class in {"flat", "weak_lift"} and pattern_bias == "rise":
        return "warning"
    if live_class == "flat" and pattern_bias == "weak_lift":
        return "neutral"
    return "supports"


def _pattern_line(pattern_bias: str, profile: Dict[str, Any]) -> str:
    closeout_consistency = _safe_float(profile.get("closeout_consistency")) or 0.0
    if pattern_bias == "rise":
        return "✅ похожие дни чаще ещё растут."
    if pattern_bias == "weak_lift":
        return "📊 обычно добирает слабо."
    if closeout_consistency >= 0.55:
        return "📊 исторически день тянется к удержанию."
    return "📊 чаще стоит на месте."


def _warning_line(pattern_bias: str, live_class: str) -> str:
    if live_class == "rise":
        return "⚠️ сильный рост здесь по истории встречается редко."
    if pattern_bias == "rise":
        return "⚠️ по истории день иногда тянется сильнее."
    return "⚠️ история здесь спорит с текущим live-сценарием."


def _infer_live_class_from_trade_row(row: Dict[str, Any]) -> str:
    truth_status = str(row.get("temperature_truth_contract_status") or row.get("temperature_truth_status") or "").strip()
    if truth_status == "blocked_by_source_mismatch":
        return "flat"

    proxy_max = _safe_float(row.get("day_max"))
    market_reference = _safe_float(row.get("market_reference_max_c"))
    predicted_max = _safe_float(row.get("predicted_max"))
    anchor = market_reference if truth_status in {"market_confirmed", "pending_confirmation"} and market_reference is not None else proxy_max
    if anchor is None or predicted_max is None:
        return "unknown"

    upside = round(predicted_max - anchor, 1)
    if upside > 1.0:
        return "rise"
    if upside > 0.3:
        return "weak_lift"
    return "flat"


def build_historical_hint_summary(
    snapshot: Optional[Dict[str, Any]] = None,
    *,
    scenario: Optional[Dict[str, Any]] = None,
    profile: Optional[Dict[str, Any]] = None,
    conclusion: Any = None,
    confidence_band: Any = None,
    truth_status: Any = None,
) -> Dict[str, Any]:
    snap = dict(snapshot or {})
    hist_profile = dict(profile or get_city_history_profile(snap) or {})
    if not hist_profile:
        return {
            "status": "insufficient_history",
            "relation_to_live": "insufficient",
            "pattern_bias": "insufficient",
            "pattern_quality": "insufficient",
            "summary_line": "🟦 данных недостаточно.",
            "show_in_card": True,
            "show_in_pm": False,
            "station_day_n": 0,
            "reliability": "missing",
        }

    live_conclusion = conclusion
    if live_conclusion is None and scenario is not None:
        live_conclusion = scenario.get("conclusion")
    live_class = _conclusion_class(live_conclusion)

    band = _confidence_band(confidence_band)
    if band == "unknown" and scenario is not None:
        band = _confidence_band(scenario.get("confidence_band"))

    truth = str(truth_status or "").strip().lower()
    if not truth and scenario is not None:
        truth = str(scenario.get("market_truth_mode") or "").strip().lower()

    history_quality = _history_quality_from_profile(hist_profile)
    pattern_bias = _pattern_bias_from_profile(hist_profile, history_quality)
    relation = _relation_to_live(pattern_bias, live_class)
    station_day_n = _safe_int(hist_profile.get("station_day_n")) or 0
    reliability = str(hist_profile.get("statistical_reliability") or "").strip().lower() or "missing"

    if truth in {"source_mismatch", "blocked_by_source_mismatch"}:
        return {
            "status": "insufficient_history",
            "relation_to_live": "insufficient",
            "pattern_bias": pattern_bias,
            "pattern_quality": history_quality,
            "summary_line": "🟦 данных недостаточно.",
            "show_in_card": True,
            "show_in_pm": False,
            "station_day_n": station_day_n,
            "reliability": reliability,
        }

    if history_quality in {"insufficient", "weak"}:
        return {
            "status": "insufficient_history",
            "relation_to_live": "insufficient",
            "pattern_bias": pattern_bias,
            "pattern_quality": history_quality,
            "summary_line": "🟦 данных недостаточно.",
            "show_in_card": True,
            "show_in_pm": False,
            "station_day_n": station_day_n,
            "reliability": reliability,
        }

    if band == "low" and relation == "warning":
        return {
            "status": "insufficient_history",
            "relation_to_live": "insufficient",
            "pattern_bias": pattern_bias,
            "pattern_quality": history_quality,
            "summary_line": "🟦 данных недостаточно.",
            "show_in_card": True,
            "show_in_pm": False,
            "station_day_n": station_day_n,
            "reliability": reliability,
        }

    if relation == "warning":
        summary_line = _warning_line(pattern_bias, live_class)
        status = "warning"
        show_in_pm = True
    else:
        summary_line = _pattern_line(pattern_bias, hist_profile)
        status = "supports"
        show_in_pm = True

    return {
        "status": status,
        "relation_to_live": relation,
        "pattern_bias": pattern_bias,
        "pattern_quality": history_quality,
        "summary_line": summary_line,
        "show_in_card": True,
        "show_in_pm": show_in_pm,
        "station_day_n": station_day_n,
        "reliability": reliability,
        "stability_status": str(hist_profile.get("stability_status") or "").strip().lower(),
        "signal_status": str(hist_profile.get("signal_status") or "").strip().lower(),
        "worst_peak_regime": str(hist_profile.get("worst_peak_regime") or "").strip().lower(),
        "confidence_status": str(hist_profile.get("confidence_status") or "").strip().lower(),
        "contract_hit_rate": _safe_float(hist_profile.get("contract_hit_rate")),
        "closeout_consistency": _safe_float(hist_profile.get("closeout_consistency")),
        "trust_level": str(hist_profile.get("trust_level") or "").strip().lower(),
    }


def build_historical_hint_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    profiles = load_city_history_profiles()
    for city_row in list(trade_feed_payload.get("cities") or []):
        icao = str(city_row.get("icao") or "").strip().upper()
        profile = profiles.get(icao)
        summary = build_historical_hint_summary(
            {"icao": icao, "historical_profile_override": profile},
            conclusion={
                "rise": "Температура будет расти.",
                "weak_lift": "Температура может слегка добрать, но сильного роста не видно.",
                "flat": "Температура будет стоять на месте.",
            }.get(_infer_live_class_from_trade_row(city_row), ""),
            confidence_band=city_row.get("confidence"),
            truth_status=city_row.get("temperature_truth_contract_status") or city_row.get("temperature_truth_status"),
        )
        rows.append(
            {
                "icao": icao,
                "city": city_row.get("name") or city_row.get("city") or icao,
                "station_day_n": summary.get("station_day_n"),
                "statistical_reliability": summary.get("reliability"),
                "stability_status": summary.get("stability_status"),
                "signal_status": summary.get("signal_status"),
                "worst_peak_regime": summary.get("worst_peak_regime"),
                "confidence_status": summary.get("confidence_status"),
                "contract_hit_rate": summary.get("contract_hit_rate"),
                "closeout_consistency": summary.get("closeout_consistency"),
                "truth_status": city_row.get("temperature_truth_contract_status") or city_row.get("temperature_truth_status"),
                "temperature_alert_status": city_row.get("temperature_alert_status"),
                "confidence": city_row.get("confidence"),
                "live_class": _infer_live_class_from_trade_row(city_row),
                "pattern_bias": summary.get("pattern_bias"),
                "pattern_quality": summary.get("pattern_quality"),
                "relation_to_live": summary.get("relation_to_live"),
                "summary_line": summary.get("summary_line"),
                "show_in_card": summary.get("show_in_card"),
                "show_in_pm": summary.get("show_in_pm"),
            }
        )

    rank = {"warning": 0, "supports": 1, "insufficient": 2}
    rows.sort(key=lambda row: (rank.get(str(row.get("relation_to_live") or ""), 9), str(row.get("icao") or "")))
    return rows


def render_historical_hint_calibration_report(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    support_count = sum(1 for row in rows if row.get("relation_to_live") == "supports")
    warning_count = sum(1 for row in rows if row.get("relation_to_live") == "warning")
    insufficient_count = sum(1 for row in rows if row.get("relation_to_live") == "insufficient")
    usable_count = sum(1 for row in rows if row.get("pattern_quality") == "usable")
    lines = [
        "# Historical Hint Calibration",
        "",
        "- Historical hint остаётся support-layer: он помогает читать сценарий, но не меняет settlement truth.",
        f"- Городов: {len(rows)}",
        f"- Поддерживает live-сценарий: {support_count}",
        f"- Даёт warning против live: {warning_count}",
        f"- Данных недостаточно: {insufficient_count}",
        f"- usable backtest-профилей: {usable_count}",
        "",
        "| ICAO | City | Pattern | Relation | Hint | Truth |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {pattern} | {relation} | {hint} | {truth} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                pattern=row.get("pattern_bias") or "—",
                relation=row.get("relation_to_live") or "—",
                hint=row.get("summary_line") or "🟦 данных недостаточно.",
                truth=row.get("truth_status") or "—",
            )
        )
    return "\n".join(lines) + "\n"


def render_city_hist_pattern_map(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    lines = [
        "# City Historical Pattern Map",
        "",
        "- Карта показывает, к какому историческому паттерну тяготеет каждый город и достаточно ли истории, чтобы это показывать в карточке.",
        "",
    ]
    for row in rows:
        quality = str(row.get("pattern_quality") or "insufficient")
        pattern = str(row.get("pattern_bias") or "insufficient")
        lines.append(
            "- {icao} {city}: `{pattern}` / `{quality}` — {hint}".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                pattern=pattern,
                quality=quality,
                hint=row.get("summary_line") or "🟦 данных недостаточно.",
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_backtest_support_audit(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    warning_rows = [row for row in rows if row.get("relation_to_live") == "warning"]
    insufficient_rows = [row for row in rows if row.get("relation_to_live") == "insufficient"]
    support_rows = [row for row in rows if row.get("relation_to_live") == "supports"]

    lines = [
        "# Backtest Support Audit",
        "",
        "- Исторический хвост показывается только там, где backtest-профиль уже хотя бы usable.",
        "- Если история шумная или слабая, карточка честно пишет `данных недостаточно`.",
        "",
        f"- Support-случаи: {len(support_rows)}",
        f"- Warning-случаи: {len(warning_rows)}",
        f"- Audit-only / insufficient: {len(insufficient_rows)}",
        "",
        "## Warning against live",
        "",
    ]
    if not warning_rows:
        lines.append("- Нет городов, где backtest сейчас спорит с live настолько сильно, чтобы это показывать warning-строкой.")
    else:
        for row in warning_rows:
            lines.append(
                "- {icao} {city}: {hint} Truth `{truth}`, live `{live_class}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    hint=row.get("summary_line") or "⚠️ история спорит с live.",
                    truth=row.get("truth_status") or "—",
                    live_class=row.get("live_class") or "—",
                )
            )
    lines.extend(["", "## Audit-only / weak history", ""])
    if not insufficient_rows:
        lines.append("- Нет городов в этой группе.")
    else:
        for row in insufficient_rows:
            lines.append(
                "- {icao} {city}: n={n}, reliability={reliability}, hint `{hint}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    n=row.get("station_day_n") or 0,
                    reliability=row.get("statistical_reliability") or "—",
                    hint=row.get("summary_line") or "🟦 данных недостаточно.",
                )
            )
    lines.append("")
    return "\n".join(lines)
