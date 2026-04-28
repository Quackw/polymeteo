from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only cloud timing diagnostics for Tmax/Tmin reasoning.

Cloud amount alone is not enough. For Tmax the key question is whether cloud
arrives before, during, or after the heating peak. For Tmin the key question is
whether cloud caps the pre-dawn cooling window.
"""

import csv
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence


CLOUD_TIMING_LAYER_PATH = Path("reports/analysis/cloud_timing_layer.md")
CLOUD_TIMING_CASES_PATH = Path("reports/analysis/cloud_timing_cases.csv")


def summarize_day_cloud_timing(
    observations: Sequence[Dict[str, Any]],
    *,
    peak_hour_local: float = 14.0,
) -> Dict[str, Any]:
    """Summarize cloud timing around the daytime heating peak."""
    rows = _normalized_cloud_rows(observations)
    pre_peak = _avg_for_window(rows, peak_hour_local - 4.0, peak_hour_local - 1.0)
    at_peak = _avg_for_window(rows, peak_hour_local - 1.0, peak_hour_local + 1.0)
    post_peak = _avg_for_window(rows, peak_hour_local + 1.0, peak_hour_local + 4.0)
    full_day = _avg_present(row["cloud_cover_pct"] for row in rows)

    scenario = classify_day_cloud_timing(
        pre_peak_cloud=pre_peak,
        peak_cloud=at_peak,
        post_peak_cloud=post_peak,
    )
    return {
        "cloud_timing_type": scenario,
        "pre_peak_cloud_pct": _round(pre_peak),
        "peak_cloud_pct": _round(at_peak),
        "post_peak_cloud_pct": _round(post_peak),
        "day_avg_cloud_pct": _round(full_day),
        "tmax_effect": day_cloud_tmax_effect(scenario),
        "reasoning_hint": cloud_timing_reasoning_hint(scenario, market="tmax"),
    }


def summarize_night_cloud_timing(observations: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize cloud timing for a Tmin / cold-window market."""
    rows = _normalized_cloud_rows(observations)
    evening = _avg_for_wrapped_window(rows, 20.0, 23.99)
    cold_core = _avg_for_wrapped_window(rows, 0.0, 5.99)
    pre_dawn = _avg_for_wrapped_window(rows, 4.0, 7.0)
    full_night = _avg_present(row["cloud_cover_pct"] for row in rows)

    scenario = classify_night_cloud_timing(
        evening_cloud=evening,
        cold_core_cloud=cold_core,
        pre_dawn_cloud=pre_dawn,
    )
    return {
        "cloud_timing_type": scenario,
        "evening_cloud_pct": _round(evening),
        "cold_core_cloud_pct": _round(cold_core),
        "pre_dawn_cloud_pct": _round(pre_dawn),
        "night_avg_cloud_pct": _round(full_night),
        "tmin_effect": night_cloud_tmin_effect(scenario),
        "reasoning_hint": cloud_timing_reasoning_hint(scenario, market="tmin"),
    }


def classify_day_cloud_timing(
    *,
    pre_peak_cloud: Optional[float],
    peak_cloud: Optional[float],
    post_peak_cloud: Optional[float],
) -> str:
    if _present_count(pre_peak_cloud, peak_cloud, post_peak_cloud) < 2:
        return "cloud_timing_unknown"
    pre = _fallback(pre_peak_cloud, peak_cloud, post_peak_cloud)
    peak = _fallback(peak_cloud, pre_peak_cloud, post_peak_cloud)
    post = _fallback(post_peak_cloud, peak_cloud, pre_peak_cloud)

    if peak >= 70.0:
        return "peak_capped"
    if pre >= 65.0 and peak <= 40.0:
        return "late_release"
    if pre <= 35.0 and peak >= 55.0:
        return "clouds_arrive_at_peak"
    if pre <= 35.0 and peak <= 35.0 and post <= 45.0:
        return "clean_heating_window"
    if peak <= 45.0 and post >= 65.0:
        return "post_peak_clouds"
    return "mixed_cloud_timing"


def classify_night_cloud_timing(
    *,
    evening_cloud: Optional[float],
    cold_core_cloud: Optional[float],
    pre_dawn_cloud: Optional[float],
) -> str:
    if _present_count(evening_cloud, cold_core_cloud, pre_dawn_cloud) < 2:
        return "night_cloud_timing_unknown"
    evening = _fallback(evening_cloud, cold_core_cloud, pre_dawn_cloud)
    core = _fallback(cold_core_cloud, pre_dawn_cloud, evening_cloud)
    dawn = _fallback(pre_dawn_cloud, cold_core_cloud, evening_cloud)

    if core >= 70.0 or dawn >= 75.0:
        return "cloud_capped_night"
    if evening >= 65.0 and dawn <= 35.0:
        return "late_clear_cooling"
    if evening <= 35.0 and dawn >= 65.0:
        return "late_cloud_block"
    if core <= 30.0 and dawn <= 35.0:
        return "radiative_open_night"
    return "mixed_night_clouds"


def day_cloud_tmax_effect(scenario: str) -> str:
    return {
        "clean_heating_window": "supports_tmax",
        "late_release": "supports_late_recovery",
        "peak_capped": "suppresses_tmax",
        "clouds_arrive_at_peak": "caps_peak",
        "post_peak_clouds": "little_tmax_damage",
        "mixed_cloud_timing": "uncertain",
        "cloud_timing_unknown": "insufficient_data",
    }.get(scenario, "uncertain")


def night_cloud_tmin_effect(scenario: str) -> str:
    return {
        "radiative_open_night": "supports_lower_tmin",
        "late_clear_cooling": "supports_late_cooling",
        "cloud_capped_night": "keeps_tmin_higher",
        "late_cloud_block": "blocks_predawn_cooling",
        "mixed_night_clouds": "uncertain",
        "night_cloud_timing_unknown": "insufficient_data",
    }.get(scenario, "uncertain")


def cloud_timing_reasoning_hint(scenario: str, *, market: str) -> str:
    if market == "tmin":
        return {
            "radiative_open_night": "облака не держат предрассветное охлаждение; Tmin может уйти к нижней части диапазона",
            "late_clear_cooling": "если крышка уходит к рассвету, холод может добрать поздно",
            "cloud_capped_night": "облачная крышка держит тепло и режет глубину ночного провала",
            "late_cloud_block": "облака пришли в ключевое окно и могут остановить охлаждение перед минимумом",
            "mixed_night_clouds": "облачность рваная; Tmin лучше держать осторожным диапазоном",
            "night_cloud_timing_unknown": "по облачности не хватает данных; не усиливаем Tmin-вывод",
        }.get(scenario, "облачный вклад неясен")
    return {
        "clean_heating_window": "окно прогрева открыто вокруг пика; облака не режут Tmax",
        "late_release": "утренний тормоз может смениться поздним добором после прояснения",
        "peak_capped": "облака стоят в ключевое окно и ограничивают верхушку дня",
        "clouds_arrive_at_peak": "облака приходят в момент пика и могут срезать верх",
        "post_peak_clouds": "облака приходят поздно; для уже собранного Tmax вред небольшой",
        "mixed_cloud_timing": "облачность рваная; вывод по Tmax должен быть осторожным",
        "cloud_timing_unknown": "по времени облаков не хватает данных; не усиливаем Tmax-вывод",
    }.get(scenario, "облачный вклад неясен")


def build_cloud_timing_case_rows() -> List[Dict[str, Any]]:
    cases = [
        ("clean_heating_window", "tmax", [{"hour": 10, "cloud": 10}, {"hour": 13, "cloud": 20}, {"hour": 16, "cloud": 25}]),
        ("peak_capped", "tmax", [{"hour": 10, "cloud": 25}, {"hour": 14, "cloud": 85}, {"hour": 17, "cloud": 70}]),
        ("late_release", "tmax", [{"hour": 10, "cloud": 90}, {"hour": 14, "cloud": 30}, {"hour": 17, "cloud": 25}]),
        ("radiative_open_night", "tmin", [{"hour": 22, "cloud": 10}, {"hour": 3, "cloud": 15}, {"hour": 6, "cloud": 20}]),
        ("cloud_capped_night", "tmin", [{"hour": 22, "cloud": 80}, {"hour": 3, "cloud": 85}, {"hour": 6, "cloud": 90}]),
        ("late_clear_cooling", "tmin", [{"hour": 22, "cloud": 85}, {"hour": 3, "cloud": 45}, {"hour": 6, "cloud": 20}]),
    ]
    rows: List[Dict[str, Any]] = []
    for expected, market, observations in cases:
        normalized = [{"local_hour": row["hour"], "cloud_cover_pct": row["cloud"]} for row in observations]
        summary = summarize_night_cloud_timing(normalized) if market == "tmin" else summarize_day_cloud_timing(normalized)
        rows.append(
            {
                "case": expected,
                "market": market,
                "detected": summary["cloud_timing_type"],
                "effect": summary.get("tmin_effect") or summary.get("tmax_effect"),
                "reasoning_hint": summary["reasoning_hint"],
            }
        )
    return rows


def render_cloud_timing_layer_doc() -> str:
    lines = [
        "# Cloud Timing Layer",
        "",
        "Дата: 2026-04-26",
        "",
        "Cloud amount is not enough. The layer asks when cloud matters.",
        "",
        "## Tmax timing",
        "",
        "- `clean_heating_window`: clouds stay low before and during peak; supports Tmax.",
        "- `peak_capped`: clouds sit over the heating peak; suppresses Tmax.",
        "- `late_release`: morning cap breaks by peak; late recovery is possible.",
        "- `clouds_arrive_at_peak`: morning is open but peak gets capped.",
        "- `post_peak_clouds`: clouds arrive after max is mostly collected.",
        "",
        "## Tmin timing",
        "",
        "- `radiative_open_night`: cold-core and pre-dawn windows are open; supports lower Tmin.",
        "- `cloud_capped_night`: cloud cover holds heat through the cold window.",
        "- `late_clear_cooling`: evening cap breaks before dawn; late cooling can continue.",
        "- `late_cloud_block`: open evening gets capped near dawn; Tmin downside is limited.",
        "",
        "## Use",
        "",
        "This is a support diagnostic. It can shape reasoning, confidence, and cards, but it must not override settlement truth.",
    ]
    return "\n".join(lines) + "\n"


def write_cloud_timing_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    cases = build_cloud_timing_case_rows()
    cases_path = root / CLOUD_TIMING_CASES_PATH
    layer_path = root / CLOUD_TIMING_LAYER_PATH
    _write_csv(cases_path, cases)
    layer_path.parent.mkdir(parents=True, exist_ok=True)
    layer_path.write_text(render_cloud_timing_layer_doc(), encoding="utf-8")
    return {"cases": cases_path, "layer": layer_path}


def _normalized_cloud_rows(observations: Sequence[Dict[str, Any]]) -> List[Dict[str, float]]:
    rows: List[Dict[str, float]] = []
    for row in observations:
        hour = _extract_local_hour(row)
        cloud = _extract_cloud_cover(row)
        if hour is None or cloud is None:
            continue
        rows.append({"local_hour": hour % 24.0, "cloud_cover_pct": max(0.0, min(100.0, cloud))})
    return rows


def _extract_cloud_cover(row: Dict[str, Any]) -> Optional[float]:
    for key in ("cloud_cover_pct", "cloud_cover", "cloud", "avg_cloud_cover_pct"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    oktas = _safe_float(row.get("cloud_oktas"))
    if oktas is not None:
        return round(max(0.0, min(8.0, oktas)) / 8.0 * 100.0, 1)
    return cloud_cover_from_code(str(row.get("cloud_code") or row.get("sky") or ""))


def cloud_cover_from_code(code: str) -> Optional[float]:
    code = str(code or "").strip().upper()
    if not code or code == "M":
        return None
    if code in {"CLR", "SKC", "NSC", "NCD", "CAVOK"}:
        return 0.0
    if code == "FEW":
        return 20.0
    if code == "SCT":
        return 45.0
    if code == "BKN":
        return 75.0
    if code in {"OVC", "VV", "X"}:
        return 100.0
    return None


def _extract_local_hour(row: Dict[str, Any]) -> Optional[float]:
    for key in ("local_hour", "hour_local", "hour"):
        value = _safe_float(row.get(key))
        if value is not None:
            return value
    text = str(row.get("local_time") or row.get("timestamp_local") or "").strip()
    if not text:
        return None
    try:
        if "T" in text:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.hour + dt.minute / 60.0
        match = text.split()[-2 if text.endswith((" CET", " CEST")) else -1]
        hour, minute = match.split(":", 1)[:2]
        return float(hour) + float(minute) / 60.0
    except Exception:
        return None


def _avg_for_window(rows: Sequence[Dict[str, float]], start: float, end: float) -> Optional[float]:
    values = [row["cloud_cover_pct"] for row in rows if start <= row["local_hour"] <= end]
    return _avg_present(values)


def _avg_for_wrapped_window(rows: Sequence[Dict[str, float]], start: float, end: float) -> Optional[float]:
    if start <= end:
        values = [row["cloud_cover_pct"] for row in rows if start <= row["local_hour"] <= end]
    else:
        values = [row["cloud_cover_pct"] for row in rows if row["local_hour"] >= start or row["local_hour"] <= end]
    return _avg_present(values)


def _avg_present(values: Iterable[Optional[float]]) -> Optional[float]:
    present = [float(value) for value in values if value is not None]
    return mean(present) if present else None


def _present_count(*values: Optional[float]) -> int:
    return sum(value is not None for value in values)


def _fallback(*values: Optional[float]) -> float:
    for value in values:
        if value is not None:
            return float(value)
    return 50.0


def _round(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 1)


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else ["case", "market", "detected", "effect", "reasoning_hint"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


__all__ = [
    "build_cloud_timing_case_rows",
    "classify_day_cloud_timing",
    "classify_night_cloud_timing",
    "cloud_cover_from_code",
    "cloud_timing_reasoning_hint",
    "day_cloud_tmax_effect",
    "night_cloud_tmin_effect",
    "summarize_day_cloud_timing",
    "summarize_night_cloud_timing",
    "write_cloud_timing_outputs",
]

