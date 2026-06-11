from __future__ import annotations

import ast
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class CityReplySemanticBlocks:
    temperature_trend: Optional[str]
    peak_outlook: Optional[str]
    confidence_signal: Optional[str]
    freshness_signal: Optional[str]
    risk_signal: Optional[str]
    stability_signal: Optional[str]
    market_alignment_signal: Optional[str]
    expert_note: Optional[str]
    ltac_note: Optional[str]
    normal_reason_lines: Tuple[str, ...]
    detailed_key_signal_lines: Tuple[str, ...]
    detailed_safety_lines: Tuple[str, ...]
    detailed_expert_lines: Tuple[str, ...]


def round_half_up(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_int(value) -> Optional[int]:
    if value in (None, "", "?"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def numeric_model_spread(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lo = safe_float(value[0])
        hi = safe_float(value[1])
        if lo is None or hi is None:
            return None
        return hi - lo
    return safe_float(value)


def pct(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(value * 100.0, 2)


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def metric_or_blank(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return ""
    return f"{value:.{digits}f}"


def load_station_thresholds(repo_root: Path) -> Dict[str, List[float]]:
    source = (repo_root / "polymeteo_unified.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "STATIONS":
                    thresholds: Dict[str, List[float]] = {}
                    if not isinstance(node.value, ast.Dict):
                        continue
                    for key_node, value_node in zip(node.value.keys, node.value.values):
                        if not isinstance(key_node, ast.Constant) or not isinstance(value_node, ast.Dict):
                            continue
                        icao = str(key_node.value)
                        for station_key_node, station_value_node in zip(value_node.keys, value_node.values):
                            if not isinstance(station_key_node, ast.Constant):
                                continue
                            if station_key_node.value != "alert_thresholds":
                                continue
                            thresholds[icao] = list(ast.literal_eval(station_value_node))
                            break
                    return thresholds
    raise RuntimeError("STATIONS not found in polymeteo_unified.py")


def outcome_label_for_temp(temp: Optional[float], thresholds: Sequence[float]) -> Optional[str]:
    if temp is None or not thresholds:
        return None
    rounded = round_half_up(temp)
    sorted_thresholds = sorted(float(item) for item in thresholds)
    min_val = int(sorted_thresholds[0] - 0.5)
    max_val = int(sorted_thresholds[-1] + 0.5)
    if rounded <= min_val:
        return f"≤{min_val}"
    if rounded >= max_val:
        return f"≥{max_val}"
    return str(rounded)


def confidence_bucket(confidence: Optional[float]) -> str:
    if confidence is None:
        return "unknown"
    if confidence < 55:
        return "<55"
    if confidence < 65:
        return "55-64"
    if confidence < 75:
        return "65-74"
    return "75+"


def model_range_bucket(model_range: Optional[float]) -> str:
    if model_range is None:
        return "unknown"
    if model_range <= 1.0:
        return "narrow_<=1.0"
    if model_range <= 2.0:
        return "medium_1.0_2.0"
    return "wide_>2.0"


def freshness_bucket(age_min: Optional[float]) -> str:
    if age_min is None:
        return "unknown"
    if age_min <= 20:
        return "fresh"
    if age_min <= 60:
        return "aging"
    return "stale"


def normalize_reason_line(line: Optional[str]) -> Optional[str]:
    if not line:
        return None
    text = str(line).strip()
    replacements = {
        "market vs we": "рынок и наш сценарий",
        "рынок vs мы": "рынок и наш сценарий",
        "airport update": "обновление аэропорта",
        "airport source": "источник аэропорта",
        "publish blocked": "публикация заблокирована",
        "external nowcast": "внешний nowcast",
        "max": "максимум дня",
    }
    lowered = text.lower()
    for old, new in replacements.items():
        lowered = lowered.replace(old, new)
    lowered = lowered.replace("  ", " ").strip(" .")
    return lowered


def dedupe_keep_order(items: Iterable[Optional[str]]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def build_semantic_blocks(snapshot_row: Dict, daily_row: Dict) -> CityReplySemanticBlocks:
    reasons = []
    if snapshot_row.get("decisionreason"):
        reasons.append(snapshot_row.get("decisionreason"))
    if daily_row.get("decision_reason"):
        reasons.append(daily_row.get("decision_reason"))
    if snapshot_row.get("consensusstatus"):
        reasons.append(f"consensus: {snapshot_row.get('consensusstatus')}")
    if snapshot_row.get("nowcaststatus"):
        reasons.append(f"nowcast: {snapshot_row.get('nowcaststatus')}")
    if snapshot_row.get("boundaryriskstatus"):
        reasons.append(f"boundary risk: {snapshot_row.get('boundaryriskstatus')}")
    if daily_row.get("boundary_risk_summary"):
        reasons.append(daily_row.get("boundary_risk_summary"))

    normalized_reasons = dedupe_keep_order(normalize_reason_line(item) for item in reasons)
    normal_reason_lines = tuple(normalized_reasons[:4])

    detailed_key_lines = []
    if snapshot_row.get("consensusstatus"):
        detailed_key_lines.append(
            f"consensus={snapshot_row['consensusstatus']} (score={snapshot_row.get('consensusscore')})"
        )
    if snapshot_row.get("nowcaststatus"):
        detailed_key_lines.append(f"nowcast={snapshot_row['nowcaststatus']}")
    if snapshot_row.get("boundaryriskstatus"):
        detailed_key_lines.append(f"boundary={snapshot_row['boundaryriskstatus']}")
    if snapshot_row.get("daystate"):
        detailed_key_lines.append(f"daystate={snapshot_row['daystate']}")

    detailed_safety_lines = []
    if snapshot_row.get("safetystatus"):
        detailed_safety_lines.append(f"safety={snapshot_row['safetystatus']}")
    if snapshot_row.get("safetypriority") is not None:
        detailed_safety_lines.append(f"safety_priority={snapshot_row['safetypriority']}")
    if snapshot_row.get("locked") is not None:
        detailed_safety_lines.append(f"locked={snapshot_row['locked']}")
    if snapshot_row.get("metar_age_min") is not None:
        detailed_safety_lines.append(f"metar_age_min={snapshot_row['metar_age_min']}")

    detailed_expert_lines = []
    if daily_row.get("last_signal_reason"):
        detailed_expert_lines.append(str(daily_row.get("last_signal_reason")))
    if daily_row.get("best_signal_reason") and daily_row.get("best_signal_reason") != daily_row.get("last_signal_reason"):
        detailed_expert_lines.append(str(daily_row.get("best_signal_reason")))

    confidence_signal = None
    confidence = safe_float(snapshot_row.get("confidence"))
    if confidence is not None:
        if confidence >= 75:
            confidence_signal = "высокая уверенность"
        elif confidence >= 55:
            confidence_signal = "средняя уверенность"
        else:
            confidence_signal = "низкая уверенность"

    freshness_signal = None
    metar_age = safe_float(snapshot_row.get("metar_age_min"))
    if metar_age is not None:
        if metar_age <= 20:
            freshness_signal = "данные свежие"
        elif metar_age <= 60:
            freshness_signal = "данные уже не идеально свежие"
        else:
            freshness_signal = "данные заметно устарели"

    risk_signal = None
    if snapshot_row.get("boundaryriskstatus") in {"high", "medium"}:
        risk_signal = f"риск границы: {snapshot_row.get('boundaryriskstatus')}"
    elif snapshot_row.get("nowcaststatus") == "high":
        risk_signal = "повышенный nowcast-риск"

    stability_signal = None
    model_range = safe_float(snapshot_row.get("model_range"))
    if model_range is not None:
        if model_range <= 1.0:
            stability_signal = "модели близки друг к другу"
        elif model_range > 2.0:
            stability_signal = "модели расходятся широко"
        else:
            stability_signal = "между моделями есть заметный разброс"

    market_alignment_signal = None
    edge_pct = safe_float(snapshot_row.get("edgepct"))
    if edge_pct is not None:
        if edge_pct >= 0.10:
            market_alignment_signal = "наш сценарий сильно расходится с рынком"
        elif edge_pct >= 0.04:
            market_alignment_signal = "есть умеренный перевес против рынка"
        else:
            market_alignment_signal = "явного перевеса против рынка нет"

    expert_note = normalized_reasons[0] if normalized_reasons else None
    ltac_note = "LTAC: источник и модельный путь нестабильнее обычного" if snapshot_row.get("icao") == "LTAC" else None

    temperature_trend = None
    metar_temp = safe_float(snapshot_row.get("metar_temp"))
    observed_daymax = safe_float(snapshot_row.get("observed_daymax"))
    if metar_temp is not None and observed_daymax is not None:
        if observed_daymax - metar_temp >= 1.0:
            temperature_trend = "день уже остывает после более высокого пика"
        elif metar_temp - observed_daymax >= 0.5:
            temperature_trend = "температура ещё обновляет максимум"
        else:
            temperature_trend = "день держится рядом с текущим максимумом"

    peak_outlook = None
    forecast_finalmax = safe_float(snapshot_row.get("forecast_finalmax"))
    if forecast_finalmax is not None and metar_temp is not None:
        delta = forecast_finalmax - metar_temp
        if delta >= 1.5:
            peak_outlook = "день ещё может заметно прибавить"
        elif delta >= 0.5:
            peak_outlook = "до дневного пика ещё есть запас"
        else:
            peak_outlook = "день уже близок к ожидаемому максимуму"

    return CityReplySemanticBlocks(
        temperature_trend=temperature_trend,
        peak_outlook=peak_outlook,
        confidence_signal=confidence_signal,
        freshness_signal=freshness_signal,
        risk_signal=risk_signal,
        stability_signal=stability_signal,
        market_alignment_signal=market_alignment_signal,
        expert_note=expert_note,
        ltac_note=ltac_note,
        normal_reason_lines=normal_reason_lines,
        detailed_key_signal_lines=tuple(detailed_key_lines),
        detailed_safety_lines=tuple(detailed_safety_lines),
        detailed_expert_lines=tuple(detailed_expert_lines),
    )
