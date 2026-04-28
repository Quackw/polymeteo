from __future__ import annotations

import math
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv
from scripts.polymeteo_city_confidence_analysis import build_summary_rows as build_confidence_summary_rows
from scripts.polymeteo_city_quality_analysis import build_city_summary_rows, ensure_runtime_modes
from scripts.polymeteo_stability_over_time import build_daily_rows, summarize_stability
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows, load_station_peak_hours
from scripts.polymeteo_temperature_calibration_backtest import enrich_station_day_rows


REPORT_PATH = Path("reports/analysis/polymeteo_city_decision_grade.md")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_city_decision_grade_summary.csv")
CI_CSV_PATH = Path("reports/analysis/polymeteo_city_decision_grade_ci.csv")

MIN_MEDIUM_TRUST_N = 3
MIN_HIGH_TRUST_N = 5
CI_BOOTSTRAP_ITERATIONS = 2000
CI_RANDOM_SEED = 20260419


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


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


def forecast_errors(rows: Sequence[Dict]) -> List[float]:
    values = []
    for row in rows:
        value = row.get("forecast_error")
        if value is None:
            continue
        values.append(float(value))
    return values


def bootstrap_ci(
    values: Sequence[float],
    stat_fn,
    *,
    iterations: int = CI_BOOTSTRAP_ITERATIONS,
    seed: int = CI_RANDOM_SEED,
) -> Tuple[Optional[float], Optional[float]]:
    if len(values) < 2:
        return None, None
    rng = random.Random(seed + len(values))
    stats = []
    n = len(values)
    for _ in range(iterations):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        stats.append(float(stat_fn(sample)))
    stats.sort()
    lo_idx = int(0.025 * len(stats))
    hi_idx = int(0.975 * len(stats))
    hi_idx = min(hi_idx, len(stats) - 1)
    return stats[lo_idx], stats[hi_idx]


def wilson_interval(successes: int, n: int, z: float = 1.96) -> Tuple[Optional[float], Optional[float]]:
    if n <= 0:
        return None, None
    phat = successes / n
    denominator = 1.0 + (z * z / n)
    center = (phat + z * z / (2.0 * n)) / denominator
    radius = (
        z
        * math.sqrt((phat * (1.0 - phat) / n) + (z * z / (4.0 * n * n)))
        / denominator
    )
    return max(0.0, center - radius), min(1.0, center + radius)


def ci_width(ci_low: Optional[float], ci_high: Optional[float]) -> Optional[float]:
    if ci_low is None or ci_high is None:
        return None
    return ci_high - ci_low


def ci_string(ci_low: Optional[float], ci_high: Optional[float], *, pct_mode: bool = False, digits: int = 2) -> str:
    if ci_low is None or ci_high is None:
        return "approx unavailable"
    if pct_mode:
        return f"[{pct(ci_low):.{digits}f}%, {pct(ci_high):.{digits}f}%]"
    return f"[{ci_low:.{digits}f}, {ci_high:.{digits}f}]"


def sample_note(n: int) -> str:
    if n <= 1:
        return "very low sample; вывод предварительный"
    if n <= 2:
        return "low sample; красивый результат может быть шумом"
    if n <= 4:
        return "small but usable closeout history"
    return "enough for provisional city-level profile"


def statistical_reliability(row: Dict) -> Tuple[str, str]:
    n = int(row.get("station_day_n") or 0)
    mae_width = row.get("mae_ci_width")
    hit_width = row.get("hit_rate_ci_width")
    if n < 3:
        return "low", "sample size слишком мал для сильных выводов"
    if mae_width is None or hit_width is None:
        return "low", "uncertainty bounds слишком грубые или недоступны"
    if float(mae_width) <= 0.40 and float(hit_width) <= 0.40 and n >= 5:
        return "high", "выводы по ключевым метрикам уже достаточно устойчивы"
    if float(mae_width) <= 0.80 and float(hit_width) <= 0.65:
        return "medium", "метрики уже полезны, но uncertainty всё ещё заметна"
    return "low", "CI слишком широкие; город нельзя использовать как proof point"


def component_rank(values: Sequence[Tuple[str, float]], reverse: bool = True) -> Dict[str, int]:
    ordered = sorted(values, key=lambda item: item[1], reverse=reverse)
    return {key: idx + 1 for idx, (key, _) in enumerate(ordered)}


def closeout_consistency(daily_rows: Sequence[Dict]) -> Optional[float]:
    ordered = sorted([row for row in daily_rows if row.get("mae") is not None], key=lambda row: row["localdate"])
    if len(ordered) < 2:
        return None
    deltas = [
        abs(float(current["mae"]) - float(previous["mae"]))
        for previous, current in zip(ordered, ordered[1:])
    ]
    return mean(deltas)


def drift_detection(daily_rows: Sequence[Dict], stability_summary: Dict[str, object]) -> str:
    ordered = sorted([row for row in daily_rows if row.get("mae") is not None], key=lambda row: row["localdate"])
    if len(ordered) < 3:
        return "insufficient_data"
    earlier = [float(row["mae"]) for row in ordered[:-1]]
    latest = float(ordered[-1]["mae"])
    earlier_mean = mean(earlier)
    if earlier_mean is None:
        return "insufficient_data"
    rolling_spread = stability_summary.get("rolling_mae_spread")
    if latest >= earlier_mean + 0.40 or (rolling_spread is not None and float(rolling_spread) >= 0.40):
        return "warning"
    if latest >= earlier_mean + 0.20:
        return "watch"
    return "none"


def regime_change_warning(city_row: Dict, stability_summary: Dict[str, object], confidence_row: Dict) -> str:
    if confidence_row.get("all_high_conf_late_day"):
        return "high-confidence only in late-day regime"
    if city_row.get("worst_peak_regime") == "past_peak_or_locked":
        return "late-day / locked regime remains weakest"
    if stability_summary.get("status") == "fragile":
        return "quality drift suggests regime sensitivity"
    return ""


def quality_score(row: Dict) -> float:
    mae = float(row.get("mae") or 2.0)
    bias = abs(float(row.get("bias") or 2.0))
    hit = float(row.get("contract_hit_rate") or 0.0)
    over = float(row.get("overforecast_share") or 0.0)
    under = float(row.get("underforecast_share") or 0.0)
    score = 100.0
    score -= min(mae, 2.0) * 35.0
    score -= min(bias, 1.5) * 20.0
    score += hit * 25.0
    score -= max(over - 0.50, 0.0) * 20.0
    score -= max(under - 0.15, 0.0) * 20.0
    return clamp(score)


def stability_score(city_row: Dict, stability_summary: Dict) -> float:
    status = stability_summary.get("status")
    if status == "stable":
        score = 85.0
    elif status == "mixed":
        score = 65.0
    elif status == "fragile":
        score = 35.0
    else:
        score = 20.0
    for field, weight, cap_value in (
        ("daily_mae_spread", 18.0, 1.5),
        ("rolling_mae_spread", 25.0, 1.0),
    ):
        value = stability_summary.get(field)
        if value is not None:
            score -= min(float(value), cap_value) * weight
    consistency = city_row.get("closeout_consistency")
    if consistency is not None:
        score -= min(float(consistency), 1.0) * 15.0
    if city_row.get("regime_change_warning"):
        score -= 8.0
    return clamp(score)


def confidence_score(confidence_row: Dict) -> float:
    recommendation = confidence_row.get("recommendation")
    base_map = {
        "keep": 80.0,
        "shrink": 45.0,
        "rebucket": 35.0,
        "cap": 25.0,
        "insufficient_data": 35.0,
    }
    score = base_map.get(str(recommendation), 40.0)
    if confidence_row.get("ceiling_effect"):
        score -= 10.0
    if confidence_row.get("confidence_overused_as_selection_signal"):
        score -= 10.0
    if confidence_row.get("monotonicity_status") == "hard_violation":
        score -= 15.0
    elif confidence_row.get("monotonicity_status") == "soft_violation":
        score -= 8.0
    return clamp(score)


def sample_adequacy_score(row: Dict) -> float:
    n = int(row.get("station_day_n") or 0)
    if n >= 5:
        score = 85.0
    elif n >= 3:
        score = 60.0
    elif n == 2:
        score = 35.0
    elif n == 1:
        score = 20.0
    else:
        score = 0.0
    if int(row.get("daily_points") or 0) >= 3:
        score += 10.0
    mae_width = row.get("mae_ci_width")
    hit_width = row.get("hit_rate_ci_width")
    if mae_width is not None and float(mae_width) > 0.60:
        score -= 10.0
    if hit_width is not None and float(hit_width) > 0.50:
        score -= 10.0
    return clamp(score)


def raw_vs_robust_conflict(row: Dict) -> Tuple[bool, str]:
    quality = float(row.get("quality_score") or 0.0)
    stability = float(row.get("stability_score") or 0.0)
    confidence = float(row.get("confidence_score") or 0.0)
    sample = float(row.get("sample_adequacy_score") or 0.0)
    if quality >= 85.0 and min(stability, confidence, sample) <= 45.0:
        return True, "raw quality выглядит сильно лучше, чем устойчивость профиля"
    if row.get("regime_change_warning") and quality >= 75.0 and stability <= 45.0:
        return True, "средняя метрика скрывает regime instability"
    return False, ""


def trust_level(row: Dict) -> str:
    n = int(row.get("station_day_n") or 0)
    sample_score = float(row.get("sample_adequacy_score") or 0.0)
    stability = float(row.get("stability_score") or 0.0)
    mae_width = row.get("mae_ci_width")
    hit_width = row.get("hit_rate_ci_width")
    uncertainty_ok = (
        mae_width is not None
        and hit_width is not None
        and float(mae_width) <= 0.60
        and float(hit_width) <= 0.50
    )
    confidence_score_value = float(row.get("confidence_score") or 0.0)
    conflict, _ = raw_vs_robust_conflict(row)
    statistical_level = row.get("statistical_reliability")
    if (
        n >= MIN_HIGH_TRUST_N
        and sample_score >= 80.0
        and stability >= 55.0
        and confidence_score_value >= 55.0
        and uncertainty_ok
        and statistical_level == "high"
        and not conflict
    ):
        return "high"
    if (
        n >= MIN_MEDIUM_TRUST_N
        and sample_score >= 50.0
        and stability >= 30.0
        and confidence_score_value >= 25.0
        and statistical_level in {"medium", "high"}
    ):
        return "medium"
    return "low"


def promotion_eligibility(row: Dict) -> Tuple[str, str]:
    n = int(row.get("station_day_n") or 0)
    trust = row.get("trust_level")
    contract_hit = row.get("contract_hit_rate")
    mae = row.get("mae")
    bias = row.get("bias")
    over = row.get("overforecast_share")
    confidence_action = row.get("confidence_action")
    daily_stability_status = row.get("daily_stability_status")
    promotability_status = row.get("promotability_status")

    major_gate = (
        promotability_status == "needs_gating"
        or confidence_action in {"cap", "rebucket"}
        or (bias is not None and abs(float(bias)) >= 0.45)
        or (over is not None and float(over) >= 0.70)
        or daily_stability_status == "fragile"
        or (contract_hit is not None and float(contract_hit) < 0.60)
    )
    moderate_gate = (
        confidence_action == "shrink"
        or daily_stability_status == "mixed"
        or row.get("signal_status") == "last_better"
        or bool(row.get("regime_change_warning"))
    )
    ready_now = (
        trust == "high"
        and n >= MIN_HIGH_TRUST_N
        and not major_gate
        and not moderate_gate
        and confidence_action == "keep"
        and contract_hit is not None
        and float(contract_hit) >= 0.70
        and mae is not None
        and float(mae) <= 0.30
        and bias is not None
        and abs(float(bias)) <= 0.25
        and daily_stability_status == "stable"
    )
    if ready_now:
        return "ready now", "метрики сильные, стабильность подтверждена, confidence не выглядит сломанным"
    if n < MIN_MEDIUM_TRUST_N or trust == "low":
        if major_gate and n >= MIN_MEDIUM_TRUST_N:
            return "separate gate required", "уже виден локальный failure pattern, даже при ограниченной истории"
        return "need more history", "validated history пока недостаточно, чтобы использовать город как proof point"
    if major_gate:
        return "separate gate required", "есть явная локальная проблема: bias / confidence / regime instability"
    return "hold", "профиль уже читается, но для промоции ещё не хватает устойчивости или нужен guardrail"


def summarize_city(
    city_row: Dict,
    confidence_row: Dict,
    daily_rows: Sequence[Dict],
    stability_summary: Dict,
    rows_for_city: Sequence[Dict],
) -> Dict:
    errors = forecast_errors(rows_for_city)
    mae_ci_low, mae_ci_high = bootstrap_ci(errors, lambda xs: sum(abs(x) for x in xs) / len(xs))
    bias_ci_low, bias_ci_high = bootstrap_ci(errors, lambda xs: sum(xs) / len(xs))

    hit_rows = [row for row in rows_for_city if row.get("contract_hit") is not None]
    hit_successes = len([row for row in hit_rows if row.get("contract_hit")])
    hit_ci_low, hit_ci_high = wilson_interval(hit_successes, len(hit_rows))

    over_successes = len([row for row in rows_for_city if row.get("forecast_error") is not None and float(row["forecast_error"]) < 0])
    over_ci_low, over_ci_high = wilson_interval(over_successes, len(errors))

    result = {
        **city_row,
        "mae_ci_low": mae_ci_low,
        "mae_ci_high": mae_ci_high,
        "mae_ci": ci_string(mae_ci_low, mae_ci_high),
        "mae_ci_width": ci_width(mae_ci_low, mae_ci_high),
        "bias_ci_low": bias_ci_low,
        "bias_ci_high": bias_ci_high,
        "bias_ci": ci_string(bias_ci_low, bias_ci_high),
        "bias_ci_width": ci_width(bias_ci_low, bias_ci_high),
        "hit_rate_ci_low": hit_ci_low,
        "hit_rate_ci_high": hit_ci_high,
        "hit_rate_ci": ci_string(hit_ci_low, hit_ci_high, pct_mode=True),
        "hit_rate_ci_width": ci_width(hit_ci_low, hit_ci_high),
        "overforecast_ci_low": over_ci_low,
        "overforecast_ci_high": over_ci_high,
        "overforecast_ci": ci_string(over_ci_low, over_ci_high, pct_mode=True),
        "overforecast_ci_width": ci_width(over_ci_low, over_ci_high),
        "sample_note": sample_note(int(city_row.get("station_day_n") or 0)),
        "daily_points": stability_summary.get("daily_points"),
        "rolling_week_stability": stability_summary.get("rolling_mae_spread"),
        "daily_stability_status": stability_summary.get("status"),
        "daily_stability_reason": stability_summary.get("status_reason"),
        "daily_mae_spread": stability_summary.get("daily_mae_spread"),
        "daily_hit_spread": stability_summary.get("daily_hit_spread"),
        "daily_conf_spread": stability_summary.get("daily_conf_spread"),
        "closeout_consistency": closeout_consistency(daily_rows),
        "drift_detection": drift_detection(daily_rows, stability_summary),
        "confidence_action": confidence_row.get("recommendation"),
        "confidence_action_reason": confidence_row.get("recommendation_reason"),
        "confidence_monotonicity": confidence_row.get("monotonicity_status"),
        "confidence_ceiling_effect": confidence_row.get("ceiling_effect"),
    }
    result["regime_change_warning"] = regime_change_warning(city_row, stability_summary, confidence_row)
    result["quality_score"] = quality_score(result)
    result["stability_score"] = stability_score(result, stability_summary)
    result["confidence_score"] = confidence_score(confidence_row)
    result["sample_adequacy_score"] = sample_adequacy_score(result)
    stats_level, stats_reason = statistical_reliability(result)
    result["statistical_reliability"] = stats_level
    result["statistical_reliability_reason"] = stats_reason
    conflict, conflict_reason = raw_vs_robust_conflict(result)
    result["raw_vs_robust_conflict"] = conflict
    result["raw_vs_robust_conflict_reason"] = conflict_reason
    result["trust_level"] = trust_level(result)
    eligibility, reason = promotion_eligibility(result)
    result["promotion_eligibility"] = eligibility
    result["promotion_reason"] = reason
    return result


def attach_ranks(rows: Sequence[Dict]) -> List[Dict]:
    keys = [row["icao"] for row in rows]
    quality_ranks = component_rank([(row["icao"], float(row["quality_score"])) for row in rows], reverse=True)
    stability_ranks = component_rank([(row["icao"], float(row["stability_score"])) for row in rows], reverse=True)
    confidence_ranks = component_rank([(row["icao"], float(row["confidence_score"])) for row in rows], reverse=True)
    sample_ranks = component_rank([(row["icao"], float(row["sample_adequacy_score"])) for row in rows], reverse=True)

    enriched = []
    for row in rows:
        item = dict(row)
        item["quality_rank"] = quality_ranks[item["icao"]]
        item["stability_rank"] = stability_ranks[item["icao"]]
        item["confidence_rank"] = confidence_ranks[item["icao"]]
        item["sample_adequacy_rank"] = sample_ranks[item["icao"]]
        item["overall_robustness_score"] = mean(
            [
                float(item["quality_score"]),
                float(item["stability_score"]),
                float(item["confidence_score"]),
                float(item["sample_adequacy_score"]),
            ]
        ) or 0.0
        enriched.append(item)

    robustness_ranks = component_rank(
        [(row["icao"], float(row["overall_robustness_score"])) for row in enriched],
        reverse=True,
    )
    for row in enriched:
        row["overall_robustness_rank"] = robustness_ranks[row["icao"]]
    return sorted(enriched, key=lambda item: item["overall_robustness_rank"])


def fragile_winners(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        raw_winner = (
            int(row.get("quality_rank") or 99) <= 5
            or (
                row.get("contract_hit_rate") is not None
                and float(row["contract_hit_rate"]) >= 0.80
                and row.get("mae") is not None
                and float(row["mae"]) <= 0.25
            )
        )
        fragile = (
            row.get("trust_level") != "high"
            or row.get("promotion_eligibility") != "ready now"
            or row.get("raw_vs_robust_conflict")
        )
        if raw_winner and fragile:
            result.append(row)
    return result


def readiness_block(rows: Sequence[Dict], status: str) -> List[Dict]:
    return [row for row in rows if row["promotion_eligibility"] == status]


def build_ci_rows(rows: Sequence[Dict]) -> List[Dict]:
    result: List[Dict] = []
    for row in rows:
        for metric, point_key, low_key, high_key, width_key, pct_mode in (
            ("mae", "mae", "mae_ci_low", "mae_ci_high", "mae_ci_width", False),
            ("bias", "bias", "bias_ci_low", "bias_ci_high", "bias_ci_width", False),
            ("contract_hit_rate", "contract_hit_rate", "hit_rate_ci_low", "hit_rate_ci_high", "hit_rate_ci_width", True),
            ("overforecast_share", "overforecast_share", "overforecast_ci_low", "overforecast_ci_high", "overforecast_ci_width", True),
        ):
            point_estimate = row.get(point_key)
            ci_low = row.get(low_key)
            ci_high = row.get(high_key)
            result.append(
                {
                    "city": row["city"],
                    "icao": row["icao"],
                    "metric": metric,
                    "sample_size": row["station_day_n"],
                    "point_estimate": pct(point_estimate) if pct_mode else point_estimate,
                    "ci_low": pct(ci_low) if pct_mode and ci_low is not None else ci_low,
                    "ci_high": pct(ci_high) if pct_mode and ci_high is not None else ci_high,
                    "ci_width": pct(row.get(width_key)) if pct_mode and row.get(width_key) is not None else row.get(width_key),
                    "uncertainty_note": "approximate 95% Wilson bound" if pct_mode else "approximate 95% bootstrap bound",
                    "sample_note": row["sample_note"],
                    "statistical_reliability": row["statistical_reliability"],
                }
            )
    return result


def build_report(rows: Sequence[Dict]) -> str:
    best = rows[:5]
    worst = sorted(rows, key=lambda row: row["overall_robustness_rank"], reverse=True)[:5]
    fragile = fragile_winners(rows)
    ready = readiness_block(rows, "ready now")
    need_history = readiness_block(rows, "need more history")
    hold = readiness_block(rows, "hold")
    gated = readiness_block(rows, "separate gate required")
    low_stats = [row for row in rows if row["statistical_reliability"] == "low"]
    high_stats = [row for row in rows if row["statistical_reliability"] == "high"]
    hidden_instability = [row for row in rows if row["raw_vs_robust_conflict"] or row["regime_change_warning"]]

    executive_lines = [
        f"- Сейчас в decision-grade таблице **{len(rows)}** городов, но только **{len([row for row in rows if row['trust_level'] == 'high'])}** имеют `high trust`.",
        f"- Статистически устойчивых (`high statistical reliability`) городов сейчас: **{', '.join(row['icao'] for row in high_stats) or 'none'}**.",
        f"- Низкая статистическая надёжность у: **{', '.join(row['icao'] for row in low_stats) or 'none'}**.",
        f"- `ready now`: **{', '.join(row['icao'] for row in ready) or 'none'}**.",
        f"- `need more history`: **{', '.join(row['icao'] for row in need_history) or 'none'}**.",
        f"- `hold`: **{', '.join(row['icao'] for row in hold) or 'none'}**.",
        f"- `separate gate required`: **{', '.join(row['icao'] for row in gated) or 'none'}**.",
        f"- Самые надёжные по robustness сейчас: **{', '.join(row['icao'] for row in best)}**.",
        f"- Самые слабые по robustness: **{', '.join(row['icao'] for row in worst)}**.",
        f"- Хрупкие псевдолидеры: **{', '.join(row['icao'] for row in fragile) or 'none'}**.",
        f"- Ни один город не должен использоваться как единственное доказательство улучшения; `ready now` может оставаться пустым.",
        f"- Основной trust-драйвер сейчас — не raw MAE, а сочетание sample size, CI ширины и rolling stability.",
        f"- Late-day / locked regime по-прежнему всплывает как regime-change warning у части проблемных городов.",
        f"- Города с красивыми closeout-цифрами на маленьком sample автоматически не считаются proof points.",
        f"- Confidence-ready слой всё ещё ограничен: даже там, где quality выглядит прилично, monotonicity часто не доказана.",
    ]

    lines = [
        "# Polymeteo City Decision-Grade Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Executive summary",
        "",
        "\n".join(executive_lines),
        "",
        "## City summary table",
        "",
        render_table(
            [
                "City",
                "ICAO",
                "n",
                "MAE",
                "MAE CI",
                "Bias",
                "Bias CI",
                "Hit-rate",
                "Hit-rate CI",
                "Overforecast",
                "Over CI",
                "Stat rel",
                "Trust",
                "Eligibility",
                "Stability score",
                "Robustness rank",
            ],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    metric_or_blank(row["mae"]),
                    row["mae_ci"],
                    metric_or_blank(row["bias"]),
                    row["bias_ci"],
                    pct(row["contract_hit_rate"]),
                    row["hit_rate_ci"],
                    pct(row["overforecast_share"]),
                    row["overforecast_ci"],
                    row["statistical_reliability"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    metric_or_blank(row["stability_score"]),
                    row["overall_robustness_rank"],
                ]
                for row in rows
            ],
        ),
        "",
        "## Best by robustness",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Quality rank", "Stability rank", "Confidence rank", "Sample rank", "Robustness rank"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["quality_rank"],
                    row["stability_rank"],
                    row["confidence_rank"],
                    row["sample_adequacy_rank"],
                    row["overall_robustness_rank"],
                ]
                for row in best
            ],
        ),
        "",
        "## Statistical reliability",
        "",
        render_table(
            ["City", "ICAO", "n", "MAE CI", "Bias CI", "Hit-rate CI", "Overforecast CI", "Statistical reliability", "Sample note"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    row["mae_ci"],
                    row["bias_ci"],
                    row["hit_rate_ci"],
                    row["overforecast_ci"],
                    row["statistical_reliability"],
                    row["sample_note"],
                ]
                for row in rows
            ],
        ),
        "",
        "## Low statistical reliability",
        "",
        render_table(
            ["City", "ICAO", "Why", "Do not conclude"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["statistical_reliability_reason"],
                    "yes",
                ]
                for row in low_stats
            ],
        ),
        "",
        "## Do not make strong conclusions",
        "",
        f"- Пока не делать сильных выводов по: **{', '.join(row['icao'] for row in low_stats) or 'none'}**.",
        "- Маленький sample и широкие CI здесь важнее красивых текущих closeout-метрик.",
        "",
        "## Trust level criteria",
        "",
        "- `high`: sample уже достаточен, CI не слишком широкие, confidence-поведение не выглядит сломанным, нет явного raw-vs-robustness конфликта.",
        "- `medium`: профиль уже полезен для чтения, но устойчивость и доверие ещё не железные.",
        "- `low`: sample маленький, метрики плавают, confidence/regime profile ещё не позволяет делать сильные выводы.",
        "",
        "## Worst by robustness",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["promotion_reason"],
                ]
                for row in worst
            ],
        ),
        "",
        "## Fragile winners",
        "",
        render_table(
            ["City", "ICAO", "Raw quality rank", "Trust", "Eligibility", "Why not a proof point"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["quality_rank"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["sample_note"] if row["promotion_eligibility"] == "need more history" else row["promotion_reason"],
                ]
                for row in fragile
            ],
        ),
        "",
        "## Rolling stability / drift audit",
        "",
        render_table(
            ["City", "ICAO", "Daily stability", "Rolling week spread", "Closeout consistency", "Drift", "Regime warning", "Hidden instability"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["daily_stability_status"],
                    metric_or_blank(row["rolling_week_stability"]),
                    metric_or_blank(row["closeout_consistency"]),
                    row["drift_detection"],
                    row["regime_change_warning"] or "",
                    "yes" if row["raw_vs_robust_conflict"] or row["regime_change_warning"] else "",
                ]
                for row in rows
            ],
        ),
        "",
        "## Average metric hides instability",
        "",
        render_table(
            ["City", "ICAO", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["raw_vs_robust_conflict_reason"] or row["regime_change_warning"],
                ]
                for row in hidden_instability
            ],
        ),
        "",
        "## Promotion blocks",
        "",
        f"- `ready now`: **{', '.join(row['icao'] for row in ready) or 'none'}**",
        f"- `need more history`: **{', '.join(row['icao'] for row in need_history) or 'none'}**",
        f"- `hold`: **{', '.join(row['icao'] for row in hold) or 'none'}**",
        f"- `separate gate required`: **{', '.join(row['icao'] for row in gated) or 'none'}**",
        "",
        "## Method notes",
        "",
        "- MAE и bias intervals даны как bootstrap-based approximate 95% bounds; при маленьком n их нужно читать именно как uncertainty hint, а не как строгий asymptotic CI.",
        "- Contract hit-rate и overforecast share intervals даны через Wilson bounds.",
        "- Rolling stability сейчас считается по closeout dates внутри текущего доступного куска истории; dataset всё ещё покрывает только `2026-04`, так что month-to-month trust честно ограничен.",
        "",
        "## Artifacts",
        "",
        f"- Summary CSV: `{SUMMARY_CSV_PATH}`",
        f"- CI CSV: `{CI_CSV_PATH}`",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    station_day_rows = ensure_runtime_modes(station_day_rows)
    intraday_rows = ensure_runtime_modes(intraday_rows)

    city_rows = build_city_summary_rows(station_day_rows, intraday_rows)
    confidence_rows = build_confidence_summary_rows(city_rows, station_day_rows)

    confidence_lookup = {(row["icao"], row["city"]): row for row in confidence_rows}
    station_by_city: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for row in station_day_rows:
        station_by_city[(str(row["icao"]), str(row["city"]))].append(row)

    summary_rows: List[Dict] = []
    for city_row in city_rows:
        key = (str(city_row["icao"]), str(city_row["city"]))
        rows_for_city = station_by_city[key]
        daily_rows = build_daily_rows(rows_for_city, "city", city_row["city"], city_row["icao"])
        stability_summary = summarize_stability(daily_rows)
        summary_rows.append(
            summarize_city(
                city_row,
                confidence_lookup[key],
                daily_rows,
                stability_summary,
                rows_for_city,
            )
        )

    ranked_rows = attach_ranks(summary_rows)
    write_csv(REPO_ROOT / SUMMARY_CSV_PATH, ranked_rows)
    write_csv(REPO_ROOT / CI_CSV_PATH, build_ci_rows(ranked_rows))
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(ranked_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {SUMMARY_CSV_PATH}")
    print(f"Wrote {CI_CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
