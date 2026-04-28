from __future__ import annotations

import math
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv
from scripts.polymeteo_city_confidence_analysis import build_summary_rows as build_confidence_summary_rows
from scripts.polymeteo_city_error_typology import build_typology_rows
from scripts.polymeteo_city_quality_analysis import (
    build_city_segment_rows,
    build_city_summary_rows,
    ensure_runtime_modes,
)
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows
from scripts.polymeteo_temperature_calibration_backtest import enrich_station_day_rows, load_station_peak_hours


REPORT_PATH = Path("reports/analysis/polymeteo_city_quality_decision_grade.md")
CSV_PATH = Path("reports/analysis/polymeteo_city_quality_decision_grade.csv")

MIN_PROOF_N = 3
HIGH_TRUST_N = 5
BOOTSTRAP_REPS = 2000


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def stddev(values: Sequence[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    avg = sum(values) / len(values)
    return math.sqrt(sum((value - avg) ** 2 for value in values) / (len(values) - 1))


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


def stable_seed(label: str) -> int:
    total = 0
    for idx, char in enumerate(label):
        total += (idx + 1) * ord(char)
    return total % (2**32)


def bootstrap_ci(values: Sequence[float], stat_fn: Callable[[Sequence[float]], float], seed_label: str) -> Tuple[Optional[float], Optional[float]]:
    if not values:
        return None, None
    if len(values) == 1:
        point = stat_fn(values)
        return point, point
    rng = random.Random(stable_seed(seed_label))
    n = len(values)
    stats = []
    for _ in range(BOOTSTRAP_REPS):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        stats.append(stat_fn(sample))
    stats.sort()
    low_idx = int((BOOTSTRAP_REPS - 1) * 0.025)
    high_idx = int((BOOTSTRAP_REPS - 1) * 0.975)
    return stats[low_idx], stats[high_idx]


def wilson_interval(successes: int, n: int, z: float = 1.96) -> Tuple[Optional[float], Optional[float]]:
    if n <= 0:
        return None, None
    p = successes / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2 * n)) / denom
    spread = (z * math.sqrt((p * (1 - p) / n) + (z * z) / (4 * n * n))) / denom
    return max(0.0, center - spread), min(1.0, center + spread)


def uncertainty_bounds(rows: Sequence[Dict], label: str) -> Dict[str, Optional[float]]:
    errors = [float(row["forecast_error"]) for row in rows if row.get("forecast_error") is not None]
    abs_errors = [abs(item) for item in errors]
    hit_rows = [row for row in rows if row.get("contract_hit") is not None]
    over_count = len([item for item in errors if item < 0])
    mae_ci = bootstrap_ci(abs_errors, lambda values: sum(values) / len(values), f"{label}:mae")
    bias_ci = bootstrap_ci(errors, lambda values: sum(values) / len(values), f"{label}:bias")
    hit_ci = wilson_interval(len([row for row in hit_rows if row.get("contract_hit")]), len(hit_rows))
    over_ci = wilson_interval(over_count, len(errors))
    return {
        "mae_ci_low": mae_ci[0],
        "mae_ci_high": mae_ci[1],
        "bias_ci_low": bias_ci[0],
        "bias_ci_high": bias_ci[1],
        "hit_rate_ci_low": hit_ci[0],
        "hit_rate_ci_high": hit_ci[1],
        "overforecast_ci_low": over_ci[0],
        "overforecast_ci_high": over_ci[1],
        "mae_ci_width": (mae_ci[1] - mae_ci[0]) if None not in mae_ci else None,
        "bias_ci_width": (bias_ci[1] - bias_ci[0]) if None not in bias_ci else None,
        "hit_rate_ci_width": (hit_ci[1] - hit_ci[0]) if None not in hit_ci else None,
        "overforecast_ci_width": (over_ci[1] - over_ci[0]) if None not in over_ci else None,
    }


def sample_note(n: int, intraday_n: int, daily_points: int) -> str:
    if n <= 1:
        return "single closeout only"
    if n == 2:
        return "very thin closeout sample"
    if n < 5:
        return "limited closeout sample"
    if intraday_n < 150 or daily_points < 5:
        return "usable but still narrow history"
    return "usable validated sample"


def build_daily_city_rows(station_day_rows: Sequence[Dict]) -> Dict[str, List[Dict]]:
    by_city_date: Dict[str, Dict[str, List[Dict]]] = defaultdict(lambda: defaultdict(list))
    for row in station_day_rows:
        by_city_date[str(row["icao"])][str(row["localdate"])].append(row)
    result: Dict[str, List[Dict]] = {}
    for icao, by_date in by_city_date.items():
        daily_rows = []
        for localdate, rows in sorted(by_date.items()):
            errors = [float(row["forecast_error"]) for row in rows if row.get("forecast_error") is not None]
            hits = [1.0 if row.get("contract_hit") else 0.0 for row in rows if row.get("contract_hit") is not None]
            confidences = [float(row["confidence"]) for row in rows if row.get("confidence") is not None]
            daily_rows.append(
                {
                    "localdate": localdate,
                    "n": len(errors),
                    "mae": mean([abs(item) for item in errors]),
                    "bias": mean(errors),
                    "hit_rate": mean(hits),
                    "avg_confidence": mean(confidences),
                    "high_conf_share": (len([row for row in rows if row.get("confidence_bucket") == "75+"]) / len(rows)) if rows else None,
                }
            )
        result[icao] = daily_rows
    return result


def rolling_mean(values: Sequence[float], window: int) -> List[float]:
    if len(values) < window:
        return []
    return [sum(values[idx : idx + window]) / window for idx in range(len(values) - window + 1)]


def stability_metrics(daily_rows: Sequence[Dict]) -> Dict[str, Optional[float] | str | int]:
    if len(daily_rows) < 3:
        return {
            "daily_points": len(daily_rows),
            "daily_mae_spread": None,
            "daily_hit_spread": None,
            "daily_confidence_spread": None,
            "rolling_mae_spread": None,
            "stability_score": 15.0,
            "stability_status": "insufficient_data",
            "stability_reason": "меньше 3 closeout dates",
            "drift_warning": "insufficient_data",
        }
    maes = [float(row["mae"]) for row in daily_rows if row.get("mae") is not None]
    hits = [float(row["hit_rate"]) for row in daily_rows if row.get("hit_rate") is not None]
    confs = [float(row["avg_confidence"]) for row in daily_rows if row.get("avg_confidence") is not None]
    daily_mae_spread = max(maes) - min(maes) if maes else None
    daily_hit_spread = max(hits) - min(hits) if hits else None
    daily_conf_spread = max(confs) - min(confs) if confs else None
    rolling_maes = rolling_mean(maes, 3)
    rolling_mae_spread = (max(rolling_maes) - min(rolling_maes)) if len(rolling_maes) >= 2 else None

    score = 100.0
    if daily_mae_spread is not None:
        score -= min(45.0, daily_mae_spread * 30.0)
    if daily_hit_spread is not None:
        score -= min(25.0, daily_hit_spread * 25.0)
    if daily_conf_spread is not None:
        score -= min(15.0, daily_conf_spread * 0.8)
    if rolling_mae_spread is not None:
        score -= min(15.0, rolling_mae_spread * 25.0)
    score = max(0.0, round(score, 1))

    if score >= 70:
        status = "stable"
        reason = "closeout metrics stay reasonably consistent across dates"
    elif score >= 45:
        status = "mixed"
        reason = "city has visible drift but still shows a readable profile"
    else:
        status = "fragile"
        reason = "city-level quality changes too much date-to-date"

    if daily_mae_spread is not None and daily_mae_spread >= 0.8:
        drift_warning = "mae_drift"
    elif daily_hit_spread is not None and daily_hit_spread >= 0.40:
        drift_warning = "hit_rate_drift"
    elif daily_conf_spread is not None and daily_conf_spread >= 12.0:
        drift_warning = "confidence_drift"
    else:
        drift_warning = "none"

    return {
        "daily_points": len(daily_rows),
        "daily_mae_spread": daily_mae_spread,
        "daily_hit_spread": daily_hit_spread,
        "daily_confidence_spread": daily_conf_spread,
        "rolling_mae_spread": rolling_mae_spread,
        "stability_score": score,
        "stability_status": status,
        "stability_reason": reason,
        "drift_warning": drift_warning,
    }


def trust_level(row: Dict[str, object]) -> Tuple[str, str]:
    n = int(row["station_day_n"])
    daily_points = int(row["daily_points"])
    mae_ci_width = row.get("mae_ci_width")
    hit_ci_width = row.get("hit_rate_ci_width")
    confidence_recommendation = row.get("confidence_recommendation")
    stability_status = row.get("rolling_stability_status")

    if n < 3 or daily_points < 3:
        return "low", "too little validated history"
    if (
        stability_status == "fragile"
        and ((mae_ci_width is not None and float(mae_ci_width) > 0.80) or (hit_ci_width is not None and float(hit_ci_width) > 0.60))
    ):
        return "low", "metrics are still too wide and unstable"
    if (
        n >= HIGH_TRUST_N
        and daily_points >= HIGH_TRUST_N
        and stability_status == "stable"
        and confidence_recommendation == "keep"
        and (mae_ci_width is None or float(mae_ci_width) <= 0.45)
        and (hit_ci_width is None or float(hit_ci_width) <= 0.45)
    ):
        return "high", "sample is decent and city-level profile is stable"
    return "medium", "profile is readable but still not fully locked down"


def promotion_eligibility(row: Dict[str, object]) -> Tuple[str, str]:
    n = int(row["station_day_n"])
    trust = row["trust_level"]
    confidence_recommendation = row["confidence_recommendation"]
    promotability_status = row["promotability_status"]
    dominant_error_type = row["dominant_error_type"]

    if n < 3:
        return "need more history", "sample is still too small for rollout use"
    if confidence_recommendation in {"cap", "rebucket", "shrink"}:
        return "separate gate required", "confidence layer still needs a city-specific control"
    if promotability_status in {"needs_gating", "promote_with_guardrails"}:
        return "separate gate required", "city already shows a local operational risk"
    if dominant_error_type in {"late_day_deterioration", "regime_sensitive_city", "high_confidence_overclaim"}:
        return "separate gate required", "error type points to local policy logic, not just raw quality"
    if trust == "high" and promotability_status == "promotable":
        return "ready now", "quality is both good enough and trustworthy enough"
    return "hold", "profile is promising but not trustworthy enough for promotion"


def component_ranks(rows: List[Dict[str, object]]) -> None:
    def assign_rank(sorted_rows: List[Dict[str, object]], field: str) -> None:
        for idx, row in enumerate(sorted_rows, start=1):
            row[field] = idx

    quality_sorted = sorted(
        rows,
        key=lambda row: (
            -(float(row["contract_hit_rate"]) if row.get("contract_hit_rate") is not None else -1.0),
            float(row["mae"]) if row.get("mae") is not None else 99.0,
            abs(float(row["bias"]) if row.get("bias") is not None else 99.0),
            float(row["overforecast_share"]) if row.get("overforecast_share") is not None else 1.0,
            -int(row["station_day_n"]),
        ),
    )
    assign_rank(quality_sorted, "quality_rank")

    confidence_score_map = {"keep": 4.0, "shrink": 2.5, "rebucket": 1.5, "cap": 1.0, "insufficient_data": 0.5}
    confidence_sorted = sorted(
        rows,
        key=lambda row: (
            -confidence_score_map.get(str(row.get("confidence_recommendation")), 0.0),
            -(1 if row.get("confidence_status") == "adequate" else 0),
            -(1 if row.get("confidence_status") == "usable_mid_only" else 0),
            float(row["mae"]) if row.get("mae") is not None else 99.0,
        ),
    )
    assign_rank(confidence_sorted, "confidence_rank")

    stability_sorted = sorted(
        rows,
        key=lambda row: (
            -(float(row["stability_score"]) if row.get("stability_score") is not None else -1.0),
            float(row["daily_mae_spread"]) if row.get("daily_mae_spread") is not None else 99.0,
            float(row["rolling_mae_spread"]) if row.get("rolling_mae_spread") is not None else 99.0,
            -int(row["daily_points"]),
        ),
    )
    assign_rank(stability_sorted, "stability_rank")

    sample_sorted = sorted(
        rows,
        key=lambda row: (
            -int(row["station_day_n"]),
            -int(row["daily_points"]),
            -int(row["intraday_n"]),
        ),
    )
    assign_rank(sample_sorted, "sample_adequacy_rank")

    for row in rows:
        row["overall_robustness_score"] = round(
            (
                (len(rows) - row["quality_rank"] + 1)
                + (len(rows) - row["stability_rank"] + 1)
                + (len(rows) - row["confidence_rank"] + 1)
                + (len(rows) - row["sample_adequacy_rank"] + 1)
            )
            / 4.0,
            2,
        )

    robustness_sorted = sorted(rows, key=lambda row: (-float(row["overall_robustness_score"]), row["quality_rank"]))
    assign_rank(robustness_sorted, "overall_robustness_rank")


def fragile_winner(row: Dict[str, object]) -> bool:
    looks_good = (
        (row.get("contract_hit_rate") is not None and float(row["contract_hit_rate"]) >= 0.80)
        or (row.get("mae") is not None and float(row["mae"]) <= 0.25)
        or int(row["quality_rank"]) <= 5
    )
    return bool(looks_good and (row["trust_level"] != "high" or row["promotion_eligibility"] != "ready now"))


def extended_city_rows(station_day_rows: Sequence[Dict], intraday_rows: Sequence[Dict]) -> List[Dict[str, object]]:
    city_rows = build_city_summary_rows(station_day_rows, intraday_rows)
    segment_rows = build_city_segment_rows(city_rows, station_day_rows, intraday_rows)
    confidence_rows = build_confidence_summary_rows(city_rows, station_day_rows)
    confidence_by_icao = {row["icao"]: row for row in confidence_rows}
    typology_rows = build_typology_rows(city_rows, segment_rows)
    typology_by_icao = {row["icao"]: row for row in typology_rows}
    daily_by_icao = build_daily_city_rows(station_day_rows)

    result: List[Dict[str, object]] = []
    by_icao_rows: Dict[str, List[Dict]] = defaultdict(list)
    for row in station_day_rows:
        by_icao_rows[str(row["icao"])].append(row)

    for base in city_rows:
        icao = str(base["icao"])
        rows = by_icao_rows[icao]
        uncertainty = uncertainty_bounds(rows, icao)
        stability = stability_metrics(daily_by_icao.get(icao, []))
        confidence = confidence_by_icao.get(icao, {})
        typology = typology_by_icao.get(icao, {})
        sample_note_value = sample_note(int(base["station_day_n"]), int(base["intraday_n"]), int(stability["daily_points"]))

        row: Dict[str, object] = {
            **base,
            **uncertainty,
            **stability,
            "sample_note": sample_note_value,
            "confidence_recommendation": confidence.get("recommendation", "insufficient_data"),
            "confidence_recommendation_reason": confidence.get("recommendation_reason", ""),
            "monotonicity_status": confidence.get("monotonicity_status", "insufficient_data"),
            "ceiling_effect": confidence.get("ceiling_effect", False),
            "dominant_error_type": typology.get("dominant_error_type", ""),
            "dominant_error_type_label": typology.get("dominant_error_type_label", ""),
        }
        trust, trust_reason = trust_level(row)
        row["trust_level"] = trust
        row["trust_reason"] = trust_reason
        eligibility, eligibility_reason = promotion_eligibility(row)
        row["promotion_eligibility"] = eligibility
        row["promotion_eligibility_reason"] = eligibility_reason
        result.append(row)

    component_ranks(result)
    for row in result:
        row["fragile_winner"] = fragile_winner(row)
    return sorted(result, key=lambda row: int(row["overall_robustness_rank"]))


def build_report(rows: Sequence[Dict[str, object]]) -> str:
    ready = [row for row in rows if row["promotion_eligibility"] == "ready now"]
    need_more_history = [row for row in rows if row["promotion_eligibility"] == "need more history"]
    hold = [row for row in rows if row["promotion_eligibility"] == "hold"]
    gate = [row for row in rows if row["promotion_eligibility"] == "separate gate required"]
    fragile = [row for row in rows if row["fragile_winner"]]
    best_robust = rows[:10]
    worst_robust = sorted(rows, key=lambda row: int(row["overall_robustness_rank"]), reverse=True)[:10]

    lines = [
        "# Polymeteo City-Level Decision-Grade Analysis",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Dataset and uncertainty notes",
        "",
        f"- Cities covered: **{len(rows)}**",
        f"- Cities with at least {MIN_PROOF_N} validated closeout days: **{sum(1 for row in rows if int(row['station_day_n']) >= MIN_PROOF_N)}**",
        "- MAE and bias intervals are bootstrap-based approximate uncertainty bounds.",
        "- Contract hit-rate and overforecast share intervals use Wilson-style approximate bounds.",
        "- Month-to-month stability still cannot be estimated honestly: current validated history is concentrated in one calendar month.",
        "",
        "## Executive summary",
        "",
        f"- `ready now`: **{', '.join(row['icao'] for row in ready) or 'none'}**.",
        f"- `need more history`: **{', '.join(row['icao'] for row in need_more_history) or 'none'}**.",
        f"- `hold`: **{', '.join(row['icao'] for row in hold) or 'none'}**.",
        f"- `separate gate required`: **{', '.join(row['icao'] for row in gate) or 'none'}**.",
        f"- Highest current trust: **{', '.join(row['icao'] for row in rows if row['trust_level']=='high') or 'none'}**.",
        f"- Medium trust but readable profiles: **{', '.join(row['icao'] for row in rows if row['trust_level']=='medium') or 'none'}**.",
        f"- Low trust / noisy conclusions: **{', '.join(row['icao'] for row in rows if row['trust_level']=='low') or 'none'}**.",
        f"- Best by robustness right now: **{', '.join(row['icao'] for row in best_robust[:5]) or 'none'}**.",
        f"- Weakest by robustness right now: **{', '.join(row['icao'] for row in worst_robust[:5]) or 'none'}**.",
        f"- Fragile winners: **{', '.join(row['icao'] for row in fragile) or 'none'}**.",
        "- High-confidence-ready list is still effectively empty at city level: no city combines enough sample, stable behavior and clean confidence monotonicity.",
        "- Current recommendation remains conservative: cities may look good on raw closeout metrics, but that is not enough without trust and stability.",
        "",
        "## City summary table",
        "",
        render_table(
            [
                "City",
                "ICAO",
                "n",
                "MAE",
                "Bias",
                "RMSE",
                "Median AE",
                "Over",
                "Under",
                "Hit-rate",
                "MAE CI",
                "Bias CI",
                "Hit CI",
                "Trust",
                "Promotion",
                "Stability score",
                "Robustness rank",
            ],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    metric_or_blank(row["mae"]),
                    metric_or_blank(row["bias"]),
                    metric_or_blank(row["rmse"]),
                    metric_or_blank(row["median_absolute_error"]),
                    pct(row["overforecast_share"]),
                    pct(row["underforecast_share"]),
                    pct(row["contract_hit_rate"]),
                    f"{metric_or_blank(row['mae_ci_low'])}..{metric_or_blank(row['mae_ci_high'])}",
                    f"{metric_or_blank(row['bias_ci_low'])}..{metric_or_blank(row['bias_ci_high'])}",
                    f"{pct(row['hit_rate_ci_low'])}..{pct(row['hit_rate_ci_high'])}",
                    row["trust_level"],
                    row["promotion_eligibility"],
                    metric_or_blank(row["stability_score"]),
                    row["overall_robustness_rank"],
                ]
                for row in rows
            ],
        ),
        "",
        "## Promotion buckets",
        "",
        render_table(
            ["Bucket", "Cities", "Meaning"],
            [
                ["ready now", ", ".join(row["icao"] for row in ready) or "none", "enough trust + enough stability + no extra gate needed"],
                ["need more history", ", ".join(row["icao"] for row in need_more_history) or "none", "sample still too small to use as rollout proof"],
                ["hold", ", ".join(row["icao"] for row in hold) or "none", "interesting but not trustworthy enough for promotion"],
                ["separate gate required", ", ".join(row["icao"] for row in gate) or "none", "local policy/bias/confidence issue still needs explicit guard"],
            ],
        ),
        "",
        "## Best / worst by robustness",
        "",
        render_table(
            ["Type", "City", "ICAO", "Quality rank", "Stability rank", "Confidence rank", "Sample rank", "Overall robustness rank", "Trust"],
            [
                ["best", row["city"], row["icao"], row["quality_rank"], row["stability_rank"], row["confidence_rank"], row["sample_adequacy_rank"], row["overall_robustness_rank"], row["trust_level"]]
                for row in best_robust
            ]
            + [
                ["worst", row["city"], row["icao"], row["quality_rank"], row["stability_rank"], row["confidence_rank"], row["sample_adequacy_rank"], row["overall_robustness_rank"], row["trust_level"]]
                for row in worst_robust
            ],
        ),
        "",
        "## Fragile winners",
        "",
        render_table(
            ["City", "ICAO", "Why it still is not a proof point"],
            [[row["city"], row["icao"], f"{row['sample_note']}; trust={row['trust_level']}; promotion={row['promotion_eligibility']}"] for row in fragile],
        ),
        "",
        "## Formal city decisions",
        "",
        render_table(
            ["City", "ICAO", "Decision", "Why"],
            [[row["city"], row["icao"], row["promotion_eligibility"], row["promotion_eligibility_reason"]] for row in rows],
        ),
        "",
        "## Decision criteria used",
        "",
        "- `trust_level=high`: enough closeout days, stable city profile, keep-level confidence behavior and reasonably tight uncertainty bounds.",
        "- `trust_level=medium`: city profile is already readable, but stability or uncertainty is still not fully locked down.",
        "- `trust_level=low`: sample or uncertainty is too weak to use the city as a serious proof point.",
        "- `ready now`: requires both trustworthy data and no obvious city-specific confidence/policy issue.",
        "- `separate gate required`: used when the city shows local confidence, late-day, regime or bias problems that need explicit guardrails.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    intraday_rows = ensure_runtime_modes(intraday_rows)
    station_day_rows = ensure_runtime_modes(station_day_rows)

    rows = extended_city_rows(station_day_rows, intraday_rows)
    write_csv(REPO_ROOT / CSV_PATH, rows)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
