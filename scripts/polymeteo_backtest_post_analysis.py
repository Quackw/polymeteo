from __future__ import annotations

import ast
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_performance import classify_boundary_margin, evaluate_decision_record


REPORT_PATH = Path("reports/analysis/polymeteo_backtest_post_analysis.md")
METRICS_CSV_PATH = Path("reports/analysis/polymeteo_backtest_aggregate_metrics.csv")
FAILURES_CSV_PATH = Path("reports/analysis/polymeteo_backtest_failure_cases.csv")
BACKTEST_DIR = Path("data/backtest_snapshots")
FORECAST_HISTORY_PATH = Path("forecast_history.json")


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


def parse_timestamp(value: Optional[str]) -> datetime:
    if not value:
        return datetime.min
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return datetime.min


def flatten_snapshot_row(row: Dict) -> Dict:
    metar = row.get("metar") or {}
    observed = row.get("observed") or {}
    forecast = row.get("forecast") or {}
    models = row.get("models") or {}
    market = row.get("market") or {}
    signals = row.get("signals") or {}
    last_signal = signals.get("last_signal") or {}
    best_signal = signals.get("best_signal") or {}
    return {
        "timestamp_utc": row.get("timestamp_utc"),
        "localdate": row.get("local_date"),
        "local_time": row.get("local_time"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "metar_temp": safe_float(metar.get("temp")),
        "metar_age_min": safe_float(metar.get("age_min")),
        "metar_source": metar.get("source"),
        "metar_phenomena": ",".join(metar.get("phenomena") or []),
        "metar_sky": ",".join(metar.get("sky") or []),
        "metar_dewpoint": safe_float(metar.get("dewpoint")),
        "observed_daymax": safe_float(observed.get("day_max")),
        "forecast_finalmax": safe_float(forecast.get("final_max")),
        "rawforecast": safe_float(forecast.get("raw_forecast")),
        "modelref": safe_float(forecast.get("model_ref")),
        "confidence": safe_float(forecast.get("confidence")),
        "locked": forecast.get("locked"),
        "safetystatus": forecast.get("safety_status"),
        "safetypriority": safe_int(forecast.get("safety_priority")),
        "model_avg": safe_float(models.get("avg")),
        "model_range": numeric_model_spread(models.get("range")),
        "model_maxes": json.dumps(models.get("maxes") or [], ensure_ascii=False),
        "market_odds": json.dumps(market.get("odds") or {}, ensure_ascii=False, sort_keys=True),
        "predicted_contract": market.get("predicted_contract"),
        "predicted_contract_price": safe_float(market.get("predicted_contract_price")),
        "decision": signals.get("decision"),
        "decisionreason": signals.get("decision_reason"),
        "decisionscore": safe_float(signals.get("decision_score")),
        "edgepct": safe_float(signals.get("edge_pct")),
        "contractlabel": signals.get("contract_label"),
        "consensusstatus": signals.get("consensus_status"),
        "consensusscore": safe_float(signals.get("consensus_score")),
        "nowcaststatus": signals.get("nowcast_status"),
        "boundaryriskstatus": signals.get("boundary_risk_status"),
        "daystate": signals.get("day_state"),
        "daystatebias": signals.get("day_state_bias"),
        "lastsignal": json.dumps(last_signal, ensure_ascii=False, sort_keys=True),
        "bestsignal": json.dumps(best_signal, ensure_ascii=False, sort_keys=True),
        "last_signal_contract": last_signal.get("contract_label"),
        "last_signal_decision": last_signal.get("decision"),
        "last_signal_edge_pct": safe_float(last_signal.get("edge_pct")),
        "best_signal_contract": best_signal.get("contract_label"),
        "best_signal_decision": best_signal.get("decision"),
        "best_signal_edge_pct": safe_float(best_signal.get("edge_pct")),
    }


def load_intraday_snapshots(repo_root: Path) -> List[Dict]:
    rows: List[Dict] = []
    for path in sorted((repo_root / BACKTEST_DIR).glob("*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for raw_line in handle:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                row = json.loads(raw_line)
                rows.append(flatten_snapshot_row(row))
    rows.sort(key=lambda item: (item["icao"], item["localdate"], parse_timestamp(item["timestamp_utc"])))
    return rows


def flatten_daily_row(icao: str, row: Dict, city_lookup: Dict[str, str], thresholds: Dict[str, List[float]]) -> Dict:
    predicted_max = safe_float(row.get("predicted_max"))
    real_max = safe_float(row.get("real_max"))
    predicted_contract = outcome_label_for_temp(predicted_max, thresholds.get(icao, []))
    actual_contract = outcome_label_for_temp(real_max, thresholds.get(icao, []))
    base = {
        "icao": icao,
        "city": city_lookup.get(icao, icao),
        "localdate": row.get("date"),
        "realmax": real_max,
        "predictedmax": predicted_max,
        "error": safe_float(row.get("error")),
        "confidence_daily": safe_float(row.get("confidence")),
        "model_range_daily": safe_float(row.get("model_range")),
        "model_maxes_daily": json.dumps(row.get("model_maxes") or [], ensure_ascii=False),
        "decision_final_log": row.get("decision"),
        "decision_reason": row.get("decision_reason"),
        "decision_score_final_log": safe_float(row.get("decision_score")),
        "edge_pct_final_log": safe_float(row.get("edge_pct")),
        "contract_label_final_log": row.get("contract_label"),
        "boundary_margin": safe_float(row.get("boundary_margin")),
        "boundary_risk_status_final": row.get("boundary_risk_status"),
        "boundary_risk_score_final": safe_float(row.get("boundary_risk_score")),
        "boundary_risk_summary": row.get("boundary_risk_summary"),
        "anomaly_rarity": row.get("anomaly_rarity"),
        "consensus_status_final": row.get("consensus_status"),
        "consensus_score_final": safe_float(row.get("consensus_score")),
        "consensus_delta_final": safe_float(row.get("consensus_delta")),
        "nowcast_status_final": row.get("nowcast_status"),
        "nowcast_score_final": safe_float(row.get("nowcast_score")),
        "day_state_final": row.get("day_state"),
        "day_state_bias_final": row.get("day_state_bias"),
        "last_signal_contract_final": row.get("last_signal_contract"),
        "last_signal_decision_final": row.get("last_signal_decision"),
        "last_signal_edge_pct_final": safe_float(row.get("last_signal_edge_pct")),
        "last_signal_reason": row.get("last_signal_reason"),
        "best_signal_contract_final": row.get("best_signal_contract"),
        "best_signal_decision_final": row.get("best_signal_decision"),
        "best_signal_edge_pct_final": safe_float(row.get("best_signal_edge_pct")),
        "best_signal_reason": row.get("best_signal_reason"),
        "cloud_cover": safe_float(row.get("cloud_cover")),
        "humidity": safe_float(row.get("humidity")),
        "predicted_contract_actual_schema": predicted_contract,
        "actual_contract": actual_contract,
        "_raw": row,
    }
    verdict_payload = {
        "decision": base["decision_final_log"],
        "error": base["error"],
        "nowcast_status": base["nowcast_status_final"],
        "edge_pct": base["edge_pct_final_log"],
        "consensus_status": base["consensus_status_final"],
        "anomaly_rarity": base["anomaly_rarity"],
        "boundary_margin": base["boundary_margin"],
    }
    verdict = evaluate_decision_record(verdict_payload) if base["decision_final_log"] else None
    base["verdict_final_log"] = verdict["verdict"] if verdict else None
    return base


def load_daily_stats(repo_root: Path, city_lookup: Dict[str, str], thresholds: Dict[str, List[float]]) -> List[Dict]:
    raw = json.loads((repo_root / FORECAST_HISTORY_PATH).read_text(encoding="utf-8"))
    rows: List[Dict] = []
    for icao, items in raw.items():
        for item in items:
            if item.get("real_max") is None or item.get("predicted_max") is None or item.get("error") is None:
                continue
            rows.append(flatten_daily_row(icao, item, city_lookup, thresholds))
    rows.sort(key=lambda item: (item["icao"], item["localdate"]))
    return rows


def select_last_snapshot_by_station_day(snapshot_rows: Sequence[Dict]) -> Dict[Tuple[str, str], Dict]:
    latest: Dict[Tuple[str, str], Dict] = {}
    for row in snapshot_rows:
        key = (row["icao"], row["localdate"])
        current = latest.get(key)
        if current is None or parse_timestamp(row["timestamp_utc"]) >= parse_timestamp(current["timestamp_utc"]):
            latest[key] = row
    return latest


def join_station_day_data(
    snapshot_rows: Sequence[Dict],
    daily_rows: Sequence[Dict],
    thresholds: Optional[Dict[str, List[float]]] = None,
) -> Tuple[List[Dict], List[Dict]]:
    thresholds = thresholds or {}
    daily_by_key = {(row["icao"], row["localdate"]): row for row in daily_rows}
    joined_intraday: List[Dict] = []
    for row in snapshot_rows:
        key = (row["icao"], row["localdate"])
        daily = daily_by_key.get(key)
        merged = dict(row)
        if daily:
            snapshot_contract = outcome_label_for_temp(safe_float(row.get("forecast_finalmax")), thresholds.get(row["icao"], []))
            merged.update(
                {
                    "realmax": daily.get("realmax"),
                    "predictedmax": daily.get("predictedmax"),
                    "error": daily.get("error"),
                    "actual_contract": daily.get("actual_contract"),
                    "predicted_contract_actual_schema": daily.get("predicted_contract_actual_schema"),
                    "snapshot_predicted_contract_actual_schema": snapshot_contract,
                    "intraday_contract_hit": snapshot_contract == daily.get("actual_contract") if snapshot_contract else None,
                    "boundary_margin": daily.get("boundary_margin"),
                    "anomaly_rarity": daily.get("anomaly_rarity"),
                    "boundary_risk_status_final": daily.get("boundary_risk_status_final"),
                    "consensus_status_final": daily.get("consensus_status_final"),
                    "nowcast_status_final": daily.get("nowcast_status_final"),
                    "day_state_final": daily.get("day_state_final"),
                }
            )
            verdict = evaluate_decision_record(
                {
                    "decision": merged.get("decision"),
                    "error": merged.get("error"),
                    "nowcast_status": merged.get("nowcaststatus"),
                    "edge_pct": merged.get("edgepct"),
                    "consensus_status": merged.get("consensusstatus"),
                    "anomaly_rarity": merged.get("anomaly_rarity"),
                    "boundary_margin": merged.get("boundary_margin"),
                }
            ) if merged.get("decision") else None
            merged["intraday_verdict"] = verdict["verdict"] if verdict else None
        joined_intraday.append(merged)

    final_snapshots = select_last_snapshot_by_station_day(snapshot_rows)
    station_day_rows: List[Dict] = []
    for key, snapshot in sorted(final_snapshots.items()):
        daily = daily_by_key.get(key)
        if not daily:
            continue
        row = dict(snapshot)
        row.update(daily)
        row["decision_last_snapshot"] = snapshot.get("decision")
        row["decision_final"] = daily.get("decision_final_log") or snapshot.get("decision")
        row["decision_source"] = "daily_log" if daily.get("decision_final_log") else "last_snapshot"
        row["decision_reason_final"] = daily.get("decision_reason") or snapshot.get("decisionreason")
        row["decision_score_final"] = (
            daily.get("decision_score_final_log")
            if daily.get("decision_score_final_log") is not None
            else snapshot.get("decisionscore")
        )
        row["edge_pct_final"] = (
            daily.get("edge_pct_final_log")
            if daily.get("edge_pct_final_log") is not None
            else snapshot.get("edgepct")
        )
        row["contract_label_final"] = daily.get("contract_label_final_log") or snapshot.get("contractlabel")
        row["contract_hit"] = row.get("predicted_contract_actual_schema") == row.get("actual_contract")
        row["forecast_direction"] = (
            "under" if safe_float(row.get("error")) and row.get("error") > 0 else
            "over" if safe_float(row.get("error")) and row.get("error") < 0 else
            "exact"
        )
        row["boundary_bucket"] = classify_boundary_margin(row.get("boundary_margin"))
        row["confidence_bucket"] = confidence_bucket(
            safe_float(row.get("confidence")) if row.get("confidence") is not None else safe_float(row.get("confidence_daily"))
        )
        row["model_range_bucket"] = model_range_bucket(safe_float(row.get("model_range_daily")) or safe_float(row.get("model_range")))
        row["freshness_bucket"] = freshness_bucket(safe_float(row.get("metar_age_min")))
        verdict_input = {
            "decision": row.get("decision_final"),
            "error": row.get("error"),
            "nowcast_status": row.get("nowcast_status_final") or row.get("nowcaststatus"),
            "edge_pct": row.get("edge_pct_final"),
            "consensus_status": row.get("consensus_status_final") or row.get("consensusstatus"),
            "anomaly_rarity": row.get("anomaly_rarity"),
            "boundary_margin": row.get("boundary_margin"),
        }
        verdict = evaluate_decision_record(verdict_input) if row.get("decision_final") else None
        row["verdict"] = verdict["verdict"] if verdict else None
        semantic_blocks = build_semantic_blocks(snapshot, daily)
        row["semantic_blocks"] = asdict(semantic_blocks)
        station_day_rows.append(row)
    return joined_intraday, station_day_rows


def build_intraday_trade_rows(joined_intraday_rows: Sequence[Dict]) -> List[Dict]:
    rows: List[Dict] = []
    for row in joined_intraday_rows:
        if row.get("error") is None or not row.get("decision"):
            continue
        item = dict(row)
        item["decision_final"] = row.get("decision")
        item["verdict"] = row.get("intraday_verdict")
        item["contract_hit"] = row.get("intraday_contract_hit")
        item["edge_pct_final"] = row.get("edgepct")
        rows.append(item)
    return rows


def decision_accuracy(rows: Sequence[Dict], decision: str) -> Optional[float]:
    scoped = [row for row in rows if row.get("decision_final") == decision and row.get("verdict") in {"good", "bad", "mixed"}]
    if not scoped:
        return None
    if decision == "REDUCE":
        good = [row for row in scoped if row.get("verdict") == "good"]
        return len(good) / len(scoped)
    good = [row for row in scoped if row.get("verdict") == "good"]
    return len(good) / len(scoped)


def compute_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    valid = [row for row in rows if row.get("error") is not None]
    errors = [float(row["error"]) for row in valid]
    abs_errors = [abs(item) for item in errors]
    if not errors:
        return {
            "n": 0,
            "mae": None,
            "bias": None,
            "rmse": None,
            "median_absolute_error": None,
            "contract_hit_rate": None,
            "overforecast_rate": None,
            "underforecast_rate": None,
            "buy_accuracy": None,
            "wait_accuracy": None,
            "no_trade_accuracy": None,
            "reduce_accuracy": None,
        }

    contract_rows = [row for row in valid if row.get("contract_hit") is not None]
    over_count = len([item for item in errors if item < 0])
    under_count = len([item for item in errors if item > 0])
    exact_count = len([item for item in errors if item == 0])
    result = {
        "n": len(errors),
        "mae": mean(abs_errors),
        "bias": mean(errors),
        "rmse": math.sqrt(mean([item * item for item in errors])),
        "median_absolute_error": median(abs_errors),
        "contract_hit_rate": (len([row for row in contract_rows if row["contract_hit"]]) / len(contract_rows)) if contract_rows else None,
        "overforecast_rate": over_count / len(errors),
        "underforecast_rate": under_count / len(errors),
        "exact_rate": exact_count / len(errors),
        "buy_accuracy": decision_accuracy(valid, "BUY"),
        "wait_accuracy": decision_accuracy(valid, "WAIT"),
        "no_trade_accuracy": decision_accuracy(valid, "NO_TRADE"),
        "reduce_accuracy": decision_accuracy(valid, "REDUCE"),
    }
    return result


def build_metric_rows(rows: Sequence[Dict], scope: str) -> List[Dict]:
    metric_rows = []
    overall = compute_metrics(rows)
    metric_rows.append({"scope": scope, "segment": "overall", "segment_value": "all", **overall})

    group_specs = [
        ("station", lambda row: row.get("icao")),
        ("confidence_bucket", lambda row: row.get("confidence_bucket")),
        ("safetypriority", lambda row: row.get("safetypriority")),
        ("locked", lambda row: row.get("locked")),
        ("consensusstatus", lambda row: row.get("consensus_status_final") or row.get("consensusstatus")),
        ("nowcaststatus", lambda row: row.get("nowcast_status_final") or row.get("nowcaststatus")),
        ("boundaryriskstatus", lambda row: row.get("boundary_risk_status_final") or row.get("boundaryriskstatus")),
        ("daystate", lambda row: row.get("day_state_final") or row.get("daystate")),
        ("freshness_bucket", lambda row: row.get("freshness_bucket")),
        ("model_range_bucket", lambda row: row.get("model_range_bucket")),
    ]
    for segment, getter in group_specs:
        buckets: Dict[str, List[Dict]] = defaultdict(list)
        for row in rows:
            value = getter(row)
            if value in (None, ""):
                continue
            buckets[str(value)].append(row)
        for value, scoped_rows in sorted(buckets.items()):
            metric_rows.append(
                {
                    "scope": scope,
                    "segment": segment,
                    "segment_value": value,
                    **compute_metrics(scoped_rows),
                }
            )
    return metric_rows


def relation_with_price(rows: Sequence[Dict]) -> Dict[str, Dict[str, float]]:
    buckets: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        price = safe_float(row.get("predicted_contract_price"))
        if price is None or row.get("contract_hit") is None:
            continue
        if price < 0.40:
            label = "<0.40"
        elif price < 0.60:
            label = "0.40-0.59"
        elif price < 0.80:
            label = "0.60-0.79"
        else:
            label = "0.80+"
        buckets[label].append(row)
    result = {}
    for label, scoped in sorted(buckets.items()):
        result[label] = {
            "n": len(scoped),
            "hit_rate": len([row for row in scoped if row.get("contract_hit")]) / len(scoped),
            "avg_abs_error": mean([abs(float(row["error"])) for row in scoped if row.get("error") is not None]) or 0.0,
        }
    return result


def best_vs_last_signal(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    comparable = [row for row in rows if row.get("best_signal_contract_final") and row.get("last_signal_contract_final")]
    if not comparable:
        return {"n": 0, "best_hit_rate": None, "last_hit_rate": None, "best_edge_avg": None, "last_edge_avg": None}
    best_hits = [row.get("best_signal_contract_final") == row.get("actual_contract") for row in comparable]
    last_hits = [row.get("last_signal_contract_final") == row.get("actual_contract") for row in comparable]
    return {
        "n": len(comparable),
        "best_hit_rate": mean([1.0 if hit else 0.0 for hit in best_hits]),
        "last_hit_rate": mean([1.0 if hit else 0.0 for hit in last_hits]),
        "best_edge_avg": mean([safe_float(row.get("best_signal_edge_pct_final")) for row in comparable if row.get("best_signal_edge_pct_final") is not None]),
        "last_edge_avg": mean([safe_float(row.get("last_signal_edge_pct_final")) for row in comparable if row.get("last_signal_edge_pct_final") is not None]),
    }


def dedupe_trade_cases(rows: Sequence[Dict], decision: str, verdict: str) -> List[Dict]:
    grouped: Dict[Tuple[str, str], Dict] = {}
    filtered = [row for row in rows if row.get("decision_final") == decision and row.get("verdict") == verdict]
    for row in filtered:
        key = (row.get("icao"), row.get("localdate"))
        current = grouped.get(key)
        current_score = abs(safe_float(current.get("edge_pct_final")) or 0.0) if current else -1.0
        row_score = abs(safe_float(row.get("edge_pct_final")) or 0.0)
        if current is None or row_score >= current_score:
            grouped[key] = row
    return list(grouped.values())


def build_failure_rows(station_day_rows: Sequence[Dict], intraday_trade_rows: Sequence[Dict]) -> List[Dict]:
    failure_rows: List[Dict] = []
    ranked_errors = sorted(
        [row for row in station_day_rows if row.get("error") is not None],
        key=lambda row: abs(float(row["error"])),
        reverse=True,
    )
    for index, row in enumerate(ranked_errors[:20], start=1):
        failure_rows.append(build_failure_case("large_abs_error", index, row, f"abs_error={abs(float(row['error'])):.2f}"))

    bad_buys = dedupe_trade_cases(intraday_trade_rows, "BUY", "bad")
    for index, row in enumerate(sorted(bad_buys, key=lambda item: abs(float(item["error"])), reverse=True)[:15], start=1):
        failure_rows.append(build_failure_case("bad_buy", index, row, row.get("decision_reason_final")))

    missed_waits = [
        row for row in dedupe_trade_cases(intraday_trade_rows, "WAIT", "bad")
        if row.get("decision_final") == "WAIT"
        and (
            row.get("contract_hit")
            or abs(float(row.get("error", 999))) <= 0.7
        )
    ]
    for index, row in enumerate(sorted(missed_waits, key=lambda item: safe_float(item.get("edge_pct_final")) or 0.0, reverse=True)[:15], start=1):
        failure_rows.append(build_failure_case("wait_missed_good_contract", index, row, row.get("decision_reason_final")))

    narrow_but_wrong = [
        row for row in station_day_rows
        if (safe_float(row.get("model_range_daily")) or safe_float(row.get("model_range")) or 99) <= 1.0
        and abs(float(row.get("error", 0.0))) >= 1.5
    ]
    for index, row in enumerate(sorted(narrow_but_wrong, key=lambda item: abs(float(item["error"])), reverse=True)[:15], start=1):
        failure_rows.append(build_failure_case("narrow_spread_big_error", index, row, "узкий модельный разброс, но большая ошибка"))

    locked_peak = [
        row for row in station_day_rows
        if row.get("locked") is True and abs(float(row.get("error", 0.0))) >= 1.0
    ]
    for index, row in enumerate(sorted(locked_peak, key=lambda item: abs(float(item["error"])), reverse=True)[:10], start=1):
        failure_rows.append(build_failure_case("locked_peak_failure", index, row, "locked сценарий дал большую ошибку"))

    rebound = [
        row for row in station_day_rows
        if (row.get("day_state_final") or row.get("daystate")) in {"STALLING", "UNSTABLE"}
        and abs(float(row.get("error", 0.0))) >= 1.0
    ]
    for index, row in enumerate(sorted(rebound, key=lambda item: abs(float(item["error"])), reverse=True)[:10], start=1):
        failure_rows.append(build_failure_case("post_peak_rebound_failure", index, row, "stalling/unstable день"))

    moisture = [
        row for row in station_day_rows
        if (
            (safe_float(row.get("humidity")) or 0.0) >= 75
            or "FG" in str(row.get("metar_phenomena") or "")
            or "BR" in str(row.get("metar_phenomena") or "")
            or "OVC" in str(row.get("metar_sky") or "")
        )
        and abs(float(row.get("error", 0.0))) >= 1.0
    ]
    for index, row in enumerate(sorted(moisture, key=lambda item: abs(float(item["error"])), reverse=True)[:10], start=1):
        failure_rows.append(build_failure_case("fog_stratus_moisture_case", index, row, "moisture/fog/stratus proxy"))

    ltac_cases = [
        row for row in station_day_rows
        if row.get("icao") == "LTAC" and (abs(float(row.get("error", 0.0))) >= 0.8 or row.get("safetystatus") not in {None, "ok"})
    ]
    for index, row in enumerate(sorted(ltac_cases, key=lambda item: abs(float(item.get("error", 0.0))), reverse=True)[:10], start=1):
        failure_rows.append(build_failure_case("ltac_or_unstable_source", index, row, "LTAC / нестабильный источник"))

    return failure_rows


def build_failure_case(cluster_type: str, rank: int, row: Dict, note: Optional[str]) -> Dict:
    return {
        "cluster_type": cluster_type,
        "rank": rank,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "localdate": row.get("localdate"),
        "predictedmax": row.get("predictedmax"),
        "realmax": row.get("realmax"),
        "error": row.get("error"),
        "abs_error": abs(float(row.get("error", 0.0))),
        "decision": row.get("decision_final"),
        "verdict": row.get("verdict"),
        "confidence_bucket": row.get("confidence_bucket"),
        "confidence": row.get("confidence"),
        "locked": row.get("locked"),
        "safetypriority": row.get("safetypriority"),
        "safetystatus": row.get("safetystatus"),
        "consensusstatus": row.get("consensus_status_final") or row.get("consensusstatus"),
        "nowcaststatus": row.get("nowcast_status_final") or row.get("nowcaststatus"),
        "boundaryriskstatus": row.get("boundary_risk_status_final") or row.get("boundaryriskstatus"),
        "daystate": row.get("day_state_final") or row.get("daystate"),
        "model_range": row.get("model_range_daily") or row.get("model_range"),
        "edge_pct": row.get("edge_pct_final"),
        "contract_hit": row.get("contract_hit"),
        "note": note,
    }


def station_bias_table(rows: Sequence[Dict]) -> List[Tuple[str, float, float, int]]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        grouped[row["icao"]].append(row)
    scored = []
    for icao, scoped in grouped.items():
        metrics = compute_metrics(scoped)
        if not metrics["n"]:
            continue
        scored.append((icao, metrics["bias"] or 0.0, metrics["mae"] or 0.0, metrics["n"]))
    scored.sort(key=lambda item: abs(item[1]), reverse=True)
    return scored


def summarize_dataset(snapshot_rows: Sequence[Dict], daily_rows: Sequence[Dict], station_day_rows: Sequence[Dict]) -> Dict:
    snapshot_days = {(row["icao"], row["localdate"]) for row in snapshot_rows}
    daily_days = {(row["icao"], row["localdate"]) for row in daily_rows}
    matched_days = {(row["icao"], row["localdate"]) for row in station_day_rows}
    return {
        "snapshot_rows": len(snapshot_rows),
        "snapshot_station_days": len(snapshot_days),
        "daily_rows": len(daily_rows),
        "daily_station_days": len(daily_days),
        "matched_station_days": len(matched_days),
        "unmatched_snapshot_days": len(snapshot_days - matched_days),
        "unmatched_daily_days": len(daily_days - matched_days),
    }


def generate_recommendations(
    rows: Sequence[Dict],
    intraday_trade_rows: Sequence[Dict],
    metrics_rows: Sequence[Dict],
    price_relation: Dict[str, Dict[str, float]],
    signal_compare: Dict[str, Optional[float]],
) -> List[str]:
    recommendations: List[str] = []
    metrics_lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in metrics_rows}
    overall_daily = metrics_lookup.get(("station_day_final", "overall", "all"))
    overall_intraday = metrics_lookup.get(("intraday_decision", "overall", "all"))

    if overall_daily and overall_daily.get("bias") is not None and float(overall_daily["bias"]) <= -0.25:
        recommendations.append(
            "Добавить мягкий anti-overforecast penalty: текущий срез почти целиком смещён в завышение дневного максимума."
        )

    high_conf = metrics_lookup.get(("station_day_final", "confidence_bucket", "75+"))
    mid_conf = metrics_lookup.get(("station_day_final", "confidence_bucket", "55-64"))
    if high_conf and mid_conf and high_conf.get("mae") is not None and mid_conf.get("mae") is not None:
        if float(high_conf["mae"]) >= float(mid_conf["mae"]):
            recommendations.append(
                "Урезать потолок высокого confidence: bucket 75+ сейчас не даёт лучшего MAE, значит high-confidence надо выдавать только при low boundary risk и low/medium nowcast risk."
            )

    boundary_high = metrics_lookup.get(("station_day_final", "boundaryriskstatus", "high"))
    boundary_low = metrics_lookup.get(("station_day_final", "boundaryriskstatus", "low"))
    if boundary_high and boundary_low and boundary_high.get("mae") and boundary_low.get("mae"):
        if float(boundary_high["mae"]) > float(boundary_low["mae"]) + 0.5:
            recommendations.append(
                "Ужесточить BUY gating в boundary-risk high: там ошибка заметно выше, чем в low-risk сценариях."
            )

    locked = metrics_lookup.get(("station_day_final", "locked", "True"))
    unlocked = metrics_lookup.get(("station_day_final", "locked", "False"))
    if locked and unlocked and locked.get("mae") and unlocked.get("mae"):
        if float(locked["mae"]) >= float(unlocked["mae"]) + 0.4:
            recommendations.append(
                "Locked/peak сценарии не считать автоматически безопасными: добавить штраф, если locked сочетается с high boundary risk или stale METAR."
            )

    mixed = metrics_lookup.get(("station_day_final", "consensusstatus", "mixed"))
    hotspot = metrics_lookup.get(("station_day_final", "consensusstatus", "local_hotspot"))
    if mixed and mixed.get("mae") and float(mixed["mae"]) >= 1.0:
        recommendations.append(
            "В consensus mixed/local_hotspot сценариях усиливать WAIT и понижать edge confidence: эти режимы выглядят нестабильнее обычных soft_confirmed дней."
        )
    elif hotspot and hotspot.get("mae") and float(hotspot["mae"]) >= 1.0:
        recommendations.append(
            "Local-hotspot режим стоит штрафовать в signal score: там вероятен локальный перегрев модели относительно факта дня."
        )

    freshness_stale = metrics_lookup.get(("station_day_final", "freshness_bucket", "stale"))
    freshness_fresh = metrics_lookup.get(("station_day_final", "freshness_bucket", "fresh"))
    if freshness_stale and freshness_fresh and freshness_stale.get("mae") and freshness_fresh.get("mae"):
        if float(freshness_stale["mae"]) > float(freshness_fresh["mae"]) + 0.4:
            recommendations.append(
                "Штрафовать stale runtime через safety gating: когда METAR устаревает, модельная ошибка заметно растёт."
            )

    narrow = metrics_lookup.get(("station_day_final", "model_range_bucket", "narrow_<=1.0"))
    if narrow and narrow.get("mae") and float(narrow["mae"]) >= 1.0:
        recommendations.append(
            "Ослабить доверие к узкому model spread как к признаку уверенности: narrow spread не всегда защищает от больших промахов."
        )

    if signal_compare.get("n", 0) and signal_compare.get("best_hit_rate") is not None and signal_compare.get("last_hit_rate") is not None:
        if float(signal_compare["best_hit_rate"]) <= float(signal_compare["last_hit_rate"]):
            recommendations.append(
                "Не считать best-signal автоматически лучше last-signal: сначала ограничить его использование high-edge и low-risk режимами."
            )
        else:
            recommendations.append(
                "Best-signal можно использовать как приоритетный источник только там, где его hit-rate уже лучше last-signal по факту дня."
            )

    if price_relation:
        high_price = price_relation.get("0.80+") or {}
        mid_price = price_relation.get("0.60-0.79") or {}
        if high_price.get("n", 0) >= 3 and mid_price.get("n", 0) >= 3:
            if high_price.get("hit_rate", 0.0) < mid_price.get("hit_rate", 0.0):
                recommendations.append(
                    "Не доверять дорогим контрактам автоматически: high price в market odds не гарантирует лучший outcome и требует отдельного risk check."
                )

    if overall_intraday and overall_intraday.get("wait_accuracy") is not None and float(overall_intraday["wait_accuracy"]) < 0.5:
        recommendations.append(
            "WAIT требует ужесточения: intraday WAIT слишком часто пропускает хорошие сценарии, особенно когда edge уже заметный."
        )

    if overall_intraday and overall_intraday.get("buy_accuracy") is not None and float(overall_intraday["buy_accuracy"]) < 0.5:
        recommendations.append(
            "BUY нужно жёстче фильтровать по safety/consensus: intraday BUY пока не показывает устойчивого преимущества."
        )

    if overall_daily and overall_daily.get("no_trade_accuracy") is not None and float(overall_daily["no_trade_accuracy"]) < 0.3:
        recommendations.append(
            "NO_TRADE сейчас слишком консервативен: в ряде дней бот оставался вне рынка, хотя итог дня попадал в ожидаемый контракт."
        )

    bias_rows = station_bias_table(rows)
    if bias_rows:
        worst_icao, worst_bias, _, _ = bias_rows[0]
        if abs(worst_bias) >= 0.8:
            direction = "завышение" if worst_bias < 0 else "занижение"
            recommendations.append(
                f"Для станции {worst_icao} ввести station penalty или bias correction: там системное {direction} прогноза уже видно на текущей истории."
            )

    ltac_rows = [row for row in rows if row.get("icao") == "LTAC"]
    ltac_bad = [row for row in ltac_rows if abs(float(row.get("error", 0.0))) >= 1.0 or row.get("safetystatus") not in {None, 'ok'}]
    if ltac_bad:
        recommendations.append(
            "Для LTAC не смягчать gating: при нестабильном источнике лучше оставлять WAIT/NO_TRADE по умолчанию, пока нет длинной операционной истории."
        )

    recommendations.append(
        "Перед изменением порогов сначала зафиксировать regression suite на METAR parsing, threshold mapping, daily max prediction и trading heuristics."
    )
    return recommendations[:10]


def recommended_tests() -> List[str]:
    return [
        "Smoke-test на parsing METAR: temp / dewpoint / phenomena / sky / age_min не должны ломать snapshot flattening.",
        "Unit-test на threshold parsing и outcome mapping: get_outcome-style label для каждой станции должен совпадать с alert_thresholds.",
        "Regression-test на join intraday snapshot -> final day row: последний snapshot станции за день должен матчиться с правильным localdate и error.",
        "Unit-test на MAE / bias / RMSE / contract hit-rate на маленьком synthetic dataset.",
        "Regression-test на BUY/WAIT/NO_TRADE/REDUCE verdict heuristics через evaluate_decision_record.",
        "Smoke-test на narrow model spread + large error cluster detection, чтобы будущие refactor'ы не ломали failure mining.",
        "Smoke-test на stale/degraded path: высокий metar age должен попадать в stale freshness bucket и усиливать risk annotations.",
        "Smoke-test на LTAC station-day join и failure tagging, чтобы особый path не выпадал из post-analysis.",
    ]


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def render_report(
    dataset_summary: Dict,
    station_day_rows: Sequence[Dict],
    intraday_trade_rows: Sequence[Dict],
    intraday_rows: Sequence[Dict],
    metrics_rows: Sequence[Dict],
    failure_rows: Sequence[Dict],
    recommendations: Sequence[str],
    tests_to_add: Sequence[str],
    price_relation: Dict[str, Dict[str, float]],
    signal_compare: Dict[str, Optional[float]],
) -> str:
    overall = next(row for row in metrics_rows if row["scope"] == "station_day_final" and row["segment"] == "overall")
    overall_intraday = next(row for row in metrics_rows if row["scope"] == "intraday_decision" and row["segment"] == "overall")
    intraday_decision_counts = Counter(row.get("decision_final") for row in intraday_trade_rows)
    station_bias = station_bias_table(station_day_rows)[:8]

    confidence_rows = [
        row for row in metrics_rows
        if row["scope"] == "station_day_final" and row["segment"] == "confidence_bucket"
    ]
    confidence_rows.sort(key=lambda item: item["segment_value"])

    boundary_rows = [
        row for row in metrics_rows
        if row["scope"] == "station_day_final" and row["segment"] == "boundaryriskstatus"
    ]
    boundary_rows.sort(key=lambda item: item["segment_value"])

    failure_preview = failure_rows[:12]

    calibration_lines = []
    if signal_compare.get("n"):
        calibration_lines.append(
            f"- Best vs last signal: n={signal_compare['n']}, "
            f"best hit-rate={metric_or_blank(pct(signal_compare.get('best_hit_rate')), 1)}%, "
            f"last hit-rate={metric_or_blank(pct(signal_compare.get('last_hit_rate')), 1)}%, "
            f"best edge avg={metric_or_blank(pct(signal_compare.get('best_edge_avg')), 1)}%, "
            f"last edge avg={metric_or_blank(pct(signal_compare.get('last_edge_avg')), 1)}%."
        )
    else:
        calibration_lines.append("- Best vs last signal: данных пока мало.")

    if price_relation:
        for bucket, stats in sorted(price_relation.items()):
            calibration_lines.append(
                f"- Market price {bucket}: n={stats['n']}, hit-rate={stats['hit_rate']:.1%}, avg abs error={stats['avg_abs_error']:.2f}°C."
            )
    else:
        calibration_lines.append("- Market odds calibration: direct price coverage пока низкая, много snapshot rows без predicted_contract_price.")

    report = [
        "# Polymeteo Backtest / Post-Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## 1. Сбор датасета",
        "",
        f"- Intraday snapshot rows: **{dataset_summary['snapshot_rows']}**",
        f"- Intraday station-days: **{dataset_summary['snapshot_station_days']}**",
        f"- Daily final rows from forecast_history/statslog: **{dataset_summary['daily_rows']}**",
        f"- Matched station-days for final-day evaluation: **{dataset_summary['matched_station_days']}**",
        f"- Snapshot-only days without final closeout yet: **{dataset_summary['unmatched_snapshot_days']}**",
        f"- Daily-only rows outside current snapshot window: **{dataset_summary['unmatched_daily_days']}**",
        "",
        "Единый dataset собран из `data/backtest_snapshots/*.jsonl` и `forecast_history.json`."
        " Для intraday слоя сохранены snapshot-поля из `write_backtest_snapshot()`, а для итогов дня добавлены `realmax`, `predictedmax`, `error`, contract hit, verdict и финальные consensus/nowcast/boundary/day-state поля.",
        "",
        "## 2. Базовая валидация и метрики",
        "",
        f"- Overall sample size: **{overall['n']}** station-days",
        f"- MAE: **{metric_or_blank(overall['mae'])}°C**",
        f"- Bias: **{metric_or_blank(overall['bias'])}°C**",
        f"- RMSE: **{metric_or_blank(overall['rmse'])}°C**",
        f"- Median absolute error: **{metric_or_blank(overall['median_absolute_error'])}°C**",
        f"- Contract hit-rate: **{metric_or_blank(pct(overall['contract_hit_rate']), 1)}%**",
        f"- Overforecast share: **{metric_or_blank(pct(overall['overforecast_rate']), 1)}%**",
        f"- Underforecast share: **{metric_or_blank(pct(overall['underforecast_rate']), 1)}%**",
        f"- Intraday decision sample with closeout: **{overall_intraday['n']}** snapshots",
        f"- Intraday decision mix: **BUY {intraday_decision_counts.get('BUY', 0)} / WAIT {intraday_decision_counts.get('WAIT', 0)} / NO_TRADE {intraday_decision_counts.get('NO_TRADE', 0)}**",
        f"- Intraday BUY accuracy: **{metric_or_blank(pct(overall_intraday['buy_accuracy']), 1)}%**",
        f"- Intraday WAIT accuracy: **{metric_or_blank(pct(overall_intraday['wait_accuracy']), 1)}%**",
        f"- Intraday NO_TRADE accuracy: **{metric_or_blank(pct(overall_intraday['no_trade_accuracy']), 1)}%**",
        "",
        "### Худший bias по станциям",
        "",
        markdown_table(
            ["ICAO", "Bias", "MAE", "n"],
            [[icao, f"{bias:.2f}", f"{mae:.2f}", n] for icao, bias, mae, n in station_bias],
        ),
        "",
        "### Confidence buckets",
        "",
        markdown_table(
            ["Bucket", "n", "MAE", "Hit-rate", "Bias"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(row["bias"]),
                ]
                for row in confidence_rows
            ],
        ),
        "",
        "### Boundary risk buckets",
        "",
        markdown_table(
            ["Boundary", "n", "MAE", "Hit-rate", "Bias"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(row["bias"]),
                ]
                for row in boundary_rows
            ],
        ),
        "",
        "## 3. Калибровка сигнала",
        "",
        *calibration_lines,
        "",
        "Дополнительно проверены режимы `confidence`, `safetypriority`, `locked`, `consensusstatus`, `nowcaststatus`, `boundaryriskstatus`, `daystate`, `freshness_bucket`, `model_range_bucket`; все агрегаты выгружены в CSV.",
        "",
        "## 4. Поиск провальных паттернов",
        "",
        markdown_table(
            ["Cluster", "ICAO", "Date", "Error", "Decision", "Boundary", "Nowcast", "Note"],
            [
                [
                    row["cluster_type"],
                    row["icao"],
                    row["localdate"],
                    f"{row['error']:.2f}",
                    row["decision"],
                    row["boundaryriskstatus"],
                    row["nowcaststatus"],
                    row["note"],
                ]
                for row in failure_preview
            ],
        ),
        "",
        "Top failure clusters отдельно включают:",
        "",
        "- станции с худшим bias;",
        "- крупные absolute-error дни;",
        "- плохие BUY;",
        "- WAIT, которые пропустили хороший контракт;",
        "- узкий model spread при большой фактической ошибке;",
        "- locked/peak ошибки;",
        "- stalling/unstable rebound дни;",
        "- moisture / fog / stratus proxy cases;",
        "- LTAC и другие нестабильные source cases.",
        "",
        "## 5. Рекомендации без опасных рефакторов",
        "",
    ]
    report.extend([f"{index}. {item}" for index, item in enumerate(recommendations, start=1)])
    report.extend(
        [
            "",
            "## Safe tests before logic tuning",
            "",
        ]
    )
    report.extend([f"- {item}" for item in tests_to_add])
    report.extend(
        [
            "",
        "## Notes",
        "",
        "- Daily trading-decision accuracy из `forecast_history.json` пока редкая и перекошена в `NO_TRADE`; поэтому BUY/WAIT дополнительно оцениваются по matched intraday snapshots с финальным closeout дня.",
        "- Для stale/degraded runtime в snapshot-истории нет полного runtime-status поля, поэтому используется практичный proxy через `metar.age_min`, `safety_status` и missing prices.",
        "- CAPE как отдельное поле в snapshot/statslog сейчас не сохраняется, поэтому этот паттерн нельзя надёжно сегментировать без расширения датасета.",
        ]
    )
    return "\n".join(report) + "\n"


def write_csv(path: Path, rows: Sequence[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_analysis(repo_root: Path) -> Dict[str, object]:
    thresholds = load_station_thresholds(repo_root)
    snapshot_rows = load_intraday_snapshots(repo_root)
    city_lookup = {row["icao"]: row["city"] for row in snapshot_rows if row.get("city")}
    daily_rows = load_daily_stats(repo_root, city_lookup, thresholds)
    intraday_rows, station_day_rows = join_station_day_data(snapshot_rows, daily_rows, thresholds)
    intraday_trade_rows = build_intraday_trade_rows(intraday_rows)
    metrics_rows = build_metric_rows(station_day_rows, scope="station_day_final")
    metrics_rows.extend(build_metric_rows(intraday_trade_rows, scope="intraday_decision"))
    failure_rows = build_failure_rows(station_day_rows, intraday_trade_rows)
    price_relation = relation_with_price(station_day_rows)
    signal_compare = best_vs_last_signal(station_day_rows)
    recommendations = generate_recommendations(station_day_rows, intraday_trade_rows, metrics_rows, price_relation, signal_compare)
    tests_to_add = recommended_tests()
    report = render_report(
        summarize_dataset(snapshot_rows, daily_rows, station_day_rows),
        station_day_rows,
        intraday_trade_rows,
        intraday_rows,
        metrics_rows,
        failure_rows,
        recommendations,
        tests_to_add,
        price_relation,
        signal_compare,
    )
    return {
        "thresholds": thresholds,
        "snapshot_rows": snapshot_rows,
        "daily_rows": daily_rows,
        "intraday_rows": intraday_rows,
        "intraday_trade_rows": intraday_trade_rows,
        "station_day_rows": station_day_rows,
        "metrics_rows": metrics_rows,
        "failure_rows": failure_rows,
        "price_relation": price_relation,
        "signal_compare": signal_compare,
        "recommendations": recommendations,
        "tests_to_add": tests_to_add,
        "report": report,
    }


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    result = run_analysis(repo_root)
    report_path = repo_root / REPORT_PATH
    metrics_path = repo_root / METRICS_CSV_PATH
    failures_path = repo_root / FAILURES_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(metrics_path, result["metrics_rows"])
    write_csv(failures_path, result["failure_rows"])
    print(f"Wrote {report_path}")
    print(f"Wrote {metrics_path}")
    print(f"Wrote {failures_path}")


if __name__ == "__main__":
    main()
