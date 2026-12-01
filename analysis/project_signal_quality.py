from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly signal-quality audit builder fed by repricing and verification data.

import csv
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from analysis.project_market_repricing import analyze_local_day, load_backtest_rows


SIGNAL_FAMILIES = ("model_delta", "obs_delta", "peak_timing_delta", "local_bias")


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


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def parse_hhmm_to_minutes(value: Optional[str]) -> Optional[int]:
    if not value or ":" not in str(value):
        return None
    raw = str(value).strip()
    try:
        hour, minute = raw.split(":", 1)
        return int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return None


def extract_station_peak_baselines(stations_source: str) -> Dict[str, int]:
    result: Dict[str, int] = {}
    for icao, hour in re.findall(r'"([A-Z]{4})": \{.*?"peak_local":\s*([0-9]+)', stations_source, re.S):
        result[icao] = int(hour)
    return result


def load_primary_verification_rows(path: Path) -> Dict[Tuple[str, str], Dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    grouped: Dict[Tuple[str, str], List[Dict]] = defaultdict(list)
    for row in rows:
        key = (str(row.get("icao") or ""), str(row.get("date_local") or ""))
        grouped[key].append(row)

    chosen: Dict[Tuple[str, str], Dict] = {}
    for key, items in grouped.items():
        items.sort(
            key=lambda row: (
                1 if str(row.get("row_id") or "").startswith("live:") else 0,
                row.get("issued_at_utc") or "",
            )
        )
        chosen[key] = items[-1]
    return chosen


@dataclass
class DaySignalRecord:
    icao: str
    local_date: str
    city: str
    latest_grade: Optional[str]
    market_verdict: Optional[str]
    market_best_signal_led_date: Optional[str]
    signal_scores: Dict[str, Optional[float]]
    signal_features: Dict[str, Dict[str, Optional[float]]]
    clean_move_outcome: int
    edge_move_outcome: int
    noisy_outcome: int
    weak_sample: bool


def _compute_day_snapshot_features(rows: Sequence[Dict]) -> Dict[str, Optional[float]]:
    sorted_rows = sorted(rows, key=lambda item: item.get("timestamp_utc") or "")
    model_delta_max = None
    model_delta_count = 0
    forecast_flip_count = 0
    obs_delta_max = None
    obs_delta_count = 0

    prev_forecast_max = None
    prev_outcome = None
    prev_metar_temp = None

    for row in sorted_rows:
        forecast = row.get("forecast") or {}
        metar = row.get("metar") or {}
        forecast_max = safe_float(forecast.get("final_max"))
        forecast_outcome = forecast.get("outcome")
        metar_temp = safe_float(metar.get("temp"))

        if prev_forecast_max is not None and forecast_max is not None:
            delta = abs(forecast_max - prev_forecast_max)
            if delta >= 0.75:
                model_delta_count += 1
                model_delta_max = delta if model_delta_max is None else max(model_delta_max, delta)
        if prev_outcome is not None and forecast_outcome and forecast_outcome != prev_outcome:
            forecast_flip_count += 1
        if prev_metar_temp is not None and metar_temp is not None:
            delta = abs(metar_temp - prev_metar_temp)
            if delta >= 1.0:
                obs_delta_count += 1
                obs_delta_max = delta if obs_delta_max is None else max(obs_delta_max, delta)

        prev_forecast_max = forecast_max
        prev_outcome = forecast_outcome or prev_outcome
        prev_metar_temp = metar_temp

    return {
        "model_delta_max": model_delta_max,
        "model_delta_count": float(model_delta_count),
        "forecast_flip_count": float(forecast_flip_count),
        "obs_delta_max": obs_delta_max,
        "obs_delta_count": float(obs_delta_count),
    }


def _score_model_delta(features: Dict[str, Optional[float]]) -> Optional[float]:
    delta = safe_float(features.get("model_delta_max"))
    if delta is None:
        return None
    flips = safe_float(features.get("forecast_flip_count")) or 0.0
    count = safe_float(features.get("model_delta_count")) or 0.0
    base = clamp(delta / 2.0)
    penalty = min(0.55, max(0.0, flips - 1.0) * 0.07 + max(0.0, count - 3.0) * 0.03)
    return round(clamp(base - penalty), 3)


def _score_obs_delta(features: Dict[str, Optional[float]], verification_row: Dict) -> Optional[float]:
    delta = safe_float(features.get("obs_delta_max"))
    if delta is None:
        return None
    metar_age = safe_float(verification_row.get("metar_age_at_issue"))
    age_penalty = 0.0
    if metar_age is not None:
        if metar_age > 25:
            age_penalty = 0.25
        elif metar_age > 15:
            age_penalty = 0.12
    return round(clamp(delta / 3.0 - age_penalty), 3)


def _score_peak_timing_delta(verification_row: Dict, baseline_peak_hour: Optional[int]) -> Tuple[Optional[float], Dict[str, Optional[float]]]:
    issued_peak_local = verification_row.get("issued_peak_local")
    peak_timing_error = safe_float(verification_row.get("peak_timing_error"))
    issued_minutes = parse_hhmm_to_minutes(issued_peak_local)
    peak_shift_h = None
    if issued_minutes is not None and baseline_peak_hour is not None:
        peak_shift_h = abs(issued_minutes - baseline_peak_hour * 60) / 60.0
    if peak_timing_error is None:
        return None, {"peak_timing_error": None, "peak_shift_h": peak_shift_h}
    base = clamp(1.0 - peak_timing_error / 6.0)
    if peak_shift_h is not None and peak_shift_h >= 1.0 and peak_timing_error <= 2.5:
        base = clamp(base + 0.15)
    return round(base, 3), {"peak_timing_error": peak_timing_error, "peak_shift_h": peak_shift_h}


def _score_local_bias(verification_row: Dict) -> Tuple[Optional[float], Dict[str, Optional[float]]]:
    support_flags = [
        verification_row.get("wu_supported_flag"),
        verification_row.get("pws_supported_flag"),
        verification_row.get("nearby_supported_flag"),
    ]
    support_true_count = sum(1 for flag in support_flags if flag is True)
    conflict_flags = set(verification_row.get("source_conflict_flags_at_issue") or [])
    local_conflict_count = sum(
        1
        for flag in conflict_flags
        if flag
        in {
            "local_bias_detected",
            "consensus_local_bias_detected",
            "consensus_local_hotspot",
            "pws_metar_divergence",
            "wu_metar_divergence",
            "consensus_sparse_support",
            "consensus_mixed",
        }
    )
    if support_true_count == 0 and local_conflict_count == 0:
        return None, {"support_true_count": 0.0, "local_conflict_count": 0.0}
    if support_true_count > 0:
        score = clamp(0.55 + 0.15 * support_true_count - 0.10 * local_conflict_count)
    else:
        score = 0.25
    return round(score, 3), {
        "support_true_count": float(support_true_count),
        "local_conflict_count": float(local_conflict_count),
    }


def _clean_move_outcome(verification_row: Dict) -> int:
    tmax_error = safe_float(verification_row.get("tmax_absolute_error"))
    grade = str(verification_row.get("verification_quality_grade") or "")
    false_upside = bool(verification_row.get("false_upside_after_closeout_flag"))
    if tmax_error is None or grade in {"D", "F"}:
        return 0
    return int(tmax_error <= 0.5 and not false_upside)


def build_day_signal_records(repo_root: Path) -> List[DaySignalRecord]:
    reliability_rows = load_csv_rows(repo_root / "reports" / "analysis" / "source_city_reliability.csv")
    city_names = {row["icao"]: row.get("city", row["icao"]) for row in reliability_rows}
    weak_sample_map = {row["icao"]: str(row.get("weak_sample_flag") or "").lower() == "true" for row in reliability_rows}

    verification_rows = load_primary_verification_rows(repo_root / "data" / "source_verification.jsonl")
    stations_source = (repo_root / "polymeteo_unified.py").read_text(encoding="utf-8")
    peak_baselines = extract_station_peak_baselines(stations_source)

    records: List[DaySignalRecord] = []
    grouped_rows_cache: Dict[str, Dict[str, List[Dict]]] = {}
    for (icao, local_date), verification_row in sorted(verification_rows.items()):
        if icao not in grouped_rows_cache:
            grouped_rows_cache[icao] = load_backtest_rows(repo_root / "data" / "backtest_snapshots", icao)
        day_rows = grouped_rows_cache[icao].get(local_date, [])
        if not day_rows:
            continue

        snapshot_features = _compute_day_snapshot_features(day_rows)
        market_analysis, _ = analyze_local_day(icao, local_date, day_rows)

        model_score = _score_model_delta(snapshot_features)
        obs_score = _score_obs_delta(snapshot_features, verification_row)
        peak_score, peak_features = _score_peak_timing_delta(verification_row, peak_baselines.get(icao))
        local_score, local_features = _score_local_bias(verification_row)

        signal_scores = {
            "model_delta": model_score,
            "obs_delta": obs_score,
            "peak_timing_delta": peak_score,
            "local_bias": local_score,
        }
        signal_features = {
            "model_delta": {
                "model_delta_max": snapshot_features.get("model_delta_max"),
                "forecast_flip_count": snapshot_features.get("forecast_flip_count"),
                "model_delta_count": snapshot_features.get("model_delta_count"),
            },
            "obs_delta": {
                "obs_delta_max": snapshot_features.get("obs_delta_max"),
                "obs_delta_count": snapshot_features.get("obs_delta_count"),
                "metar_age_at_issue": safe_float(verification_row.get("metar_age_at_issue")),
            },
            "peak_timing_delta": peak_features,
            "local_bias": local_features,
        }
        records.append(
            DaySignalRecord(
                icao=icao,
                local_date=local_date,
                city=city_names.get(icao, icao),
                latest_grade=verification_row.get("verification_quality_grade"),
                market_verdict=market_analysis.leadlag_verdict,
                market_best_signal_led_date=market_analysis.local_date if market_analysis.leadlag_verdict == "signal-led move" else None,
                signal_scores=signal_scores,
                signal_features=signal_features,
                clean_move_outcome=_clean_move_outcome(verification_row),
                edge_move_outcome=int(market_analysis.leadlag_verdict == "signal-led move"),
                noisy_outcome=int(market_analysis.leadlag_verdict in {"false positive signal", "no-trade", "late signal"}),
                weak_sample=weak_sample_map.get(icao, False),
            )
        )
    return records


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _brier(probabilities: Sequence[float], outcomes: Sequence[int]) -> Optional[float]:
    if not probabilities or not outcomes or len(probabilities) != len(outcomes):
        return None
    return mean((p - y) ** 2 for p, y in zip(probabilities, outcomes))


def _brier_skill(probabilities: Sequence[float], outcomes: Sequence[int]) -> Optional[float]:
    if not outcomes:
        return None
    base_rate = mean(outcomes)
    climatology = _brier([base_rate] * len(outcomes), outcomes)
    brier = _brier(probabilities, outcomes)
    if climatology in (None, 0) or brier is None:
        return None
    return 1.0 - (brier / climatology)


def _contingency(scores: Sequence[Optional[float]], outcomes: Sequence[int], threshold: float = 0.6) -> Dict[str, Optional[float]]:
    filtered = [(score, outcome) for score, outcome in zip(scores, outcomes) if score is not None]
    if not filtered:
        return {
            "sample_size": 0,
            "fired_count": 0,
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "tn": 0,
            "precision": None,
            "recall": None,
            "f1": None,
            "false_alarm_rate": None,
            "balanced_accuracy": None,
        }
    tp = fp = fn = tn = 0
    for score, outcome in filtered:
        fired = score >= threshold
        if fired and outcome:
            tp += 1
        elif fired and not outcome:
            fp += 1
        elif not fired and outcome:
            fn += 1
        else:
            tn += 1
    precision = None if tp + fp == 0 else tp / (tp + fp)
    recall = None if tp + fn == 0 else tp / (tp + fn)
    f1 = None if precision is None or recall is None or precision + recall == 0 else 2 * precision * recall / (precision + recall)
    false_alarm = None if fp + tn == 0 else fp / (fp + tn)
    specificity = None if tn + fp == 0 else tn / (tn + fp)
    balanced_accuracy = None if recall is None or specificity is None else (recall + specificity) / 2
    return {
        "sample_size": len(filtered),
        "fired_count": tp + fp,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_alarm_rate": false_alarm,
        "balanced_accuracy": balanced_accuracy,
    }


def compute_signal_family_metrics(records: Sequence[DaySignalRecord]) -> List[Dict[str, object]]:
    metrics: List[Dict[str, object]] = []
    for family in SIGNAL_FAMILIES:
        family_scores = [record.signal_scores.get(family) for record in records]
        clean_outcomes = [record.clean_move_outcome for record in records]
        edge_outcomes = [record.edge_move_outcome for record in records]
        noisy_outcomes = [record.noisy_outcome for record in records]

        clean_cont = _contingency(family_scores, clean_outcomes)
        edge_cont = _contingency(family_scores, edge_outcomes)
        valid_scores = [score for score in family_scores if score is not None]
        valid_clean = [outcome for score, outcome in zip(family_scores, clean_outcomes) if score is not None]
        valid_edge = [outcome for score, outcome in zip(family_scores, edge_outcomes) if score is not None]
        valid_noisy = [outcome for score, outcome in zip(family_scores, noisy_outcomes) if score is not None]
        clean_brier = _brier(valid_scores, valid_clean)
        edge_brier = _brier(valid_scores, valid_edge)
        clean_skill = _brier_skill(valid_scores, valid_clean)
        edge_skill = _brier_skill(valid_scores, valid_edge)
        average_score = mean(valid_scores) if valid_scores else None
        noise_rate_fired = None
        fired_scores = [(score, noisy) for score, noisy in zip(family_scores, noisy_outcomes) if score is not None and score >= 0.6]
        if fired_scores:
            noise_rate_fired = mean(noisy for _, noisy in fired_scores)

        coverage = len(valid_scores) / len(records) if records else 0.0
        utility = 0.0
        if edge_cont["precision"] is not None:
            utility += 0.35 * edge_cont["precision"]
        if edge_cont["recall"] is not None:
            utility += 0.20 * edge_cont["recall"]
        if clean_cont["precision"] is not None:
            utility += 0.20 * clean_cont["precision"]
        if edge_skill is not None and edge_skill > 0:
            utility += 0.15 * min(1.0, edge_skill)
        if edge_cont["false_alarm_rate"] is not None:
            utility += 0.10 * (1.0 - edge_cont["false_alarm_rate"])
            utility -= 0.20 * max(0.0, edge_cont["false_alarm_rate"] - 0.5)
        if noise_rate_fired is not None:
            utility -= 0.10 * max(0.0, noise_rate_fired - 0.3)
        if edge_skill is not None and edge_skill < 0:
            utility -= 0.15 * min(1.0, abs(edge_skill))
        utility *= min(1.0, coverage / 0.75 if coverage else 0.0)
        utility = clamp(utility)

        metrics.append(
            {
                "signal_family": family,
                "sample_size": len(valid_scores),
                "coverage_rate": round(coverage, 3),
                "average_score": None if average_score is None else round(average_score, 3),
                "clean_precision": None if clean_cont["precision"] is None else round(clean_cont["precision"], 3),
                "clean_recall": None if clean_cont["recall"] is None else round(clean_cont["recall"], 3),
                "clean_false_alarm_rate": None
                if clean_cont["false_alarm_rate"] is None
                else round(clean_cont["false_alarm_rate"], 3),
                "edge_precision": None if edge_cont["precision"] is None else round(edge_cont["precision"], 3),
                "edge_recall": None if edge_cont["recall"] is None else round(edge_cont["recall"], 3),
                "edge_false_alarm_rate": None
                if edge_cont["false_alarm_rate"] is None
                else round(edge_cont["false_alarm_rate"], 3),
                "clean_brier": None if clean_brier is None else round(clean_brier, 3),
                "edge_brier": None if edge_brier is None else round(edge_brier, 3),
                "clean_brier_skill": None if clean_skill is None else round(clean_skill, 3),
                "edge_brier_skill": None if edge_skill is None else round(edge_skill, 3),
                "fired_noise_rate": None if noise_rate_fired is None else round(noise_rate_fired, 3),
                "trade_utility_score": round(utility, 3),
                "weak_sample_flag": len(valid_scores) < 6,
            }
        )
    metrics.sort(key=lambda row: (-(row["trade_utility_score"] or 0.0), -(row["sample_size"] or 0), row["signal_family"]))
    return metrics


def compute_city_family_matrix(records: Sequence[DaySignalRecord]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    grouped: Dict[Tuple[str, str], List[DaySignalRecord]] = defaultdict(list)
    for record in records:
        for family in SIGNAL_FAMILIES:
            grouped[(record.icao, family)].append(record)

    for (icao, family), items in grouped.items():
        scores = [item.signal_scores.get(family) for item in items]
        edge_outcomes = [item.edge_move_outcome for item in items]
        clean_outcomes = [item.clean_move_outcome for item in items]
        cont = _contingency(scores, edge_outcomes)
        valid_scores = [score for score in scores if score is not None]
        if not valid_scores:
            continue
        rows.append(
            {
                "icao": icao,
                "signal_family": family,
                "sample_size": len(valid_scores),
                "average_score": round(mean(valid_scores), 3),
                "edge_precision": None if cont["precision"] is None else round(cont["precision"], 3),
                "edge_recall": None if cont["recall"] is None else round(cont["recall"], 3),
                "clean_hit_rate": round(mean(outcome for score, outcome in zip(scores, clean_outcomes) if score is not None), 3),
                "weak_sample_flag": len(valid_scores) < 4,
            }
        )
    rows.sort(key=lambda row: (row["icao"], -(row["edge_precision"] or 0.0), row["signal_family"]))
    return rows


def build_signal_quality_outputs(repo_root: Path) -> Dict[str, Path]:
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    records = build_day_signal_records(repo_root)
    family_metrics = compute_signal_family_metrics(records)
    city_matrix = compute_city_family_matrix(records)

    ranking_path = report_dir / "signal_quality_ranking.csv"
    metrics_path = report_dir / "signal_quality_metrics.csv"
    city_path = report_dir / "signal_quality_city_matrix.csv"
    audit_path = report_dir / "signal_quality_audit.md"

    with ranking_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "rank",
                "signal_family",
                "trade_utility_score",
                "sample_size",
                "coverage_rate",
                "edge_precision",
                "edge_recall",
                "edge_false_alarm_rate",
                "edge_brier_skill",
                "clean_precision",
                "clean_brier_skill",
                "fired_noise_rate",
                "weak_sample_flag",
            ],
        )
        writer.writeheader()
        for index, row in enumerate(family_metrics, start=1):
            writer.writerow(
                {
                    "rank": index,
                    "signal_family": row["signal_family"],
                    "trade_utility_score": row["trade_utility_score"],
                    "sample_size": row["sample_size"],
                    "coverage_rate": row["coverage_rate"],
                    "edge_precision": row["edge_precision"],
                    "edge_recall": row["edge_recall"],
                    "edge_false_alarm_rate": row["edge_false_alarm_rate"],
                    "edge_brier_skill": row["edge_brier_skill"],
                    "clean_precision": row["clean_precision"],
                    "clean_brier_skill": row["clean_brier_skill"],
                    "fired_noise_rate": row["fired_noise_rate"],
                    "weak_sample_flag": row["weak_sample_flag"],
                }
            )

    with metrics_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(family_metrics[0].keys()) if family_metrics else ["signal_family"])
        writer.writeheader()
        for row in family_metrics:
            writer.writerow(row)

    with city_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(city_matrix[0].keys()) if city_matrix else ["icao", "signal_family"])
        writer.writeheader()
        for row in city_matrix:
            writer.writerow(row)

    top = family_metrics[0] if family_metrics else None
    weak = family_metrics[-1] if family_metrics else None
    stable = [
        row
        for row in family_metrics
        if not row["weak_sample_flag"]
        and (row["clean_precision"] or 0.0) >= 0.5
        and (row["clean_false_alarm_rate"] or 1.0) <= 0.65
        and (row["fired_noise_rate"] or 0.0) <= 0.30
    ]
    noisy = [
        row
        for row in family_metrics
        if (row["fired_noise_rate"] or 0.0) >= 0.30
        or (row["edge_false_alarm_rate"] or 0.0) >= 0.70
    ]

    lines = [
        "# Signal Quality Audit",
        "",
        "- This audit treats signal families as trade-decision candidates, not as abstract meteorological features.",
        "- Positive outcome for trade usefulness = `signal-led move` day from market repricing analysis.",
        "- Positive outcome for forecast cleanliness = `tmax_absolute_error <= 0.5C` with no false upside after closeout and no D/F verification grade.",
        "",
        "## Ranking",
        "",
    ]
    if top:
        lines.append(
            f"- Strongest current family on a relative basis: `{top['signal_family']}` with utility score `{top['trade_utility_score']}`."
        )
    if weak:
        lines.append(
            f"- Weakest current family: `{weak['signal_family']}` with utility score `{weak['trade_utility_score']}`."
        )
    lines.extend(
        [
            f"- Stable families: {', '.join(row['signal_family'] for row in stable) if stable else 'none fully stable yet'}.",
            f"- Noisy families: {', '.join(row['signal_family'] for row in noisy) if noisy else 'none dominant'}.",
            "- Important: no family currently shows positive edge Brier skill; this is a ranking of the current stack, not proof of standalone trade readiness.",
            "",
            "## Family verdicts",
            "",
            "| Signal family | Trade utility | Edge precision | Edge false alarm | Brier skill (edge) | Sample | Verdict |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in family_metrics:
        if row["weak_sample_flag"]:
            verdict = "tentative"
        elif (
            (row["edge_precision"] or 0.0) >= 0.35
            and (row["edge_false_alarm_rate"] or 1.0) <= 0.4
            and (row["edge_brier_skill"] or -1.0) > 0
        ):
            verdict = "useful"
        elif (row["fired_noise_rate"] or 0.0) >= 0.5:
            verdict = "noisy"
        else:
            verdict = "mixed"
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["signal_family"]),
                    str(row["trade_utility_score"]),
                    str(row["edge_precision"] if row["edge_precision"] is not None else "—"),
                    str(row["edge_false_alarm_rate"] if row["edge_false_alarm_rate"] is not None else "—"),
                    str(row["edge_brier_skill"] if row["edge_brier_skill"] is not None else "—"),
                    str(row["sample_size"]),
                    verdict,
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## What this means",
            "",
            "- `model_delta`: strongest when forecast moves are large **and** not flip-flopping. It degrades fast on noisy boundary days.",
            "- `obs_delta`: usually cleaner than model noise, but loses value when METAR age is not truly fresh or when the move is already obvious to the market.",
            "- `peak_timing_delta`: currently more useful as a **risk filter** than as a standalone trade trigger; severe timing drift should push a city into conservative mode.",
            "- `local_bias`: helpful only when local support flags are present and conflicts stay low; otherwise it becomes pure narrative noise.",
            "",
            "## Contingency-style reading",
            "",
            "- `edge_precision`: of the days where the family fired strongly, how often it actually led to a signal-led market move.",
            "- `edge_false_alarm_rate`: how often a strong family fire happened on a non-edge day.",
            "- `clean_precision`: of the days where the family fired, how often settlement stayed clean and closeout did not break it.",
            "- `Brier skill`: whether the family's probabilistic score beats a naive climatology baseline.",
            "",
            "## Current recommendation",
            "",
            "- Prefer `obs_delta` as the cleanest relative ingredient today, but not as a standalone trigger.",
            "- Keep `model_delta` only when the day is not flip-flopping; noisy model shifts have very weak trade value.",
            "- Use `peak_timing_delta` as a lockout / caution layer until more live peak rows accumulate.",
            "- Use `local_bias` only on cities where support is verified, not just because PWS/WU tells a compelling story.",
        ]
    )
    audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "signal_quality_audit": audit_path,
        "signal_quality_ranking": ranking_path,
        "signal_quality_metrics": metrics_path,
        "signal_quality_city_matrix": city_path,
    }
