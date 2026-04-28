"""ARCH_TAG: canonical-analysis
ARCH_ROLE: shadow-only model comparison layer for audits and supporting diagnostics; never overrides settlement truth.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple


_MODEL_PRIORITY = {
    "ecmwf_ifs025": 0,
    "gfs_seamless": 1,
    "icon_seamless": 2,
    "jma_msm": 3,
    "cma_grapes_global": 4,
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize_model_pairs(model_maxes: Any) -> List[Tuple[str, float]]:
    if not isinstance(model_maxes, dict):
        return []

    pairs: List[Tuple[str, float]] = []
    for name, value in model_maxes.items():
        clean_value = _safe_float(value)
        if clean_value is None:
            continue
        clean_name = str(name or "").strip()
        if not clean_name:
            continue
        pairs.append((clean_name, round(clean_value, 1)))

    pairs.sort(key=lambda item: (_MODEL_PRIORITY.get(item[0], 99), item[0]))
    return pairs[:4]


def _coerce_model_range(model_range: Any, pairs: List[Tuple[str, float]]) -> Tuple[Optional[float], Optional[float]]:
    if isinstance(model_range, (tuple, list)) and len(model_range) >= 2:
        low = _safe_float(model_range[0])
        high = _safe_float(model_range[1])
        if low is not None and high is not None:
            if low > high:
                low, high = high, low
            return round(low, 1), round(high, 1)

    if not pairs:
        return None, None
    values = [value for _, value in pairs]
    return round(min(values), 1), round(max(values), 1)


def build_model_signal_summary(
    model_maxes: Any,
    *,
    model_avg: Any = None,
    model_range: Any = None,
) -> Dict[str, Any]:
    pairs = _normalize_model_pairs(model_maxes)
    model_count = len(pairs)
    low_c, high_c = _coerce_model_range(model_range, pairs)
    spread_c = None
    if low_c is not None and high_c is not None:
        spread_c = round(high_c - low_c, 1)
    avg_c = _safe_float(model_avg)
    if avg_c is None and pairs:
        avg_c = round(sum(value for _, value in pairs) / len(pairs), 1)
    elif avg_c is not None:
        avg_c = round(avg_c, 1)

    if model_count < 2 or spread_c is None:
        return {
            "model_count": model_count,
            "model_avg_c": avg_c,
            "model_low_c": low_c,
            "model_high_c": high_c,
            "model_spread_c": spread_c,
            "model_agreement": "insufficient",
            "model_divergence": "insufficient",
            "model_confidence_hint": "insufficient_history",
            "summary_short": "данных недостаточно",
            "summary_line": "Модели: данных недостаточно.",
            "models_used": [name for name, _ in pairs],
            "model_pairs": pairs,
        }

    if spread_c < 0.8:
        agreement = "agreement"
        divergence = "low"
        confidence_hint = "supports_current_scenario"
        summary_short = "в целом согласны"
        summary_line = "Модели: в целом согласны."
    elif spread_c < 1.8:
        agreement = "slight_divergence"
        divergence = "slight"
        confidence_hint = "light_caution"
        summary_short = "есть небольшой разброс"
        summary_line = "Модели: есть небольшой разброс."
    else:
        agreement = "notable_divergence"
        divergence = "notable"
        confidence_hint = "caution"
        summary_short = "заметное расхождение, вывод осторожный"
        summary_line = "Модели: заметное расхождение, вывод осторожный."

    return {
        "model_count": model_count,
        "model_avg_c": avg_c,
        "model_low_c": low_c,
        "model_high_c": high_c,
        "model_spread_c": spread_c,
        "model_agreement": agreement,
        "model_divergence": divergence,
        "model_confidence_hint": confidence_hint,
        "summary_short": summary_short,
        "summary_line": summary_line,
        "models_used": [name for name, _ in pairs],
        "model_pairs": pairs,
    }


def shape_confidence_band_with_model_signal(base_band: str, model_summary: Dict[str, Any]) -> str:
    band = str(base_band or "unknown")
    divergence = str(model_summary.get("model_divergence") or "")
    if divergence == "notable":
        if band == "high":
            return "medium"
        if band == "medium":
            return "low"
    if divergence == "slight" and band == "high":
        return "medium"
    return band


def build_model_signal_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        summary = build_model_signal_summary(
            city_row.get("model_maxes"),
            model_avg=city_row.get("model_max_avg"),
            model_range=(
                city_row.get("model_range_low_c"),
                city_row.get("model_range_high_c"),
            ),
        )
        rows.append(
            {
                "icao": city_row.get("icao"),
                "city": city_row.get("name") or city_row.get("city"),
                "model_count": summary.get("model_count"),
                "model_avg_c": summary.get("model_avg_c"),
                "model_low_c": summary.get("model_low_c"),
                "model_high_c": summary.get("model_high_c"),
                "model_spread_c": summary.get("model_spread_c"),
                "model_agreement": summary.get("model_agreement"),
                "model_divergence": summary.get("model_divergence"),
                "model_confidence_hint": summary.get("model_confidence_hint"),
                "summary_line": summary.get("summary_line"),
                "models_used": ", ".join(summary.get("models_used") or []),
                "temperature_truth_contract_status": city_row.get("temperature_truth_contract_status"),
                "temperature_truth_status": city_row.get("temperature_truth_status"),
                "temperature_alert_status": city_row.get("temperature_alert_status"),
                "market_reference_max_c": city_row.get("market_reference_max_c"),
                "settlement_source_max_c": city_row.get("wu_history_summary_max_c") or city_row.get("market_reference_max_c"),
                "canonical_max_c": city_row.get("temperature_truth_max_c"),
                "confidence": city_row.get("confidence"),
            }
        )

    def _severity_rank(row: Dict[str, object]) -> int:
        divergence = str(row.get("model_divergence") or "")
        if divergence == "notable":
            return 0
        if divergence == "slight":
            return 1
        if divergence == "low":
            return 2
        return 3

    rows.sort(key=lambda row: (_severity_rank(row), str(row.get("icao") or "")))
    return rows


def render_model_signal_layer_report(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    agreement = sum(1 for row in rows if row.get("model_agreement") == "agreement")
    slight = sum(1 for row in rows if row.get("model_agreement") == "slight_divergence")
    notable = sum(1 for row in rows if row.get("model_agreement") == "notable_divergence")
    insufficient = sum(1 for row in rows if row.get("model_agreement") == "insufficient")

    lines = [
        "# Model Signal Layer",
        "",
        "- Этот слой только объясняет сценарий и мягко формирует confidence; settlement truth остаётся главным.",
        f"- Городов: {len(rows)}",
        f"- Модели в целом согласны: {agreement}",
        f"- Есть небольшой разброс: {slight}",
        f"- Есть заметное расхождение: {notable}",
        f"- Данных недостаточно: {insufficient}",
        "",
        "| ICAO | City | Spread | Summary | Truth |",
        "|---|---|---:|---|---|",
    ]
    for row in rows:
        spread = row.get("model_spread_c")
        spread_text = "—" if spread is None else f"{float(spread):.1f}°C"
        lines.append(
            "| {icao} | {city} | {spread} | {summary} | {truth} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                spread=spread_text,
                summary=row.get("summary_line") or "Модели: данных недостаточно.",
                truth=row.get("temperature_truth_contract_status") or row.get("temperature_truth_status") or "—",
            )
        )
    return "\n".join(lines) + "\n"


def render_model_agreement_audit(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)

    def _section(title: str, wanted: str) -> List[str]:
        section_rows = [row for row in rows if row.get("model_agreement") == wanted]
        lines = [f"## {title}", ""]
        if not section_rows:
            lines.append("- Нет городов в этой группе.")
            lines.append("")
            return lines
        for row in section_rows:
            spread = row.get("model_spread_c")
            spread_text = "—" if spread is None else f"{float(spread):.1f}°C"
            lines.append(
                "- {icao} {city}: {summary} Spread {spread}. Truth `{truth}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    summary=row.get("summary_line") or "Модели: данных недостаточно.",
                    spread=spread_text,
                    truth=row.get("temperature_truth_contract_status") or row.get("temperature_truth_status") or "—",
                )
            )
        lines.append("")
        return lines

    lines = [
        "# Model Agreement Audit",
        "",
        "- Settlement/source truth всегда главнее model layer.",
        "- Model layer только помогает объяснить сценарий и снижает уверенность при заметном разбросе.",
        "",
    ]
    lines.extend(_section("Модели согласны", "agreement"))
    lines.extend(_section("Есть небольшой разброс", "slight_divergence"))
    lines.extend(_section("Есть заметное расхождение", "notable_divergence"))
    lines.extend(_section("Истории по моделям недостаточно", "insufficient"))
    return "\n".join(lines).rstrip() + "\n"
