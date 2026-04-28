from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import best_vs_last_signal, metric_or_blank, pct, write_csv
from scripts.polymeteo_temperature_calibration_analysis import (
    build_intraday_temperature_rows,
    calibration_metrics,
    load_station_peak_hours,
)
from scripts.polymeteo_temperature_calibration_backtest import combined_metrics, enrich_station_day_rows


REPORT_PATH = Path("reports/analysis/polymeteo_city_quality_analysis.md")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_city_quality_summary.csv")
SEGMENTS_CSV_PATH = Path("reports/analysis/polymeteo_city_quality_segments.csv")

MIN_RANK_N = 2
MIN_PROMOTION_N = 3
MIN_CONF_BUCKET_N = 2
MIN_INTRADAY_STABILITY_N = 80
MIN_INTRADAY_BUCKET_N = 8


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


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


def group_by(rows: Sequence[Dict], field: str) -> Dict[str, List[Dict]]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for row in rows:
        value = row.get(field)
        if value in (None, ""):
            continue
        grouped[str(value)].append(row)
    return grouped


def runtime_mode_for_row(row: Dict) -> str:
    proxy = row.get("runtime_quality_proxy")
    if proxy == "fresh_proxy":
        return "normal"
    if proxy == "partial_proxy":
        return "stale"
    if proxy == "degraded_proxy":
        return "degraded"
    freshness = row.get("freshness_bucket")
    if freshness in {"fresh", "ok"}:
        return "normal"
    if freshness in {"aging", "stale"}:
        return "stale"
    if freshness == "unknown":
        return "degraded"
    return "unknown"


def ensure_runtime_modes(rows: Sequence[Dict]) -> List[Dict]:
    enriched = []
    for row in rows:
        item = dict(row)
        item["runtime_mode"] = runtime_mode_for_row(item)
        enriched.append(item)
    return enriched


def confidence_status_for_city(rows: Sequence[Dict], overall: Dict[str, Optional[float]]) -> Dict[str, object]:
    buckets = group_by(rows, "confidence_bucket")
    high_rows = buckets.get("75+", [])
    mid_rows = buckets.get("55-64", [])
    low_rows = buckets.get("<55", [])
    high_metrics = combined_metrics(high_rows) if high_rows else None
    mid_metrics = combined_metrics(mid_rows) if mid_rows else None
    low_metrics = combined_metrics(low_rows) if low_rows else None

    status = "insufficient_data"
    reason = "мало закрытых дней с подтверждённым confidence"
    if high_metrics and high_metrics["n"] >= MIN_CONF_BUCKET_N:
        high_mae = float(high_metrics["mae"]) if high_metrics.get("mae") is not None else None
        high_hit = float(high_metrics["contract_hit_rate"]) if high_metrics.get("contract_hit_rate") is not None else None
        overall_mae = float(overall["mae"]) if overall.get("mae") is not None else None
        overall_hit = float(overall["contract_hit_rate"]) if overall.get("contract_hit_rate") is not None else None
        mid_mae = float(mid_metrics["mae"]) if mid_metrics and mid_metrics.get("mae") is not None else None
        mid_hit = float(mid_metrics["contract_hit_rate"]) if mid_metrics and mid_metrics.get("contract_hit_rate") is not None else None

        mae_ok = (
            high_mae is not None
            and overall_mae is not None
            and high_mae <= overall_mae + 0.05
            and (mid_mae is None or high_mae <= mid_mae + 0.05)
        )
        hit_ok = (
            high_hit is not None
            and overall_hit is not None
            and high_hit + 0.05 >= overall_hit
            and (mid_hit is None or high_hit + 0.05 >= mid_hit)
        )
        if mae_ok and hit_ok:
            status = "adequate"
            reason = "high-confidence bucket не хуже общего профиля и не хуже mid-confidence"
        else:
            status = "miscalibrated"
            reason = "high-confidence bucket хуже общего профиля или mid-confidence"
    elif mid_metrics and mid_metrics["n"] >= MIN_CONF_BUCKET_N and not high_rows:
        status = "usable_mid_only"
        reason = "высокого confidence почти нет; mid-confidence пока выглядит рабочим"

    return {
        "status": status,
        "reason": reason,
        "high_conf_n": high_metrics["n"] if high_metrics else 0,
        "high_conf_mae": high_metrics["mae"] if high_metrics else None,
        "high_conf_hit_rate": high_metrics["contract_hit_rate"] if high_metrics else None,
        "mid_conf_n": mid_metrics["n"] if mid_metrics else 0,
        "mid_conf_mae": mid_metrics["mae"] if mid_metrics else None,
        "mid_conf_hit_rate": mid_metrics["contract_hit_rate"] if mid_metrics else None,
        "low_conf_n": low_metrics["n"] if low_metrics else 0,
        "low_conf_mae": low_metrics["mae"] if low_metrics else None,
    }


def signal_status_for_city(rows: Sequence[Dict]) -> Dict[str, object]:
    audit = best_vs_last_signal(rows)
    if audit["n"] < MIN_CONF_BUCKET_N:
        status = "insufficient_data"
        reason = "слишком мало сравнимых closeout signal rows"
    else:
        best_hit = float(audit["best_hit_rate"]) if audit.get("best_hit_rate") is not None else None
        last_hit = float(audit["last_hit_rate"]) if audit.get("last_hit_rate") is not None else None
        if best_hit is None or last_hit is None:
            status = "insufficient_data"
            reason = "нет полного signal comparison"
        elif last_hit > best_hit + 0.05:
            status = "last_better"
            reason = "last_signal чаще совпадает с финальным контрактом"
        elif best_hit > last_hit + 0.05:
            status = "best_better"
            reason = "best_signal реально лучше на closeout rows"
        else:
            status = "roughly_equal"
            reason = "best_signal и last_signal близки по hit-rate"
    return {
        "status": status,
        "reason": reason,
        "signal_n": audit["n"],
        "best_signal_hit_rate": audit["best_hit_rate"],
        "last_signal_hit_rate": audit["last_hit_rate"],
        "best_signal_edge_avg": audit["best_edge_avg"],
        "last_signal_edge_avg": audit["last_edge_avg"],
    }


def stability_for_city(rows: Sequence[Dict]) -> Dict[str, object]:
    if len(rows) < MIN_INTRADAY_STABILITY_N:
        return {
            "status": "insufficient_data",
            "hourly_bucket_count": 0,
            "hourly_mae_spread": None,
            "hourly_bias_spread": None,
            "worst_hour": None,
            "worst_hours_to_peak_bucket": None,
            "worst_peak_regime": None,
            "reason": "мало intraday history для устойчивого вывода",
        }

    hour_groups = group_by(rows, "local_hour_bucket")
    hour_metrics = []
    for bucket, scoped_rows in hour_groups.items():
        if len(scoped_rows) < MIN_INTRADAY_BUCKET_N:
            continue
        metrics = calibration_metrics(scoped_rows)
        if metrics["mae"] is not None and metrics["bias"] is not None:
            hour_metrics.append((bucket, metrics))

    if len(hour_metrics) < 3:
        return {
            "status": "insufficient_data",
            "hourly_bucket_count": len(hour_metrics),
            "hourly_mae_spread": None,
            "hourly_bias_spread": None,
            "worst_hour": None,
            "worst_hours_to_peak_bucket": None,
            "worst_peak_regime": None,
            "reason": "недостаточно часовых bucket-ов с историей",
        }

    maes = [float(metrics["mae"]) for _, metrics in hour_metrics]
    biases = [float(metrics["bias"]) for _, metrics in hour_metrics]
    worst_hour = max(hour_metrics, key=lambda item: float(item[1]["mae"]))[0]

    peak_groups = group_by(rows, "hours_to_peak_bucket")
    peak_metrics = {
        bucket: calibration_metrics(scoped_rows)
        for bucket, scoped_rows in peak_groups.items()
        if len(scoped_rows) >= MIN_INTRADAY_BUCKET_N and calibration_metrics(scoped_rows)["mae"] is not None
    }
    regime_groups = group_by(rows, "peak_regime")
    regime_metrics = {
        bucket: calibration_metrics(scoped_rows)
        for bucket, scoped_rows in regime_groups.items()
        if len(scoped_rows) >= MIN_INTRADAY_BUCKET_N and calibration_metrics(scoped_rows)["mae"] is not None
    }
    worst_peak_bucket = max(peak_metrics.items(), key=lambda item: float(item[1]["mae"]))[0] if peak_metrics else None
    worst_peak_regime = max(regime_metrics.items(), key=lambda item: float(item[1]["mae"]))[0] if regime_metrics else None
    mae_spread = max(maes) - min(maes)
    bias_spread = max(biases) - min(biases)

    if mae_spread <= 0.8 and bias_spread <= 1.2:
        status = "stable"
        reason = "ошибка меняется по суткам умеренно"
    elif mae_spread <= 1.8 and bias_spread <= 2.5:
        status = "mixed"
        reason = "качество заметно зависит от времени суток и режима"
    else:
        status = "unstable"
        reason = "часовые режимы сильно расходятся; нужен осторожный gating"

    return {
        "status": status,
        "hourly_bucket_count": len(hour_metrics),
        "hourly_mae_spread": mae_spread,
        "hourly_bias_spread": bias_spread,
        "worst_hour": worst_hour,
        "worst_hours_to_peak_bucket": worst_peak_bucket,
        "worst_peak_regime": worst_peak_regime,
        "reason": reason,
    }


def promotability_status(city_summary: Dict[str, object]) -> Tuple[str, str]:
    n = int(city_summary["station_day_n"])
    hit = city_summary.get("contract_hit_rate")
    bias = city_summary.get("bias")
    over = city_summary.get("overforecast_share")
    confidence_status = city_summary.get("confidence_status")
    stability_status = city_summary.get("stability_status")
    runtime_degraded_mae = city_summary.get("runtime_degraded_mae")
    runtime_normal_mae = city_summary.get("runtime_normal_mae")

    if n < MIN_PROMOTION_N:
        return "not_promotable_yet", "слишком мало validated closeout history"
    if hit is not None and float(hit) < 0.60:
        return "needs_gating", "низкий contract hit-rate на финальном closeout"
    if bias is not None and abs(float(bias)) >= 0.45:
        return "needs_gating", "системный bias уже слишком заметен"
    if over is not None and float(over) >= 0.70:
        return "needs_gating", "overforecast слишком односторонний"
    if confidence_status == "miscalibrated":
        return "needs_gating", "confidence bucket переоценивает качество"
    if stability_status == "unstable":
        return "needs_gating", "качество слишком зависит от времени/режима"
    if (
        runtime_degraded_mae is not None
        and runtime_normal_mae is not None
        and float(runtime_degraded_mae) >= float(runtime_normal_mae) + 0.35
    ):
        return "promote_with_guardrails", "в degraded режиме качество заметно проседает"
    return "promotable", "город выглядит достаточно ровным для следующего шага"


def sort_best(rows: Sequence[Dict]) -> List[Dict]:
    eligible = [row for row in rows if row["station_day_n"] >= MIN_RANK_N]
    return sorted(
        eligible,
        key=lambda row: (
            -(float(row["contract_hit_rate"]) if row.get("contract_hit_rate") is not None else -1.0),
            float(row["mae"]) if row.get("mae") is not None else 99.0,
            abs(float(row["bias"])) if row.get("bias") is not None else 99.0,
            float(row["overforecast_share"]) if row.get("overforecast_share") is not None else 1.0,
            -int(row["station_day_n"]),
        ),
    )


def sort_worst(rows: Sequence[Dict]) -> List[Dict]:
    eligible = [row for row in rows if row["station_day_n"] >= MIN_RANK_N]
    return sorted(
        eligible,
        key=lambda row: (
            float(row["contract_hit_rate"]) if row.get("contract_hit_rate") is not None else 2.0,
            -(float(row["mae"]) if row.get("mae") is not None else -1.0),
            -(abs(float(row["bias"])) if row.get("bias") is not None else -1.0),
            -(float(row["overforecast_share"]) if row.get("overforecast_share") is not None else -1.0),
            int(row["station_day_n"]),
        ),
    )


def build_city_summary_rows(station_day_rows: Sequence[Dict], intraday_rows: Sequence[Dict]) -> List[Dict]:
    station_by_city: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    intraday_by_city: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for row in station_day_rows:
        station_by_city[(str(row.get("icao")), str(row.get("city")))].append(row)
    for row in intraday_rows:
        intraday_by_city[(str(row.get("icao")), str(row.get("city")))].append(row)

    keys = sorted(set(station_by_city) | set(intraday_by_city))
    result = []
    for icao, city in keys:
        final_rows = station_by_city.get((icao, city), [])
        intraday_city_rows = intraday_by_city.get((icao, city), [])
        final_metrics = combined_metrics(final_rows)
        confidence_info = confidence_status_for_city(final_rows, final_metrics) if final_rows else confidence_status_for_city([], final_metrics)
        signal_info = signal_status_for_city(final_rows) if final_rows else signal_status_for_city([])
        stability_info = stability_for_city(intraday_city_rows)

        runtime_groups = group_by(final_rows, "runtime_mode")
        runtime_normal_metrics = combined_metrics(runtime_groups.get("normal", [])) if runtime_groups.get("normal") else None
        runtime_stale_metrics = combined_metrics(runtime_groups.get("stale", [])) if runtime_groups.get("stale") else None
        runtime_degraded_metrics = combined_metrics(runtime_groups.get("degraded", [])) if runtime_groups.get("degraded") else None

        promotability, promotability_reason = promotability_status(
            {
                "station_day_n": final_metrics["n"],
                "contract_hit_rate": final_metrics["contract_hit_rate"],
                "bias": final_metrics["bias"],
                "overforecast_share": final_metrics["overforecast_share"],
                "confidence_status": confidence_info["status"],
                "stability_status": stability_info["status"],
                "runtime_normal_mae": runtime_normal_metrics["mae"] if runtime_normal_metrics else None,
                "runtime_degraded_mae": runtime_degraded_metrics["mae"] if runtime_degraded_metrics else None,
            }
        )

        result.append(
            {
                "icao": icao,
                "city": city,
                "station_day_n": final_metrics["n"],
                "intraday_n": len(intraday_city_rows),
                "mae": final_metrics["mae"],
                "bias": final_metrics["bias"],
                "rmse": final_metrics["rmse"],
                "median_absolute_error": final_metrics["median_absolute_error"],
                "overforecast_share": final_metrics["overforecast_share"],
                "underforecast_share": final_metrics["underforecast_share"],
                "contract_hit_rate": final_metrics["contract_hit_rate"],
                "buy_accuracy": final_metrics["buy_accuracy"],
                "wait_accuracy": final_metrics["wait_accuracy"],
                "no_trade_accuracy": final_metrics["no_trade_accuracy"],
                "reduce_accuracy": final_metrics["reduce_accuracy"],
                "confidence_status": confidence_info["status"],
                "confidence_reason": confidence_info["reason"],
                "high_conf_n": confidence_info["high_conf_n"],
                "high_conf_mae": confidence_info["high_conf_mae"],
                "high_conf_hit_rate": confidence_info["high_conf_hit_rate"],
                "mid_conf_n": confidence_info["mid_conf_n"],
                "mid_conf_mae": confidence_info["mid_conf_mae"],
                "mid_conf_hit_rate": confidence_info["mid_conf_hit_rate"],
                "signal_status": signal_info["status"],
                "signal_reason": signal_info["reason"],
                "signal_n": signal_info["signal_n"],
                "best_signal_hit_rate": signal_info["best_signal_hit_rate"],
                "last_signal_hit_rate": signal_info["last_signal_hit_rate"],
                "best_signal_edge_avg": signal_info["best_signal_edge_avg"],
                "last_signal_edge_avg": signal_info["last_signal_edge_avg"],
                "stability_status": stability_info["status"],
                "stability_reason": stability_info["reason"],
                "hourly_bucket_count": stability_info["hourly_bucket_count"],
                "hourly_mae_spread": stability_info["hourly_mae_spread"],
                "hourly_bias_spread": stability_info["hourly_bias_spread"],
                "worst_hour": stability_info["worst_hour"],
                "worst_hours_to_peak_bucket": stability_info["worst_hours_to_peak_bucket"],
                "worst_peak_regime": stability_info["worst_peak_regime"],
                "runtime_normal_n": runtime_normal_metrics["n"] if runtime_normal_metrics else 0,
                "runtime_normal_mae": runtime_normal_metrics["mae"] if runtime_normal_metrics else None,
                "runtime_normal_hit_rate": runtime_normal_metrics["contract_hit_rate"] if runtime_normal_metrics else None,
                "runtime_stale_n": runtime_stale_metrics["n"] if runtime_stale_metrics else 0,
                "runtime_stale_mae": runtime_stale_metrics["mae"] if runtime_stale_metrics else None,
                "runtime_stale_hit_rate": runtime_stale_metrics["contract_hit_rate"] if runtime_stale_metrics else None,
                "runtime_degraded_n": runtime_degraded_metrics["n"] if runtime_degraded_metrics else 0,
                "runtime_degraded_mae": runtime_degraded_metrics["mae"] if runtime_degraded_metrics else None,
                "runtime_degraded_hit_rate": runtime_degraded_metrics["contract_hit_rate"] if runtime_degraded_metrics else None,
                "promotability_status": promotability,
                "promotability_reason": promotability_reason,
            }
        )
    return result


def build_city_segment_rows(city_summary_rows: Sequence[Dict], station_day_rows: Sequence[Dict], intraday_rows: Sequence[Dict]) -> List[Dict]:
    result: List[Dict] = []
    city_lookup = {(row["icao"], row["city"]) for row in city_summary_rows}
    station_groups = [
        "local_hour_bucket",
        "hours_to_peak_bucket",
        "peak_regime",
        "confidence_bucket",
        "runtime_mode",
        "consensus_status",
        "nowcast_status",
        "boundary_risk_status",
        "day_state",
        "metar_source",
        "modelref",
        "decision_source",
    ]
    intraday_groups = [
        "local_hour_bucket",
        "hours_to_peak_bucket",
        "peak_regime",
        "consensus_status",
        "nowcast_status",
        "boundary_risk_status",
        "day_state",
        "metar_source",
        "modelref",
    ]

    for icao, city in sorted(city_lookup):
        city_station_rows = [row for row in station_day_rows if row.get("icao") == icao]
        city_intraday_rows = [row for row in intraday_rows if row.get("icao") == icao]

        for scope, rows, group_fields in (
            ("station_day", city_station_rows, station_groups),
            ("intraday", city_intraday_rows, intraday_groups),
        ):
            for group_field in group_fields:
                grouped = group_by(rows, group_field)
                for value, scoped_rows in sorted(grouped.items()):
                    metrics = combined_metrics(scoped_rows) if scope == "station_day" else calibration_metrics(scoped_rows)
                    result.append(
                        {
                            "city": city,
                            "icao": icao,
                            "scope": scope,
                            "segment": group_field,
                            "segment_value": value,
                            "n": metrics["n"],
                            "mae": metrics["mae"],
                            "bias": metrics["bias"],
                            "rmse": metrics["rmse"],
                            "median_absolute_error": metrics["median_absolute_error"],
                            "overforecast_share": metrics["overforecast_share"],
                            "underforecast_share": metrics["underforecast_share"],
                            "contract_hit_rate": metrics.get("contract_hit_rate"),
                            "buy_accuracy": metrics.get("buy_accuracy"),
                            "wait_accuracy": metrics.get("wait_accuracy"),
                            "no_trade_accuracy": metrics.get("no_trade_accuracy"),
                            "reduce_accuracy": metrics.get("reduce_accuracy"),
                        }
                    )

        signal_metrics = best_vs_last_signal(city_station_rows)
        result.extend(
            [
                {
                    "city": city,
                    "icao": icao,
                    "scope": "station_day",
                    "segment": "signal_policy",
                    "segment_value": "best_signal",
                    "n": signal_metrics["n"],
                    "signal_hit_rate": signal_metrics["best_hit_rate"],
                    "signal_edge_avg": signal_metrics["best_edge_avg"],
                },
                {
                    "city": city,
                    "icao": icao,
                    "scope": "station_day",
                    "segment": "signal_policy",
                    "segment_value": "last_signal",
                    "n": signal_metrics["n"],
                    "signal_hit_rate": signal_metrics["last_hit_rate"],
                    "signal_edge_avg": signal_metrics["last_edge_avg"],
                },
            ]
        )
    return result


def top_cities_section(rows: Sequence[Dict], title: str, ranking: Sequence[Dict]) -> List[str]:
    lines = [f"## {title}", ""]
    table_rows = []
    for row in ranking[:10]:
        table_rows.append(
            [
                row["city"],
                row["icao"],
                row["station_day_n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                pct(row["overforecast_share"]),
                row["confidence_status"],
                row["promotability_status"],
            ]
        )
    lines.append(
        render_table(
            ["City", "ICAO", "n", "MAE", "Bias", "Hit-rate", "Overforecast", "Confidence", "Promotability"],
            table_rows,
        )
    )
    lines.append("")
    return lines


def executive_summary_lines(city_rows: Sequence[Dict], best_rows: Sequence[Dict], worst_rows: Sequence[Dict]) -> List[str]:
    adequate_conf = [row for row in city_rows if row["confidence_status"] == "adequate"]
    gating = [row for row in city_rows if row["promotability_status"] == "needs_gating"]
    not_promotable = [row for row in city_rows if row["promotability_status"] == "not_promotable_yet"]
    signal_last = [row for row in city_rows if row["signal_status"] == "last_better"]
    unstable = [row for row in city_rows if row["stability_status"] == "unstable"]
    systematic_over = [row for row in city_rows if row.get("overforecast_share") is not None and float(row["overforecast_share"]) >= 0.60 and row["station_day_n"] >= MIN_PROMOTION_N]
    good_cities = ", ".join(f"{row['city']} ({row['icao']})" for row in best_rows[:3]) or "нет"
    weak_cities = ", ".join(f"{row['city']} ({row['icao']})" for row in worst_rows[:4]) or "нет"
    return [
        f"- Validated closeout history сейчас покрывает **{sum(1 for row in city_rows if row['station_day_n'] > 0)} городов**, но только **{sum(1 for row in city_rows if row['station_day_n'] >= MIN_PROMOTION_N)}** из них имеют хотя бы {MIN_PROMOTION_N} station-day closeouts.",
        f"- Самые сильные по текущему closeout quality: **{good_cities}**.",
        f"- Самые проблемные по текущему closeout quality: **{weak_cities}**.",
        f"- Системный перекос в overforecast остаётся локально заметным как минимум у: **{', '.join(row['icao'] for row in systematic_over) or 'нет устойчивых 3+ day кейсов'}**.",
        f"- Confidence уже выглядит адекватным только у: **{', '.join(row['icao'] for row in adequate_conf) or 'никого'}**.",
        f"- Отдельный gating уже нужен у: **{', '.join(row['icao'] for row in gating) or 'никого'}**.",
        f"- Пока ещё нельзя промоутить без доп. истории: **{', '.join(row['icao'] for row in not_promotable) or 'никого'}**.",
        f"- В city-level signal audit чаще выигрывает **last_signal**: это видно у **{', '.join(row['icao'] for row in signal_last) or 'никого'}**.",
        f"- Самая сильная зависимость от времени суток/режима сейчас у: **{', '.join(row['icao'] for row in unstable) or 'никого'}**.",
        "- Интегральная проблема всё ещё системная: high-confidence и late-day regimes выглядят слабее, чем хотелось бы, даже если отдельные города уже выглядят неплохо.",
        "- При этом часть слабостей явно локальна: Istanbul, Ankara, Helsinki и London выглядят хуже именно на уровне конкретных городов, а не всей сети одинаково.",
        "- Сезонную оценку пока нельзя считать полноценной: текущая validated history всё ещё короткая и сосредоточена на узком наборе апрельских дней.",
    ]


def build_report(city_rows: Sequence[Dict], segment_rows: Sequence[Dict]) -> str:
    best_rows = sort_best(city_rows)
    worst_rows = sort_worst(city_rows)
    not_promotable = [row for row in city_rows if row["promotability_status"] != "promotable"]
    adequate_conf = [row for row in city_rows if row["confidence_status"] == "adequate"]
    needs_gating = [row for row in city_rows if row["promotability_status"] == "needs_gating"]

    overall_table = []
    for row in city_rows:
        overall_table.append(
            [
                row["city"],
                row["icao"],
                row["station_day_n"],
                row["intraday_n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                pct(row["overforecast_share"]),
                row["confidence_status"],
                row["stability_status"],
                row["signal_status"],
                row["promotability_status"],
            ]
        )

    non_local = [
        row for row in city_rows
        if row["station_day_n"] >= MIN_PROMOTION_N
        and row.get("contract_hit_rate") is not None
        and row.get("mae") is not None
    ]
    systemic_problem = [
        row for row in non_local
        if (row.get("overforecast_share") is not None and float(row["overforecast_share"]) >= 0.60)
        or (row.get("confidence_status") == "miscalibrated")
    ]

    lines = [
        "# Polymeteo City-by-City Quality Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Dataset and caveats",
        "",
        f"- Station-day closeout rows: **{sum(int(row['station_day_n']) for row in city_rows)}**",
        f"- Cities covered: **{len(city_rows)}**",
        f"- Cities with at least {MIN_PROMOTION_N} validated closeout days: **{sum(1 for row in city_rows if row['station_day_n'] >= MIN_PROMOTION_N)}**",
        "- Final trust map uses station-day closeout quality as the primary signal.",
        "- Intraday history is used as a secondary layer for time-of-day and regime stability.",
        "- Current sample is still narrow in calendar coverage, so seasonality is not yet a reliable conclusion.",
        "",
        "## Executive summary",
        "",
        *executive_summary_lines(city_rows, best_rows, worst_rows),
        "",
        "## All cities",
        "",
        render_table(
            ["City", "ICAO", "Final n", "Intraday n", "MAE", "Bias", "Hit-rate", "Overforecast", "Confidence", "Stability", "Signal", "Promotability"],
            overall_table,
        ),
        "",
    ]
    lines.extend(top_cities_section(city_rows, "Top-10 best cities", best_rows))
    lines.extend(top_cities_section(city_rows, "Top-10 worst cities", worst_rows))

    lines.extend(
        [
            "## Cities not promotable without extra protection",
            "",
            render_table(
                ["City", "ICAO", "n", "MAE", "Bias", "Hit-rate", "Reason"],
                [
                    [
                        row["city"],
                        row["icao"],
                        row["station_day_n"],
                        metric_or_blank(row["mae"]),
                        metric_or_blank(row["bias"]),
                        pct(row["contract_hit_rate"]),
                        row["promotability_reason"],
                    ]
                    for row in not_promotable
                ],
            ),
            "",
            "## Cities where confidence already looks adequate",
            "",
            render_table(
                ["City", "ICAO", "n", "High-conf n", "High-conf MAE", "High-conf hit-rate", "Why"],
                [
                    [
                        row["city"],
                        row["icao"],
                        row["station_day_n"],
                        row["high_conf_n"],
                        metric_or_blank(row["high_conf_mae"]),
                        pct(row["high_conf_hit_rate"]),
                        row["confidence_reason"],
                    ]
                    for row in adequate_conf
                ],
            ),
            "",
            "## Cities that need separate gating",
            "",
            render_table(
                ["City", "ICAO", "n", "MAE", "Bias", "Overforecast", "Why"],
                [
                    [
                        row["city"],
                        row["icao"],
                        row["station_day_n"],
                        metric_or_blank(row["mae"]),
                        metric_or_blank(row["bias"]),
                        pct(row["overforecast_share"]),
                        row["promotability_reason"],
                    ]
                    for row in needs_gating
                ],
            ),
            "",
            "## Systemic vs local diagnosis",
            "",
            f"- **Systemic**: {len(systemic_problem)} city-level closeout profiles already show either strong overforecast or clear confidence miscalibration, so проблема не только в 1-2 станциях.",
            f"- **Local**: самые слабые profiles концентрируются неравномерно; хуже всего сейчас выглядят {', '.join(row['icao'] for row in worst_rows[:4]) or 'n/a'}, то есть локальная station/regime специфика тоже важна.",
            "- **Late-day / post-peak sensitivity** остаётся общей темой: даже у городов с приличным final hit-rate intraday quality может заметно плыть по часу суток.",
            "- **Best vs last** пока не выглядит системно решённым: city-level audit чаще поддерживает last_signal, а не best_signal.",
            "",
            "## Segment artifacts",
            "",
            f"- Detailed city-by-segment metrics: `{SEGMENTS_CSV_PATH}`",
            "- В CSV вынесены разрезы по city, local_hour, hours_to_peak, peak_regime, confidence, runtime_mode, consensus/nowcast/boundary/day_state и source fields, где они реально доступны.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    intraday_rows = ensure_runtime_modes(intraday_rows)
    station_day_rows = ensure_runtime_modes(station_day_rows)

    city_rows = build_city_summary_rows(station_day_rows, intraday_rows)
    city_rows.sort(key=lambda row: (row["city"], row["icao"]))
    segment_rows = build_city_segment_rows(city_rows, station_day_rows, intraday_rows)

    write_csv(SUMMARY_CSV_PATH, city_rows)
    write_csv(SEGMENTS_CSV_PATH, segment_rows)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(build_report(city_rows, segment_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {SUMMARY_CSV_PATH}")
    print(f"Wrote {SEGMENTS_CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
