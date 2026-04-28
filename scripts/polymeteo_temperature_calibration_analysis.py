from __future__ import annotations

import ast
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import (
    best_vs_last_signal,
    metric_or_blank,
    pct,
    run_analysis,
    safe_float,
    write_csv,
)


REPORT_PATH = Path("reports/analysis/polymeteo_temperature_calibration_pass.md")
METRICS_CSV_PATH = Path("reports/analysis/polymeteo_temperature_calibration_metrics.csv")


def load_station_peak_hours(repo_root: Path) -> Dict[str, int]:
    source = (repo_root / "polymeteo_unified.py").read_text(encoding="utf-8")
    module = ast.parse(source)
    for node in module.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "STATIONS":
                    peaks: Dict[str, int] = {}
                    if not isinstance(node.value, ast.Dict):
                        continue
                    for key_node, value_node in zip(node.value.keys, node.value.values):
                        if not isinstance(key_node, ast.Constant) or not isinstance(value_node, ast.Dict):
                            continue
                        icao = str(key_node.value)
                        for station_key_node, station_value_node in zip(value_node.keys, value_node.values):
                            if not isinstance(station_key_node, ast.Constant):
                                continue
                            if station_key_node.value == "peak_local":
                                peaks[icao] = int(ast.literal_eval(station_value_node))
                                break
                    return peaks
    raise RuntimeError("peak_local metadata not found")


def parse_local_hour(value: Optional[str]) -> Optional[float]:
    if not value or ":" not in value:
        return None
    try:
        hour, minute = value.split(":", 1)
        return int(hour) + int(minute) / 60.0
    except (TypeError, ValueError):
        return None


def local_hour_bucket(hour_value: Optional[float]) -> str:
    if hour_value is None:
        return "unknown"
    return f"{int(hour_value):02d}:00"


def hours_to_peak_bucket(hours_to_peak: Optional[float]) -> str:
    if hours_to_peak is None:
        return "unknown"
    if hours_to_peak > 3:
        return ">3h_before_peak"
    if hours_to_peak > 1:
        return "1-3h_before_peak"
    if hours_to_peak >= -1:
        return "peak_window"
    if hours_to_peak >= -3:
        return "1-3h_after_peak"
    return ">3h_after_peak"


def headroom_bucket(headroom: Optional[float]) -> str:
    if headroom is None:
        return "unknown"
    if headroom <= 0.5:
        return "<=0.5C"
    if headroom <= 1.0:
        return "0.5-1.0C"
    if headroom <= 2.0:
        return "1.0-2.0C"
    return ">2.0C"


def forecast_uplift_bucket(uplift: Optional[float]) -> str:
    if uplift is None:
        return "unknown"
    if uplift <= 0.0:
        return "<=0.0C"
    if uplift <= 0.5:
        return "0.0-0.5C"
    if uplift <= 1.0:
        return "0.5-1.0C"
    return ">1.0C"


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


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def calibration_metrics(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    valid = [row for row in rows if row.get("forecast_error") is not None]
    if not valid:
        return {
            "n": 0,
            "mae": None,
            "bias": None,
            "rmse": None,
            "median_absolute_error": None,
            "contract_hit_rate": None,
            "overforecast_share": None,
            "underforecast_share": None,
            "exact_share": None,
            "avg_confidence": None,
            "avg_model_spread": None,
            "avg_headroom": None,
        }
    errors = [float(row["forecast_error"]) for row in valid]
    abs_errors = [abs(item) for item in errors]
    over = len([item for item in errors if item < 0])
    under = len([item for item in errors if item > 0])
    exact = len([item for item in errors if item == 0])
    hit_rows = [row for row in valid if row.get("contract_hit") is not None]
    confidences = [safe_float(row.get("confidence")) for row in valid if row.get("confidence") is not None]
    spreads = [safe_float(row.get("model_range")) for row in valid if row.get("model_range") is not None]
    headrooms = [safe_float(row.get("forecast_headroom")) for row in valid if row.get("forecast_headroom") is not None]
    return {
        "n": len(valid),
        "mae": mean(abs_errors),
        "bias": mean(errors),
        "rmse": math.sqrt(mean([item * item for item in errors])),
        "median_absolute_error": median(abs_errors),
        "contract_hit_rate": (len([row for row in hit_rows if row.get("contract_hit")]) / len(hit_rows)) if hit_rows else None,
        "overforecast_share": over / len(errors),
        "underforecast_share": under / len(errors),
        "exact_share": exact / len(errors),
        "avg_confidence": mean([item for item in confidences if item is not None]),
        "avg_model_spread": mean([item for item in spreads if item is not None]),
        "avg_headroom": mean([item for item in headrooms if item is not None]),
    }


def build_metric_rows(rows: Sequence[Dict], scope: str) -> List[Dict]:
    result = [{"scope": scope, "segment": "overall", "segment_value": "all", **calibration_metrics(rows)}]
    group_specs = [
        ("station", lambda row: row.get("icao")),
        ("local_hour", lambda row: row.get("local_hour_bucket")),
        ("hours_to_peak_bucket", lambda row: row.get("hours_to_peak_bucket")),
        ("peak_regime", lambda row: row.get("peak_regime")),
        ("confidence_bucket", lambda row: row.get("confidence_bucket")),
        ("safetypriority", lambda row: row.get("safetypriority")),
        ("locked", lambda row: row.get("locked")),
        ("consensusstatus", lambda row: row.get("consensus_status")),
        ("nowcaststatus", lambda row: row.get("nowcast_status")),
        ("boundaryriskstatus", lambda row: row.get("boundary_risk_status")),
        ("daystate", lambda row: row.get("day_state")),
        ("freshness_bucket", lambda row: row.get("freshness_bucket")),
        ("model_range_bucket", lambda row: row.get("model_range_bucket")),
        ("headroom_bucket", lambda row: row.get("forecast_headroom_bucket")),
        ("uplift_bucket", lambda row: row.get("forecast_uplift_bucket")),
    ]
    for segment, getter in group_specs:
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        for row in rows:
            value = getter(row)
            if value in (None, ""):
                continue
            grouped[str(value)].append(row)
        for value, scoped_rows in sorted(grouped.items()):
            result.append({"scope": scope, "segment": segment, "segment_value": value, **calibration_metrics(scoped_rows)})
    return result


def build_intraday_temperature_rows(repo_root: Path) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    result = run_analysis(repo_root)
    peak_hours = load_station_peak_hours(repo_root)
    intraday_rows = []
    for row in result["intraday_rows"]:
        if row.get("realmax") is None or row.get("forecast_finalmax") is None:
            continue
        item = dict(row)
        item["forecast_error"] = float(row["realmax"]) - float(row["forecast_finalmax"])
        item["abs_error"] = abs(float(item["forecast_error"]))
        item["contract_hit"] = row.get("intraday_contract_hit")
        item["overforecast"] = item["forecast_error"] < 0
        item["underforecast"] = item["forecast_error"] > 0
        item["local_hour_float"] = parse_local_hour(row.get("local_time"))
        item["local_hour_bucket"] = local_hour_bucket(item["local_hour_float"])
        peak_local = peak_hours.get(row["icao"])
        item["station_peak_local"] = peak_local
        item["hours_to_peak"] = (peak_local - item["local_hour_float"]) if peak_local is not None and item["local_hour_float"] is not None else None
        item["hours_to_peak_bucket"] = hours_to_peak_bucket(item["hours_to_peak"])
        item["past_peak"] = item["hours_to_peak"] is not None and item["hours_to_peak"] < 0
        item["peak_locked"] = bool(row.get("locked")) or (row.get("day_state_final") or row.get("daystate")) == "PEAK_LOCKED"
        item["peak_regime"] = "past_peak_or_locked" if item["past_peak"] or item["peak_locked"] else "pre_peak"
        observed_floor = max(
            safe_float(row.get("metar_temp")) or float("-inf"),
            safe_float(row.get("observed_daymax")) or float("-inf"),
        )
        if observed_floor == float("-inf"):
            observed_floor = None
        item["observed_floor"] = observed_floor
        item["forecast_headroom"] = (
            float(row["forecast_finalmax"]) - observed_floor
            if observed_floor is not None and row.get("forecast_finalmax") is not None
            else None
        )
        item["forecast_headroom_bucket"] = headroom_bucket(item["forecast_headroom"])
        item["forecast_vs_model_avg"] = (
            float(row["forecast_finalmax"]) - float(row["model_avg"])
            if row.get("forecast_finalmax") is not None and row.get("model_avg") is not None
            else None
        )
        item["forecast_uplift_bucket"] = forecast_uplift_bucket(item["forecast_vs_model_avg"])
        item["consensus_status"] = row.get("consensus_status_final") or row.get("consensusstatus")
        item["nowcast_status"] = row.get("nowcast_status_final") or row.get("nowcaststatus")
        item["boundary_risk_status"] = row.get("boundary_risk_status_final") or row.get("boundaryriskstatus")
        item["day_state"] = row.get("day_state_final") or row.get("daystate")
        intraday_rows.append(item)

    station_day_rows = []
    for row in result["station_day_rows"]:
        item = dict(row)
        item["forecast_error"] = float(row["error"]) if row.get("error") is not None else None
        item["abs_error"] = abs(float(item["forecast_error"])) if item["forecast_error"] is not None else None
        item["overforecast"] = item["forecast_error"] is not None and item["forecast_error"] < 0
        item["underforecast"] = item["forecast_error"] is not None and item["forecast_error"] > 0
        observed_floor = max(
            safe_float(row.get("metar_temp")) or float("-inf"),
            safe_float(row.get("observed_daymax")) or float("-inf"),
        )
        if observed_floor == float("-inf"):
            observed_floor = None
        item["observed_floor"] = observed_floor
        item["forecast_headroom"] = (
            float(row["predictedmax"]) - observed_floor
            if observed_floor is not None and row.get("predictedmax") is not None
            else None
        )
        item["forecast_headroom_bucket"] = headroom_bucket(item["forecast_headroom"])
        item["forecast_vs_model_avg"] = (
            float(row["predictedmax"]) - float(row["model_avg"])
            if row.get("predictedmax") is not None and row.get("model_avg") is not None
            else None
        )
        item["forecast_uplift_bucket"] = forecast_uplift_bucket(item["forecast_vs_model_avg"])
        item["consensus_status"] = row.get("consensus_status_final") or row.get("consensusstatus")
        item["nowcast_status"] = row.get("nowcast_status_final") or row.get("nowcaststatus")
        item["boundary_risk_status"] = row.get("boundary_risk_status_final") or row.get("boundaryriskstatus")
        item["day_state"] = row.get("day_state_final") or row.get("daystate")
        station_day_rows.append(item)

    return intraday_rows, station_day_rows, result["intraday_trade_rows"]


def build_signal_audit(intraday_rows: Sequence[Dict]) -> Dict[str, object]:
    comparable = []
    for row in intraday_rows:
        if not row.get("actual_contract") or not row.get("last_signal_contract") or not row.get("best_signal_contract"):
            continue
        lastsignal = json.loads(row.get("lastsignal") or "{}")
        bestsignal = json.loads(row.get("bestsignal") or "{}")
        last_hit = row.get("last_signal_contract") == row.get("actual_contract")
        best_hit = row.get("best_signal_contract") == row.get("actual_contract")
        comparable.append(
            {
                "icao": row.get("icao"),
                "localdate": row.get("localdate"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "nowcast_status": row.get("nowcast_status"),
                "consensus_status": row.get("consensus_status"),
                "peak_regime": row.get("peak_regime"),
                "hours_to_peak_bucket": row.get("hours_to_peak_bucket"),
                "last_hit": last_hit,
                "best_hit": best_hit,
                "last_edge": safe_float(row.get("last_signal_edge_pct")),
                "best_edge": safe_float(row.get("best_signal_edge_pct")),
                "last_time": lastsignal.get("timestamp_utc"),
                "best_time": bestsignal.get("timestamp_utc"),
                "same_contract": row.get("last_signal_contract") == row.get("best_signal_contract"),
            }
        )
    if not comparable:
        return {"n": 0}

    best_hit_rate = mean([1.0 if row["best_hit"] else 0.0 for row in comparable]) or 0.0
    last_hit_rate = mean([1.0 if row["last_hit"] else 0.0 for row in comparable]) or 0.0
    best_beats_last = [row for row in comparable if row["best_hit"] and not row["last_hit"]]
    last_beats_best = [row for row in comparable if row["last_hit"] and not row["best_hit"]]
    both_wrong = [row for row in comparable if not row["best_hit"] and not row["last_hit"]]
    same_contract = [row for row in comparable if row["same_contract"]]
    different_contract = [row for row in comparable if not row["same_contract"]]
    best_higher_edge_but_worse = [
        row for row in comparable
        if (safe_float(row["best_edge"]) or 0.0) > (safe_float(row["last_edge"]) or 0.0)
        and row["last_hit"]
        and not row["best_hit"]
    ]

    breakdown = {}
    for segment in ("boundary_risk_status", "nowcast_status", "consensus_status", "peak_regime", "hours_to_peak_bucket"):
        counter = Counter(row.get(segment) for row in last_beats_best)
        breakdown[segment] = counter.most_common()

    return {
        "n": len(comparable),
        "best_hit_rate": best_hit_rate,
        "last_hit_rate": last_hit_rate,
        "best_edge_avg": mean([safe_float(row["best_edge"]) for row in comparable if row.get("best_edge") is not None]),
        "last_edge_avg": mean([safe_float(row["last_edge"]) for row in comparable if row.get("last_edge") is not None]),
        "best_beats_last_n": len(best_beats_last),
        "last_beats_best_n": len(last_beats_best),
        "both_wrong_n": len(both_wrong),
        "same_contract_n": len(same_contract),
        "different_contract_n": len(different_contract),
        "best_higher_edge_but_worse_n": len(best_higher_edge_but_worse),
        "breakdown": breakdown,
    }


def top_overforecast_segments(metric_rows: Sequence[Dict], scope: str, interesting_segments: Sequence[str], min_n: int = 25) -> List[Dict]:
    rows = []
    for row in metric_rows:
        if row["scope"] != scope or row["segment"] not in set(interesting_segments):
            continue
        if row["n"] < min_n or row.get("overforecast_share") is None or row.get("bias") is None:
            continue
        rows.append(row)
    rows.sort(key=lambda item: (float(item["overforecast_share"]), abs(float(item["bias"])), item["n"]), reverse=True)
    return rows[:15]


def station_bias_recommendations(station_metric_rows: Sequence[Dict]) -> List[str]:
    recs = []
    for row in station_metric_rows:
        if row["scope"] != "station_day_temperature" or row["segment"] != "station":
            continue
        if row["n"] < 3 or row.get("bias") is None:
            continue
        bias = float(row["bias"])
        if bias <= -0.4:
            correction = min(abs(bias) * 0.5, 0.5)
            recs.append(f"{row['segment_value']}: стартовая downward bias correction около {correction:.1f}°C (текущий bias {bias:.2f}°C, n={row['n']}).")
    return recs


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


def build_recommendations(metric_rows: Sequence[Dict], signal_audit: Dict[str, object]) -> List[str]:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in metric_rows}
    recs: List[str] = []

    overall_day = lookup.get(("station_day_temperature", "overall", "all"))
    overall_intraday = lookup.get(("intraday_temperature", "overall", "all"))
    if overall_day and overall_day.get("bias") is not None and float(overall_day["bias"]) <= -0.25:
        recs.append("Ввести общий anti-overforecast penalty на temperature layer: текущий финальный bias устойчиво отрицательный, а underforecast почти не встречается.")

    high_conf = lookup.get(("station_day_temperature", "confidence_bucket", "75+"))
    mid_conf = lookup.get(("station_day_temperature", "confidence_bucket", "55-64"))
    low_conf = lookup.get(("station_day_temperature", "confidence_bucket", "<55"))
    if high_conf and high_conf.get("mae") is not None:
        high_mae = float(high_conf["mae"])
        comparator = min(
            [
                float(row["mae"])
                for row in (mid_conf, low_conf)
                if row and row.get("mae") is not None
            ]
            or [high_mae]
        )
        if high_mae >= comparator:
            recs.append("Сделать confidence cap/rebucket: 75+ не должен выдаваться автоматически, пока low boundary risk + свежий METAR + low/medium nowcast + умеренный spread не подтверждают реальное качество.")

    peak_locked = lookup.get(("intraday_temperature", "peak_regime", "past_peak_or_locked"))
    pre_peak = lookup.get(("intraday_temperature", "peak_regime", "pre_peak"))
    if peak_locked and pre_peak and peak_locked.get("bias") is not None and pre_peak.get("bias") is not None:
        if float(peak_locked["bias"]) < float(pre_peak["bias"]) - 0.15:
            recs.append("После пика и в peak-locked режимах добавить shrinkage toward current temp / observed floor: именно там overforecast становится системнее.")

    uplift_high = lookup.get(("intraday_temperature", "uplift_bucket", ">1.0C"))
    uplift_low = lookup.get(("intraday_temperature", "uplift_bucket", "<=0.0C"))
    if uplift_high and uplift_high.get("mae") is not None and uplift_low and uplift_low.get("mae") is not None:
        if float(uplift_high["mae"]) > float(uplift_low["mae"]) + 0.3:
            recs.append("Если forecast сильно выше model_avg (>1°C uplift), включать shrinkage toward model median: большой uplift сейчас связан с худшей фактической ошибкой.")

    boundary_high = lookup.get(("intraday_temperature", "boundaryriskstatus", "high"))
    boundary_low = lookup.get(("intraday_temperature", "boundaryriskstatus", "low"))
    if boundary_high and boundary_low and boundary_high.get("mae") and boundary_low.get("mae"):
        if float(boundary_high["mae"]) > float(boundary_low["mae"]) + 0.25:
            recs.append("В high boundary risk режимах понижать temperature confidence и не позволять aggressive uplift без дополнительного подтверждения.")

    nowcast_high = lookup.get(("intraday_temperature", "nowcaststatus", "high"))
    nowcast_medium = lookup.get(("intraday_temperature", "nowcaststatus", "medium"))
    if nowcast_high and nowcast_medium and nowcast_high.get("mae") and nowcast_medium.get("mae"):
        if float(nowcast_high["mae"]) > float(nowcast_medium["mae"]) + 0.15:
            recs.append("High nowcast risk должен напрямую резать confidence bucket и headroom allowance, иначе модель продолжает завышать пик.")

    recs.extend(station_bias_recommendations(metric_rows))

    if signal_audit.get("n", 0):
        if float(signal_audit.get("best_hit_rate", 0.0)) <= float(signal_audit.get("last_hit_rate", 0.0)):
            recs.append("best_signal официально не считать ranking signal до нового доказательства: пока last_signal чаще ближе к факту, особенно в рискованных режимах.")
        if int(signal_audit.get("best_higher_edge_but_worse_n", 0)) > 0:
            recs.append("Если best_signal выбран только потому, что у него больше edge, это нужно штрафовать в fragile regimes: higher edge без лучшего hit-rate сейчас вреден.")

    recs.append("До любых пороговых изменений зафиксировать regression suite на calibration primitives: bias correction, confidence capping, headroom shrinkage и best-vs-last ranking.")
    deduped = []
    seen = set()
    for item in recs:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped[:10]


def recommended_regression_tests() -> List[str]:
    return [
        "Unit-test на вычисление `forecast_error` и contract hit для intraday rows с финальным closeout.",
        "Unit-test на `hours_to_peak_bucket` и `peak_regime`, чтобы post-peak / peak-locked дни не ехали после правок.",
        "Unit-test на `forecast_headroom_bucket` и shrinkage-trigger сценарии.",
        "Unit-test на `forecast_uplift_bucket` и protective clamp against large uplift above model_avg.",
        "Regression-test на confidence rebucketing: high-confidence bucket после калибровки должен быть не хуже mid bucket по synthetic replay cases.",
        "Regression-test на station-specific bias correction application without changing contract threshold mapping.",
        "Regression-test на best-vs-last ranking: best_signal не должен выигрывать только по edge без лучшего hit-rate.",
        "Smoke-test на stale/degraded runtime proxy: stale METAR и danger safety_status должны понижать confidence path, а не повышать его.",
        "Smoke-test на LTAC / unstable-source calibration path, чтобы special station не выпадала из bias-correction и confidence-capping logic.",
    ]


def implementation_plan(recommendations: Sequence[str]) -> List[str]:
    return [
        "Phase 0. Freeze baseline: сохранить текущие calibration metrics, station tables и signal-audit report как baseline перед любыми правками.",
        "Phase 1. Expand regression suite: добавить тесты на threshold mapping, intraday closeout join, bias correction, confidence rebucketing, headroom shrinkage и best-vs-last ranking.",
        "Phase 2. Temperature-only shadow calibration: локально применить anti-overforecast penalty и station bias correction без изменения trading thresholds; проверить replay по тем же snapshots.",
        "Phase 3. Confidence recalibration: cap/rebucket high-confidence и привязать его к boundary risk / nowcast / freshness / spread gates; снова сравнить MAE, bias, hit-rate.",
        "Phase 4. Signal ranking decision: если после calibration best_signal всё ещё хуже last_signal, официально исключить best_signal как ranking signal и оставить только audit/diagnostic роль.",
        "Phase 5. Acceptance gate before prod: принимать изменение только если bias уменьшается, overforecast share падает, 75+ bucket становится реально лучше low-confidence, а contract hit-rate не ухудшается.",
    ]


def render_report(
    intraday_rows: Sequence[Dict],
    station_day_rows: Sequence[Dict],
    metric_rows: Sequence[Dict],
    intraday_signal_audit: Dict[str, object],
    station_day_signal_audit: Dict[str, object],
    recommendations: Sequence[str],
    tests_to_add: Sequence[str],
    rollout_plan: Sequence[str],
) -> str:
    lookup = {(row["scope"], row["segment"], row["segment_value"]): row for row in metric_rows}
    overall_intraday = lookup[("intraday_temperature", "overall", "all")]
    overall_final = lookup[("station_day_temperature", "overall", "all")]
    station_rows = [
        row for row in metric_rows
        if row["scope"] == "station_day_temperature" and row["segment"] == "station"
    ]
    station_rows.sort(key=lambda item: abs(float(item["bias"])) if item.get("bias") is not None else 0.0, reverse=True)

    confidence_rows = [
        row for row in metric_rows
        if row["scope"] == "station_day_temperature" and row["segment"] == "confidence_bucket"
    ]
    confidence_rows.sort(key=lambda item: item["segment_value"])

    final_regime_rows = top_overforecast_segments(
        metric_rows,
        scope="station_day_temperature",
        interesting_segments=["station", "confidence_bucket", "boundaryriskstatus", "nowcaststatus", "consensusstatus", "daystate", "locked", "freshness_bucket", "model_range_bucket"],
        min_n=3,
    )
    intraday_regime_rows = top_overforecast_segments(
        metric_rows,
        scope="intraday_temperature",
        interesting_segments=["local_hour", "hours_to_peak_bucket", "peak_regime", "headroom_bucket", "uplift_bucket"],
        min_n=50,
    )

    breakdown_lines = []
    for segment, entries in (intraday_signal_audit.get("breakdown") or {}).items():
        if not entries:
            continue
        formatted = ", ".join(f"{label}={count}" for label, count in entries[:3])
        breakdown_lines.append(f"- {segment}: {formatted}")

    lines = [
        "# Temperature Calibration Pass",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Dataset",
        "",
        f"- Intraday matched forecast rows: **{len(intraday_rows)}**",
        f"- Final station-day closeouts: **{len(station_day_rows)}**",
        "- `hours_to_peak` считается по station `peak_local`, потому что точный final peak timestamp сейчас не пишется в statslog.",
        "",
        "## Overall Calibration Status",
        "",
        f"- Final-day bias: **{metric_or_blank(overall_final['bias'])}°C**",
        f"- Final-day MAE: **{metric_or_blank(overall_final['mae'])}°C**",
        f"- Final-day contract hit-rate: **{metric_or_blank(pct(overall_final['contract_hit_rate']), 1)}%**",
        f"- Final-day overforecast share: **{metric_or_blank(pct(overall_final['overforecast_share']), 1)}%**",
        f"- Intraday bias: **{metric_or_blank(overall_intraday['bias'])}°C**",
        f"- Intraday MAE: **{metric_or_blank(overall_intraday['mae'])}°C**",
        f"- Intraday contract hit-rate: **{metric_or_blank(pct(overall_intraday['contract_hit_rate']), 1)}%**",
        f"- Intraday overforecast share: **{metric_or_blank(pct(overall_intraday['overforecast_share']), 1)}%**",
        "",
        "Финальный closeout слой даёт устойчивый negative bias и overforecast. Полный intraday слой более смешанный: там есть естественный утренний underforecast, поэтому его нужно использовать как diagnostic lens по режимам, а не как единственный calibration target.",
        "",
        "## Station Breakdown",
        "",
        render_table(
            ["Station", "n", "Bias", "MAE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in station_rows
            ],
        ),
        "",
        "## Confidence Calibration",
        "",
        render_table(
            ["Bucket", "n", "Bias", "MAE", "Hit-rate", "Overforecast"],
            [
                [
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["contract_hit_rate"]), 1),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in confidence_rows
            ],
        ),
        "",
        "Вывод: high-confidence bucket пока не заслуживает свой статус. Если 75+ не стабильно лучше 55-64 по MAE и hit-rate, такой confidence нельзя использовать как верхний сигнал качества.",
        "",
        "## Где рождается overforecast",
        "",
        "### Final closeout hotspots",
        "",
        render_table(
            ["Segment", "Value", "n", "Bias", "MAE", "Overforecast"],
            [
                [
                    row["segment"],
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in final_regime_rows
            ],
        ),
        "",
        "### Intraday timing / regime diagnostics",
        "",
        render_table(
            ["Segment", "Value", "n", "Bias", "MAE", "Overforecast"],
            [
                [
                    row["segment"],
                    row["segment_value"],
                    row["n"],
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["mae"]),
                    metric_or_blank(pct(row["overforecast_share"]), 1),
                ]
                for row in intraday_regime_rows
            ],
        ),
        "",
        "Практически смотреть в первую очередь стоит на сочетания:",
        "",
        "- final closeout high-confidence days, которые всё равно завышают пик;",
        "- high boundary risk;",
        "- high nowcast risk;",
        "- stale/aging METAR;",
        "- forecast uplift above model average;",
        "",
        "## Best vs Last Signal Audit",
        "",
        f"- Station-day closeout comparable rows: **{station_day_signal_audit.get('n', 0)}**",
        f"- Station-day best hit-rate: **{metric_or_blank(pct(station_day_signal_audit.get('best_hit_rate')), 1)}%**",
        f"- Station-day last hit-rate: **{metric_or_blank(pct(station_day_signal_audit.get('last_hit_rate')), 1)}%**",
        f"- Intraday comparable rows: **{intraday_signal_audit.get('n', 0)}**",
        f"- Intraday best hit-rate: **{metric_or_blank(pct(intraday_signal_audit.get('best_hit_rate')), 1)}%**",
        f"- Intraday last hit-rate: **{metric_or_blank(pct(intraday_signal_audit.get('last_hit_rate')), 1)}%**",
        f"- Intraday best edge avg: **{metric_or_blank(pct(intraday_signal_audit.get('best_edge_avg')), 1)}%**",
        f"- Intraday last edge avg: **{metric_or_blank(pct(intraday_signal_audit.get('last_edge_avg')), 1)}%**",
        f"- Intraday best beats last: **{intraday_signal_audit.get('best_beats_last_n', 0)}**",
        f"- Intraday last beats best: **{intraday_signal_audit.get('last_beats_best_n', 0)}**",
        f"- Intraday best had higher edge but worse outcome: **{intraday_signal_audit.get('best_higher_edge_but_worse_n', 0)}**",
        "",
        "Почему best_signal нельзя автоматически считать лучше:",
        "",
        "- на station-day closeout у best всё ещё хуже hit-rate, чем у last;",
        "- на intraday срезе best выглядит чуть сильнее, но там подавляющее большинство случаев всё равно обеими сигналами промахивается;",
        "- в fragile regimes высокий edge у best_signal не конвертируется в достаточно надёжный выигрыш по факту дня.",
        "",
    ]
    lines.extend(breakdown_lines or ["- breakdown недостаточно богатый, но уже видно, что проблема концентрируется в risk-heavy режимах."])
    lines.extend(
        [
            "",
            "## Calibration Recommendations",
            "",
        ]
    )
    lines.extend([f"{index}. {item}" for index, item in enumerate(recommendations, start=1)])
    lines.extend(
        [
            "",
            "## Regression Tests To Add Before Any Logic Change",
            "",
        ]
    )
    lines.extend([f"- {item}" for item in tests_to_add])
    lines.extend(
        [
            "",
            "## Implementation Plan",
            "",
        ]
    )
    lines.extend([f"{index}. {item}" for index, item in enumerate(rollout_plan, start=1)])
    lines.extend(
        [
            "",
            "## Acceptance Criteria",
            "",
            "- общий bias должен стать ближе к нулю;",
            "- overforecast share должен снизиться;",
            "- high-confidence bucket должен быть реально лучше low-confidence по MAE и hit-rate;",
            "- best_signal либо становится лучше last_signal, либо официально перестаёт использоваться как ranking signal;",
            "- contract hit-rate и decision accuracy не должны ухудшиться после temperature calibration pass.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_calibration(repo_root: Path) -> Dict[str, object]:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(repo_root)
    metric_rows = build_metric_rows(intraday_rows, "intraday_temperature")
    metric_rows.extend(build_metric_rows(station_day_rows, "station_day_temperature"))
    intraday_signal_audit = build_signal_audit(intraday_rows)
    station_day_signal_audit = best_vs_last_signal(run_analysis(repo_root)["station_day_rows"])
    recommendations = build_recommendations(metric_rows, station_day_signal_audit)
    tests_to_add = recommended_regression_tests()
    rollout_plan = implementation_plan(recommendations)
    report = render_report(
        intraday_rows,
        station_day_rows,
        metric_rows,
        intraday_signal_audit,
        station_day_signal_audit,
        recommendations,
        tests_to_add,
        rollout_plan,
    )
    return {
        "intraday_rows": intraday_rows,
        "station_day_rows": station_day_rows,
        "metric_rows": metric_rows,
        "intraday_signal_audit": intraday_signal_audit,
        "station_day_signal_audit": station_day_signal_audit,
        "recommendations": recommendations,
        "tests_to_add": tests_to_add,
        "rollout_plan": rollout_plan,
        "report": report,
    }


def main() -> None:
    result = run_calibration(REPO_ROOT)
    report_path = REPO_ROOT / REPORT_PATH
    metrics_path = REPO_ROOT / METRICS_CSV_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result["report"], encoding="utf-8")
    write_csv(metrics_path, result["metric_rows"])
    print(f"Wrote {report_path}")
    print(f"Wrote {metrics_path}")


if __name__ == "__main__":
    main()
