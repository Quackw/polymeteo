from __future__ import annotations

import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_city_quality_analysis import (
    build_city_segment_rows,
    build_city_summary_rows,
    ensure_runtime_modes,
    load_station_peak_hours,
)
from scripts.polymeteo_temperature_calibration_analysis import build_intraday_temperature_rows
from scripts.polymeteo_temperature_calibration_backtest import enrich_station_day_rows
from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv


REPORT_PATH = Path("reports/analysis/polymeteo_city_error_typology.md")
CSV_PATH = Path("reports/analysis/polymeteo_city_error_typology.csv")

MIN_STABLE_CLOSEOUT_N = 3
POST_PEAK_BUCKETS = {"1-3h_after_peak", ">3h_after_peak"}

TYPE_LABELS = {
    "systematic_overforecast": "systematic overforecast",
    "systematic_underforecast": "systematic underforecast",
    "noisy_but_unbiased": "noisy but unbiased",
    "high_confidence_overclaim": "high-confidence overclaim",
    "regime_sensitive_city": "regime-sensitive city",
    "late_day_deterioration": "late-day deterioration",
    "unstable_low_sample_city": "unstable / low-sample city",
}

CAUSE_LABELS = {
    "low_validated_sample": "слишком мало validated closeout history",
    "closeout_overforecast_bias": "финальный closeout стабильно уходит в overforecast",
    "closeout_underforecast_bias": "финальный closeout стабильно уходит в underforecast",
    "high_confidence_overclaim": "high-confidence bucket обещает больше качества, чем реально даёт",
    "time_of_day_instability": "ошибка сильно зависит от часа суток",
    "late_day_peak_locked_drop": "после пика / в peak-locked режиме качество заметно падает",
    "best_signal_weaker_than_last": "best_signal хуже last_signal на closeout rows",
    "runtime_quality_sensitivity": "stale/degraded режимы заметно ухудшают качество",
    "low_contract_hit_rate": "contract hit-rate уже слишком низкий",
    "regime_sign_flip": "знак ошибки меняется между режимами, значит город чувствителен к контексту",
}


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


def numeric(value: Optional[object]) -> Optional[float]:
    if value in (None, ""):
        return None
    return float(value)


def segment_lookup(segment_rows: Sequence[Dict], icao: str, scope: str, segment: str, segment_value: str) -> Optional[Dict]:
    for row in segment_rows:
        if (
            row.get("icao") == icao
            and row.get("scope") == scope
            and row.get("segment") == segment
            and row.get("segment_value") == segment_value
        ):
            return row
    return None


def segment_bias_values(segment_rows: Sequence[Dict], icao: str, scope: str, segment: str, min_n: int = 8) -> List[float]:
    values = []
    for row in segment_rows:
        if row.get("icao") != icao or row.get("scope") != scope or row.get("segment") != segment:
            continue
        n = int(float(row.get("n") or 0))
        bias = numeric(row.get("bias"))
        if n >= min_n and bias is not None:
            values.append(bias)
    return values


def late_day_flag(city_row: Dict, segment_rows: Sequence[Dict]) -> bool:
    icao = city_row["icao"]
    pre_peak = segment_lookup(segment_rows, icao, "intraday", "peak_regime", "pre_peak")
    post_peak = segment_lookup(segment_rows, icao, "intraday", "peak_regime", "past_peak_or_locked")
    pre_peak_mae = numeric(pre_peak.get("mae")) if pre_peak else None
    post_peak_mae = numeric(post_peak.get("mae")) if post_peak else None
    worst_peak = city_row.get("worst_peak_regime")
    worst_hour = city_row.get("worst_hour")
    hour_int = int(str(worst_hour).split(":")[0]) if worst_hour else None
    worst_peak_bucket = city_row.get("worst_hours_to_peak_bucket")
    if (
        pre_peak_mae is not None
        and post_peak_mae is not None
        and post_peak_mae >= pre_peak_mae + 0.35
        and hour_int is not None
        and hour_int >= 16
    ):
        return True
    if (
        worst_peak == "past_peak_or_locked"
        and worst_peak_bucket in POST_PEAK_BUCKETS
        and hour_int is not None
        and hour_int >= 16
    ):
        return True
    return False


def regime_sign_flip_flag(icao: str, segment_rows: Sequence[Dict]) -> bool:
    values = []
    for segment in ("hours_to_peak_bucket", "nowcast_status", "boundary_risk_status", "peak_regime"):
        values.extend(segment_bias_values(segment_rows, icao, "intraday", segment))
    if not values:
        return False
    return min(values) <= -0.5 and max(values) >= 0.5


def runtime_sensitivity_flag(city_row: Dict) -> bool:
    normal_n = int(city_row.get("runtime_normal_n") or 0)
    degraded_n = int(city_row.get("runtime_degraded_n") or 0)
    normal_mae = numeric(city_row.get("runtime_normal_mae"))
    degraded_mae = numeric(city_row.get("runtime_degraded_mae"))
    if normal_n <= 0 or degraded_n <= 0 or normal_mae is None or degraded_mae is None:
        return False
    return degraded_mae >= normal_mae + 0.35


def city_causes(city_row: Dict, segment_rows: Sequence[Dict]) -> List[str]:
    causes: List[str] = []
    n = int(city_row["station_day_n"])
    bias = numeric(city_row.get("bias"))
    over = numeric(city_row.get("overforecast_share"))
    under = numeric(city_row.get("underforecast_share"))
    hit = numeric(city_row.get("contract_hit_rate"))
    confidence_status = city_row.get("confidence_status")
    signal_status = city_row.get("signal_status")
    stability_status = city_row.get("stability_status")
    icao = city_row["icao"]

    if n < MIN_STABLE_CLOSEOUT_N:
        causes.append("low_validated_sample")
    if bias is not None and over is not None and bias <= -0.35 and over >= 0.60:
        causes.append("closeout_overforecast_bias")
    if bias is not None and under is not None and bias >= 0.35 and under >= 0.60:
        causes.append("closeout_underforecast_bias")
    if confidence_status == "miscalibrated":
        causes.append("high_confidence_overclaim")
    if signal_status == "last_better":
        causes.append("best_signal_weaker_than_last")
    if stability_status == "unstable":
        causes.append("time_of_day_instability")
    if late_day_flag(city_row, segment_rows):
        causes.append("late_day_peak_locked_drop")
    if regime_sign_flip_flag(icao, segment_rows):
        causes.append("regime_sign_flip")
    if runtime_sensitivity_flag(city_row):
        causes.append("runtime_quality_sensitivity")
    if hit is not None and hit < 0.60:
        causes.append("low_contract_hit_rate")
    deduped = []
    seen = set()
    for cause in causes:
        if cause not in seen:
            seen.add(cause)
            deduped.append(cause)
    return deduped


def dominant_error_type(city_row: Dict, causes: Sequence[str], segment_rows: Sequence[Dict]) -> str:
    n = int(city_row["station_day_n"])
    bias = numeric(city_row.get("bias")) or 0.0
    over = numeric(city_row.get("overforecast_share")) or 0.0
    under = numeric(city_row.get("underforecast_share")) or 0.0
    confidence_status = city_row.get("confidence_status")
    stability_status = city_row.get("stability_status")

    if n < MIN_STABLE_CLOSEOUT_N:
        return "unstable_low_sample_city"
    if confidence_status == "miscalibrated":
        return "high_confidence_overclaim"
    if late_day_flag(city_row, segment_rows):
        return "late_day_deterioration"
    if abs(bias) <= 0.20 and stability_status in {"mixed", "unstable"}:
        return "noisy_but_unbiased"
    if regime_sign_flip_flag(city_row["icao"], segment_rows) or stability_status == "unstable":
        return "regime_sensitive_city"
    if bias <= -0.35 and over >= 0.60:
        return "systematic_overforecast"
    if bias >= 0.35 and under >= 0.60:
        return "systematic_underforecast"
    if abs(bias) <= 0.20:
        return "noisy_but_unbiased"
    if bias < 0:
        return "systematic_overforecast"
    return "systematic_underforecast"


def bias_correction_candidate(city_row: Dict, error_type: str) -> bool:
    n = int(city_row["station_day_n"])
    bias = numeric(city_row.get("bias"))
    hit = numeric(city_row.get("contract_hit_rate"))
    stability_status = city_row.get("stability_status")
    confidence_status = city_row.get("confidence_status")
    if n < MIN_STABLE_CLOSEOUT_N or bias is None:
        return False
    if error_type not in {"systematic_overforecast", "systematic_underforecast"}:
        return False
    if abs(bias) < 0.35:
        return False
    if stability_status == "unstable":
        return False
    if confidence_status == "miscalibrated":
        return False
    if hit is not None and hit < 0.60:
        return False
    return True


def needs_policy_gating(city_row: Dict, error_type: str, causes: Sequence[str]) -> bool:
    if int(city_row["station_day_n"]) < MIN_STABLE_CLOSEOUT_N:
        return False
    if error_type in {"high_confidence_overclaim", "regime_sensitive_city", "late_day_deterioration"}:
        return True
    if "low_contract_hit_rate" in causes:
        return True
    if city_row.get("confidence_status") == "miscalibrated":
        return True
    return False


def build_typology_rows(city_rows: Sequence[Dict], segment_rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for city_row in city_rows:
        causes = city_causes(city_row, segment_rows)
        error_type = dominant_error_type(city_row, causes, segment_rows)
        result.append(
            {
                **city_row,
                "dominant_error_type": error_type,
                "dominant_error_type_label": TYPE_LABELS[error_type],
                "causes": ", ".join(causes),
                "cause_1": CAUSE_LABELS[causes[0]] if len(causes) > 0 else "",
                "cause_2": CAUSE_LABELS[causes[1]] if len(causes) > 1 else "",
                "cause_3": CAUSE_LABELS[causes[2]] if len(causes) > 2 else "",
                "late_day_flag": late_day_flag(city_row, segment_rows),
                "regime_sign_flip": regime_sign_flip_flag(city_row["icao"], segment_rows),
                "runtime_sensitive": runtime_sensitivity_flag(city_row),
                "simple_bias_correction_candidate": bias_correction_candidate(city_row, error_type),
                "policy_gating_candidate": needs_policy_gating(city_row, error_type, causes),
            }
        )
    result.sort(key=lambda row: (row["dominant_error_type"], row["city"]))
    return result


def top_reasons_by_type(typology_rows: Sequence[Dict]) -> Dict[str, List[Tuple[str, int]]]:
    counters: Dict[str, Counter] = defaultdict(Counter)
    for row in typology_rows:
        error_type = row["dominant_error_type"]
        for cause_key in [item.strip() for item in str(row.get("causes") or "").split(",") if item.strip()]:
            counters[error_type][cause_key] += 1
    result = {}
    for error_type, counter in counters.items():
        result[error_type] = counter.most_common(3)
    return result


def build_report(typology_rows: Sequence[Dict]) -> str:
    type_reason_map = top_reasons_by_type(typology_rows)
    bias_correction_rows = [row for row in typology_rows if row["simple_bias_correction_candidate"]]
    policy_gating_rows = [row for row in typology_rows if row["policy_gating_candidate"]]

    city_map_rows = []
    for row in typology_rows:
        city_map_rows.append(
            [
                row["city"],
                row["icao"],
                row["dominant_error_type_label"],
                row["station_day_n"],
                metric_or_blank(row["mae"]),
                metric_or_blank(row["bias"]),
                pct(row["contract_hit_rate"]),
                pct(row["overforecast_share"]),
                row["confidence_status"],
                row["signal_status"],
                row["worst_hour"] or "n/a",
            ]
        )

    reason_rows = []
    for error_type, reasons in sorted(type_reason_map.items()):
        human_type = TYPE_LABELS[error_type]
        labels = [f"{CAUSE_LABELS[cause]} ({count})" for cause, count in reasons]
        while len(labels) < 3:
            labels.append("—")
        reason_rows.append([human_type, labels[0], labels[1], labels[2]])

    lines = [
        "# Polymeteo City Error Typology",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## City → dominant error type",
        "",
        render_table(
            ["City", "ICAO", "Dominant type", "n", "MAE", "Bias", "Hit-rate", "Overforecast", "Confidence", "Signal", "Worst hour"],
            city_map_rows,
        ),
        "",
        "## Top 3 causes per error type",
        "",
        render_table(["Error type", "Reason 1", "Reason 2", "Reason 3"], reason_rows),
        "",
        "## Cities where simple bias correction looks enough",
        "",
        render_table(
            ["City", "ICAO", "Type", "n", "Bias", "Hit-rate", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["dominant_error_type_label"],
                    row["station_day_n"],
                    metric_or_blank(row["bias"]),
                    pct(row["contract_hit_rate"]),
                    row["promotability_reason"],
                ]
                for row in bias_correction_rows
            ],
        ),
        "",
        "## Cities where stricter policy-gating is justified",
        "",
        render_table(
            ["City", "ICAO", "Type", "n", "Confidence", "Signal", "Why"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["dominant_error_type_label"],
                    row["station_day_n"],
                    row["confidence_status"],
                    row["signal_status"],
                    row["cause_1"] or row["promotability_reason"],
                ]
                for row in policy_gating_rows
            ],
        ),
        "",
        "## Notes",
        "",
        "- `unstable / low-sample city` means we still do not have enough validated closeout days to promote or classify aggressively.",
        "- `late-day deterioration` is used only when post-peak / locked quality is materially worse than pre-peak or when the worst hour is clearly late-day and tied to late regimes.",
        "- `simple bias correction` is deliberately conservative: the city must have enough closeout history, visible bias, and not be obviously unstable or confidence-broken.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    intraday_rows, station_day_rows, _ = build_intraday_temperature_rows(REPO_ROOT)
    station_day_rows = enrich_station_day_rows(station_day_rows, load_station_peak_hours(REPO_ROOT))
    intraday_rows = ensure_runtime_modes(intraday_rows)
    station_day_rows = ensure_runtime_modes(station_day_rows)

    city_rows = build_city_summary_rows(station_day_rows, intraday_rows)
    segment_rows = build_city_segment_rows(city_rows, station_day_rows, intraday_rows)
    typology_rows = build_typology_rows(city_rows, segment_rows)

    write_csv(CSV_PATH, typology_rows)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(build_report(typology_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
