#!/usr/bin/env python3
"""Source reliability drilldown for blocked/noisy weather-brain cities.

Read-only root-cause board for source reliability and Telegram safety. It does
not change source policy, forecast logic, trading logic, Telegram sends, live
flags, or risk limits.
"""

from __future__ import annotations

import csv
import argparse
import hashlib
import json
import math
import mmap
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_brain_policy import SOURCE_REGISTRY_JSON, source_registry_entry  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SOURCE_TRUTH_JSON = ANALYSIS_DIR / "source_truth_scoreboard.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
INTRADAY_REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
PAPER_SIM_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
POSITIONING_CSV = ANALYSIS_DIR / "current_positioning_matrix.csv"
CITY_STATUS_CSV = ANALYSIS_DIR / "city_status_matrix.csv"
READINESS_CSV = ANALYSIS_DIR / "confidence_activation_readiness.csv"
PROMOTION_REVIEW_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
MATURITY_REPORT_CSV = ANALYSIS_DIR / "city_maturity_report.csv"
BACKTEST_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
SOURCE_SPLIT_BACKFILL_MAX_FILES = 14
CANONICAL_TIMING_BLOCK_STATUSES = {
    "post_close_block",
    "late_watch_only",
    "preheat_wait",
    "preheat_watch_only",
}

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.csv"
SOURCE_SPLIT_JOURNAL_JSON = ANALYSIS_DIR / "weather_brain_source_split_evidence_journal.json"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def csv_icaos(path: Path) -> set[str]:
    return {str(row.get("icao") or "").strip().upper() for row in read_csv_rows(path) if row.get("icao")}


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def rows_by_icao_multi(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def source_truth_by_name(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("source_name") or ""): row for row in rows(payload)}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def observed_temp_from_key(value: Any) -> float | None:
    text = str(value or "").strip()
    if "|" not in text:
        return None
    return safe_float(text.rsplit("|", 1)[-1])


def market_bucket_to_c(value: Any, unit: Any) -> float | None:
    bucket = safe_float(value)
    if bucket is None:
        return None
    unit_text = str(unit or "").strip().upper()
    if unit_text == "F":
        return (bucket - 32.0) * 5.0 / 9.0
    return bucket


def observed_source_split_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    metar_temp = safe_float(detail.get("metar_observed_temp_c"))
    wu_temp = safe_float(detail.get("wu_observed_temp_c"))
    pws_temp = safe_float(detail.get("pws_observed_temp_c"))
    day_max = safe_float(detail.get("day_max_c"))
    actual_bucket_market = safe_float(detail.get("actual_bucket"))
    actual_bucket_unit = str(detail.get("actual_bucket_unit") or detail.get("unit") or "").strip().upper()
    actual_bucket_c = market_bucket_to_c(actual_bucket_market, actual_bucket_unit)
    consistency = safe_float(detail.get("source_consistency_score"))
    trust = safe_float(detail.get("observation_trust_score"))
    wu_delta = safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = safe_float(detail.get("pws_metar_delta_c"))

    tags: list[str] = []
    backup_temps = [value for value in (wu_temp, pws_temp) if value is not None]
    if consistency is not None and consistency < 0.5:
        tags.append("low_source_consistency")
    if trust is not None and trust < 0.5:
        tags.append("low_observation_trust")
    if wu_delta is not None and abs(wu_delta) >= 2.0:
        tags.append("wu_metar_split")
    if pws_delta is not None and abs(pws_delta) >= 2.0:
        tags.append("pws_metar_split")
    if metar_temp is not None and backup_temps:
        warmer_backups = [value for value in backup_temps if value - metar_temp >= 1.5]
        colder_backups = [value for value in backup_temps if metar_temp - value >= 1.5]
        if warmer_backups and len(warmer_backups) == len(backup_temps):
            tags.append("primary_metar_cold_vs_backups")
        elif colder_backups and len(colder_backups) == len(backup_temps):
            tags.append("primary_metar_warm_vs_backups")
        elif warmer_backups or colder_backups:
            tags.append("primary_metar_split_vs_one_backup")
    if wu_temp is not None and pws_temp is not None and abs(wu_temp - pws_temp) >= 2.0:
        tags.append("backup_sources_disagree")
    if day_max is not None:
        if pws_temp is not None and abs(pws_temp - day_max) <= 0.5:
            tags.append("pws_matches_daymax")
        if wu_temp is not None and abs(wu_temp - day_max) <= 0.5:
            tags.append("wu_matches_daymax")
        if metar_temp is not None and abs(metar_temp - day_max) <= 0.5:
            tags.append("metar_matches_daymax")
    if actual_bucket_unit == "F" and actual_bucket_c is not None:
        tags.append("actual_bucket_unit_normalized")
    if actual_bucket_c is not None:
        if pws_temp is not None and abs(pws_temp - actual_bucket_c) <= 0.5:
            tags.append("pws_matches_actual_bucket")
        if wu_temp is not None and abs(wu_temp - actual_bucket_c) <= 0.5:
            tags.append("wu_matches_actual_bucket")
        if metar_temp is not None and abs(metar_temp - actual_bucket_c) <= 0.5:
            tags.append("metar_matches_actual_bucket")

    source_temps = {
        name: value
        for name, value in {
            "metar": metar_temp,
            "wu": wu_temp,
            "pws": pws_temp,
        }.items()
        if value is not None
    }
    source_errors = (
        {name: round(abs(value - actual_bucket_c), 2) for name, value in source_temps.items()}
        if actual_bucket_c is not None
        else {}
    )
    source_signed_errors = (
        {name: round(value - actual_bucket_c, 2) for name, value in source_temps.items()}
        if actual_bucket_c is not None
        else {}
    )
    exact_sources = sorted(name for name, error in source_errors.items() if error <= 0.5)
    min_error = min(source_errors.values()) if source_errors else None
    closest_sources = sorted(name for name, error in source_errors.items() if min_error is not None and error == min_error)
    current_split_sample_count = 1 if actual_bucket_c is not None and source_temps else 0
    preferred_source: str | None = None
    deweight_candidates: list[str] = []
    if actual_bucket_c is None or not source_errors:
        split_decision = "missing_actual_bucket_or_observed_source"
        source_split_operator_decision = "collect actual bucket and observed-source values before choosing/deweighting any source"
    elif len(exact_sources) == 1:
        preferred_source = exact_sources[0]
        deweight_candidates = sorted(name for name, error in source_errors.items() if name != preferred_source and error >= 1.5)
        split_decision = "single_observed_source_matches_truth"
        source_split_operator_decision = (
            f"prefer {preferred_source} for this replay sample"
            + (f"; deweight {','.join(deweight_candidates)} candidates until more samples clear" if deweight_candidates else "")
        )
    elif len(exact_sources) > 1:
        split_decision = "multiple_observed_sources_match_truth"
        source_split_operator_decision = "observed sources agree with truth closely enough; replay nowcast before source deweight"
    elif len(closest_sources) > 1:
        closest_values = [source_temps[name] for name in closest_sources if name in source_temps]
        truth_between_sources = (
            actual_bucket_c is not None
            and closest_values
            and min(closest_values) < actual_bucket_c < max(closest_values)
        )
        all_closest_same_value = len({round(value, 2) for value in closest_values}) == 1
        if truth_between_sources:
            split_decision = "truth_between_split_sources"
            source_split_operator_decision = "do not choose a source from this sample; keep hard/review-only until replay sample separates METAR/WU/PWS"
        elif all_closest_same_value:
            split_decision = "observed_sources_coherent_but_miss_truth"
            source_split_operator_decision = "observed sources agree with each other but miss truth; replay nowcast/daymax path before source deweight"
        else:
            split_decision = "multiple_closest_sources_unresolved"
            source_split_operator_decision = "multiple observed sources are equally close; collect more replay samples before source deweight"
    else:
        preferred_source = closest_sources[0] if closest_sources else None
        deweight_candidates = sorted(
            name for name, error in source_errors.items() if preferred_source and name != preferred_source and error >= 2.0
        )
        split_decision = "closest_observed_source_candidate"
        source_split_operator_decision = (
            f"{preferred_source} is closest to truth in this sample, but require replay durability before strict/TG review"
            if preferred_source
            else "collect more source truth before source decision"
        )

    if (
        split_decision in {"truth_between_split_sources", "closest_observed_source_candidate"}
        and ("low_observation_trust" in tags or "low_source_consistency" in tags)
    ):
        split_decision = f"{split_decision}_low_trust"
        source_split_operator_decision += "; low trust/consistency keeps this as source repair evidence"

    if "primary_metar_cold_vs_backups" in tags and {"pws_matches_daymax", "pws_matches_actual_bucket"} & set(tags):
        split_class = "primary_metar_cold_backup_supports_daymax"
        repair_step = "replay in-window trace; if WU/PWS continue to match observed bucket, deweight METAR for this regime before strict/TG review"
    elif "primary_metar_cold_vs_backups" in tags or "primary_metar_warm_vs_backups" in tags:
        split_class = "primary_metar_vs_backup_split"
        repair_step = "replay METAR/WU/PWS split against observed bucket and choose/deweight noisy source before strict/TG review"
    elif "backup_sources_disagree" in tags:
        split_class = "backup_sources_disagree"
        repair_step = "collect fresh in-window backup-source sample before judging nowcast or source promotion"
    elif {"wu_metar_split", "pws_metar_split"} & set(tags):
        split_class = "observed_sources_split"
        repair_step = "compare observed-source split against active bucket truth before source trust upgrade"
    elif backup_temps and metar_temp is not None:
        split_class = "observed_sources_coherent"
        repair_step = "observed sources are coherent enough; replay nowcast against observed heating path"
    else:
        split_class = "observed_split_insufficient"
        repair_step = "collect fresh METAR/WU/PWS observed trace before source promotion"

    if split_class == "observed_sources_coherent" and (
        "low_observation_trust" in tags
        or "low_source_consistency" in tags
    ):
        split_class = "observed_sources_coherent_low_trust"
        repair_step = "observed sources are directionally coherent, but trust/support is too weak; refresh observed trace before nowcast promotion"

    temps = {
        "metar": metar_temp,
        "wu": wu_temp,
        "pws": pws_temp,
        "day_max": day_max,
    }
    if actual_bucket_market is not None and actual_bucket_unit == "F":
        temps["actual_bucket_market_F"] = actual_bucket_market
        temps["actual_bucket_c"] = round(actual_bucket_c, 1) if actual_bucket_c is not None else None
    else:
        temps["actual_bucket"] = actual_bucket_c
    summary = ", ".join(f"{name}={value}" for name, value in temps.items() if value is not None)
    return {
        "actual_bucket_c": round(actual_bucket_c, 2) if actual_bucket_c is not None else None,
        "actual_bucket_unit": actual_bucket_unit or None,
        "observed_source_errors_c": source_errors,
        "observed_source_signed_errors_c": source_signed_errors,
        "observed_source_exact_match_sources": exact_sources,
        "observed_source_closest_sources": closest_sources,
        "observed_source_split_sample_count": current_split_sample_count,
        "observed_source_split_min_samples": 3,
        "observed_source_split_rows_to_resolution": max(0, 3 - current_split_sample_count),
        "observed_source_split_sample_state": "current_snapshot_only" if current_split_sample_count else "missing_current_snapshot",
        "observed_source_split_decision": split_decision,
        "observed_source_preferred_source": preferred_source,
        "observed_source_deweight_candidates": deweight_candidates,
        "observed_source_split_operator_decision": source_split_operator_decision,
        "observed_source_split_class": split_class,
        "observed_source_split_tags": sorted(dict.fromkeys(tags)),
        "observed_source_split_summary": summary or None,
        "suggested_source_repair_step": repair_step,
    }


def read_source_split_journal(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"schema_version": 1, "samples": []}
    payload = read_json(path)
    samples = payload.get("samples")
    return {
        "schema_version": 1,
        "samples": [sample for sample in samples if isinstance(sample, Mapping)] if isinstance(samples, list) else [],
    }


def observed_source_split_sample(*, icao: str, detail: Mapping[str, Any], generated_at_utc: str) -> dict[str, Any] | None:
    actual_bucket_c = safe_float(detail.get("actual_bucket_c"))
    errors = detail.get("observed_source_errors_c")
    if actual_bucket_c is None or not isinstance(errors, Mapping) or not errors:
        return None
    source_temps = {
        "metar": safe_float(detail.get("metar_observed_temp_c")),
        "wu": safe_float(detail.get("wu_observed_temp_c")),
        "pws": safe_float(detail.get("pws_observed_temp_c")),
    }
    source_temps = {name: value for name, value in source_temps.items() if value is not None}
    if not source_temps:
        return None
    local_date = str(detail.get("local_date") or generated_at_utc[:10])
    identity_payload = {
        "icao": icao,
        "local_date": local_date,
        "actual_bucket_c": round(actual_bucket_c, 2),
        "day_max_c": safe_float(detail.get("day_max_c")),
        "metar_observation_key": detail.get("metar_observation_key"),
        "wu_observation_key": detail.get("wu_observation_key"),
        "pws_observation_key": detail.get("pws_observation_key"),
        "source_temps_c": {name: round(value, 2) for name, value in source_temps.items()},
    }
    sample_key = hashlib.sha1(
        json.dumps(identity_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return {
        "sample_key": sample_key,
        "icao": icao,
        "local_date": local_date,
        "recorded_at_utc": generated_at_utc,
        "actual_bucket_c": round(actual_bucket_c, 2),
        "actual_bucket_unit": detail.get("actual_bucket_unit"),
        "day_max_c": safe_float(detail.get("day_max_c")),
        "source_temps_c": {name: round(value, 2) for name, value in source_temps.items()},
        "observed_source_errors_c": {str(name): safe_float(value) for name, value in errors.items()},
        "observed_source_signed_errors_c": detail.get("observed_source_signed_errors_c") or {},
        "observed_source_exact_match_sources": detail.get("observed_source_exact_match_sources") or [],
        "observed_source_closest_sources": detail.get("observed_source_closest_sources") or [],
        "observed_source_split_decision": detail.get("observed_source_split_decision"),
        "observed_source_split_class": detail.get("observed_source_split_class"),
        "observed_source_split_summary": detail.get("observed_source_split_summary"),
    }


def add_source_split_sample(journal_payload: dict[str, Any], sample: Mapping[str, Any] | None) -> bool:
    if not sample:
        return False
    samples = journal_payload.setdefault("samples", [])
    if not isinstance(samples, list):
        journal_payload["samples"] = samples = []
    sample_key = str(sample.get("sample_key") or "")
    if not sample_key:
        return False
    existing_keys = {str(item.get("sample_key") or "") for item in samples if isinstance(item, Mapping)}
    if sample_key in existing_keys:
        return False
    samples.append(dict(sample))
    samples.sort(key=lambda item: (str(item.get("icao") or ""), str(item.get("local_date") or ""), str(item.get("recorded_at_utc") or "")))
    if len(samples) > 500:
        del samples[:-500]
    return True


def observed_source_split_durable_detail(
    *,
    icao: str,
    journal_payload: Mapping[str, Any],
    journal_path: Path | None,
) -> dict[str, Any]:
    min_samples = 3
    samples = [
        sample
        for sample in journal_payload.get("samples", [])
        if isinstance(sample, Mapping) and str(sample.get("icao") or "").upper() == icao
    ]
    samples = sorted(samples, key=lambda item: str(item.get("recorded_at_utc") or ""))
    sample_count = len(samples)
    exact_counts: Counter[str] = Counter()
    closest_counts: Counter[str] = Counter()
    error_totals: dict[str, float] = {}
    error_counts: Counter[str] = Counter()
    latest_decisions = [sample.get("observed_source_split_decision") for sample in samples[-5:] if sample.get("observed_source_split_decision")]
    for sample in samples:
        for source_name in sample.get("observed_source_exact_match_sources") or []:
            exact_counts[str(source_name)] += 1
        for source_name in sample.get("observed_source_closest_sources") or []:
            closest_counts[str(source_name)] += 1
        errors = sample.get("observed_source_errors_c")
        if isinstance(errors, Mapping):
            for source_name, error_value in errors.items():
                parsed = safe_float(error_value)
                if parsed is None:
                    continue
                key = str(source_name)
                error_totals[key] = error_totals.get(key, 0.0) + parsed
                error_counts[key] += 1
    avg_errors = {
        source_name: round(total / error_counts[source_name], 2)
        for source_name, total in sorted(error_totals.items())
        if error_counts[source_name]
    }
    preferred_source: str | None = None
    deweight_candidates: list[str] = []
    durable_decision = "collect_more_source_split_samples"
    operator_decision = "collect durable observed-source samples before choosing or deweighting any source"
    if sample_count >= min_samples:
        strongest_exact = exact_counts.most_common(1)
        strongest_closest = closest_counts.most_common(1)
        if strongest_exact and strongest_exact[0][1] >= 2:
            preferred_source = strongest_exact[0][0]
            deweight_candidates = sorted(
                source_name
                for source_name, avg_error in avg_errors.items()
                if source_name != preferred_source and avg_error >= 1.5
            )
            durable_decision = "preferred_source_candidate_review_only"
            operator_decision = (
                f"{preferred_source} has durable truth support; keep TG/live suppressed until operator review and full strict gate"
            )
        elif strongest_closest and strongest_closest[0][1] >= 2:
            preferred_source = strongest_closest[0][0]
            deweight_candidates = sorted(
                source_name
                for source_name, avg_error in avg_errors.items()
                if source_name != preferred_source and avg_error >= 2.0
            )
            durable_decision = "closest_source_candidate_review_only"
            operator_decision = (
                f"{preferred_source} is repeatedly closest to truth; use as review evidence only until more closeouts confirm"
            )
        else:
            durable_decision = "durable_split_unresolved"
            operator_decision = "durable samples still do not isolate one reliable observed source; keep suppressed"
    return {
        "observed_source_split_durable_sample_count": sample_count,
        "observed_source_split_durable_min_samples": min_samples,
        "observed_source_split_durable_rows_to_resolution": max(0, min_samples - sample_count),
        "observed_source_split_journal_state": "durable_journal_active" if journal_path else "current_payload_only",
        "observed_source_split_journal_path": str(journal_path) if journal_path else None,
        "observed_source_truth_exact_counts": dict(sorted(exact_counts.items())),
        "observed_source_truth_closest_counts": dict(sorted(closest_counts.items())),
        "observed_source_avg_abs_error_c": avg_errors,
        "observed_source_durable_decision": durable_decision,
        "observed_source_durable_preferred_source": preferred_source,
        "observed_source_durable_deweight_candidates": deweight_candidates,
        "observed_source_durable_operator_decision": operator_decision,
        "observed_source_recent_split_decisions": latest_decisions,
        "observed_source_split_sample_keys": [str(sample.get("sample_key")) for sample in samples[-5:] if sample.get("sample_key")],
    }


def write_source_split_journal(path: Path, payload: Mapping[str, Any], generated_at_utc: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = {
        "schema_version": 1,
        "updated_at_utc": generated_at_utc,
        "samples": payload.get("samples") if isinstance(payload.get("samples"), list) else [],
    }
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def source_split_sample_from_backtest_snapshot(
    snapshot: Mapping[str, Any],
    *,
    generated_at_utc: str,
) -> dict[str, Any] | None:
    icao = str(snapshot.get("icao") or "").strip().upper()
    if not icao:
        return None
    source_qc = snapshot.get("source_qc")
    observed = snapshot.get("observed")
    if not isinstance(source_qc, Mapping) or not isinstance(observed, Mapping):
        return None
    actual_bucket = safe_float(
        observed.get("market_reference_bucket")
        or observed.get("temperature_truth_bucket")
        or observed.get("temperature_truth_max")
        or observed.get("market_reference_max")
    )
    if actual_bucket is None:
        return None
    detail = {
        "local_date": snapshot.get("local_date"),
        "metar_observation_key": source_qc.get("metar_observation_key"),
        "wu_observation_key": source_qc.get("wu_observation_key"),
        "pws_observation_key": source_qc.get("pws_observation_key"),
        "metar_observed_temp_c": observed_temp_from_key(source_qc.get("metar_observation_key")),
        "wu_observed_temp_c": observed_temp_from_key(source_qc.get("wu_observation_key")),
        "pws_observed_temp_c": observed_temp_from_key(source_qc.get("pws_observation_key")),
        "day_max_c": safe_float(observed.get("market_reference_max") or observed.get("temperature_truth_max")),
        "actual_bucket": actual_bucket,
        "actual_bucket_unit": "C",
        "source_consistency_score": safe_float(source_qc.get("source_consistency_score")),
        "observation_trust_score": safe_float(source_qc.get("observation_trust_score")),
        "wu_metar_delta_c": safe_float(source_qc.get("wu_metar_delta")),
        "pws_metar_delta_c": safe_float(source_qc.get("pws_metar_delta")),
    }
    source_count = sum(
        1
        for key in ("metar_observed_temp_c", "wu_observed_temp_c", "pws_observed_temp_c")
        if detail.get(key) is not None
    )
    if source_count < 2:
        return None
    detail.update(observed_source_split_detail(detail))
    sample = observed_source_split_sample(icao=icao, detail=detail, generated_at_utc=generated_at_utc)
    if sample:
        sample["sample_origin"] = "historical_backtest_snapshot"
        sample["snapshot_timestamp_utc"] = snapshot.get("timestamp_utc")
    return sample


def add_source_split_backfill_samples(
    *,
    journal_payload: dict[str, Any],
    snapshot_dir: Path | None,
    candidate_icaos: set[str],
    generated_at_utc: str,
    max_files: int = SOURCE_SPLIT_BACKFILL_MAX_FILES,
) -> int:
    if snapshot_dir is None or not snapshot_dir.exists():
        return 0
    existing_counts: Counter[str] = Counter(
        str(sample.get("icao") or "").upper()
        for sample in journal_payload.get("samples", [])
        if isinstance(sample, Mapping) and sample.get("icao")
    )
    pending_icaos = {icao for icao in candidate_icaos if existing_counts[icao] < 3} if candidate_icaos else set()
    if candidate_icaos and not pending_icaos:
        return 0
    added = 0
    snapshot_paths = sorted(snapshot_dir.glob("*.jsonl"))
    if max_files > 0:
        snapshot_paths = snapshot_paths[-max_files:]
    for path in snapshot_paths:
        try:
            handle = path.open("rb" if candidate_icaos else "r", encoding=None if candidate_icaos else "utf-8")
        except OSError:
            continue
        with handle:
            if candidate_icaos:
                try:
                    mapped = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
                except (OSError, ValueError):
                    continue
                with mapped:
                    icao_pattern = re.compile(
                        rb'"icao"\s*:\s*"('
                        + b"|".join(re.escape(icao.encode("utf-8")) for icao in sorted(pending_icaos))
                        + rb')"'
                    )
                    for match in icao_pattern.finditer(mapped):
                        matched_icao = match.group(1).decode("utf-8").upper()
                        if matched_icao not in pending_icaos:
                            continue
                        offset = match.start()
                        line_start = mapped.rfind(b"\n", 0, offset) + 1
                        line_end = mapped.find(b"\n", offset)
                        if line_end < 0:
                            line_end = len(mapped)
                        try:
                            snapshot = json.loads(mapped[line_start:line_end].decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            continue
                        if not isinstance(snapshot, Mapping):
                            continue
                        icao = str(snapshot.get("icao") or "").strip().upper()
                        if icao not in pending_icaos or icao != matched_icao:
                            continue
                        sample = source_split_sample_from_backtest_snapshot(
                            snapshot,
                            generated_at_utc=generated_at_utc,
                        )
                        if add_source_split_sample(journal_payload, sample):
                            added += 1
                            existing_counts[icao] += 1
                            if existing_counts[icao] >= 3:
                                pending_icaos.remove(icao)
                                if not pending_icaos:
                                    return added
                continue
            for line in handle:
                try:
                    snapshot = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(snapshot, Mapping):
                    continue
                icao = str(snapshot.get("icao") or "").strip().upper()
                if candidate_icaos and icao not in pending_icaos:
                    continue
                sample = source_split_sample_from_backtest_snapshot(snapshot, generated_at_utc=generated_at_utc)
                if add_source_split_sample(journal_payload, sample):
                    added += 1
                    existing_counts[icao] += 1
                    if existing_counts[icao] >= 3 and icao in pending_icaos:
                        pending_icaos.remove(icao)
                        if not pending_icaos:
                            return added
    return added


def nowcast_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    issues = {str(item).lower() for item in detail.get("issues") or []}
    current_flags = {str(item).lower() for item in detail.get("current_response_source_flags") or []} or flags
    current_issues = {str(item).lower() for item in detail.get("current_response_issues") or []} or issues
    thermal = {str(item).lower() for item in detail.get("thermal_issues") or []}
    preview_reason = str(detail.get("preview_blocking_reason") or "").lower()
    preview_gates = str(detail.get("preview_blocking_gates") or "").lower()
    metar_age = safe_float(detail.get("metar_age_min"))
    fastest_age = safe_float(detail.get("freshest_age_min"))
    wu_delta = safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = safe_float(detail.get("pws_metar_delta_c"))
    consistency = safe_float(detail.get("source_consistency_score"))
    pws_support = safe_float(detail.get("pws_support_rate"))
    pws_divergence = safe_float(detail.get("pws_metar_divergence_rate"))
    nearby_support = safe_float(detail.get("nearby_support_rate"))
    fastest_source = str(detail.get("fastest_source") or "").lower()
    stale_or_weak_support = (
        "nearby_all_stale" in current_flags
        or "stale_metar" in current_flags
        or "weak_source_grade_d_obs_support_advisory" in current_issues
    )
    fresh_backup_support_over_stale_primary = (
        fastest_source in {"wu", "pws"}
        and fastest_age is not None
        and fastest_age <= 10
        and metar_age is not None
        and metar_age > 20
        and wu_delta is not None
        and abs(wu_delta) <= 1.0
        and (pws_delta is None or abs(pws_delta) <= 1.5)
        and consistency is not None
        and consistency >= 0.85
        and (pws_divergence is None or pws_divergence <= 0.25)
        and (nearby_support is None or nearby_support >= 0.75)
    )
    coherent_observed_support = (
        (not stale_or_weak_support or fresh_backup_support_over_stale_primary)
        and fastest_age is not None
        and fastest_age <= 10
        and wu_delta is not None
        and (abs(wu_delta) <= 0.5 or fresh_backup_support_over_stale_primary)
        and (pws_delta is None or abs(pws_delta) <= 1.5)
        and consistency is not None
        and consistency >= 0.85
        and (pws_support is None or pws_support >= 0.75)
        and (pws_divergence is None or pws_divergence <= 0.25)
        and (nearby_support is None or nearby_support >= 0.75)
    )
    tags: list[str] = []
    if "forecast_conflict" in thermal:
        tags.append("forecast_conflict")
    if "base_config_error" in preview_gates or "base/config/data contract" in preview_reason:
        tags.append("base_config_error")
    if "nightly policy rows are missing" in preview_reason:
        tags.append("missing_nightly_policy_rows")
    if "shadow-only mode" in preview_reason:
        tags.append("shadow_only_policy")
    if fresh_backup_support_over_stale_primary:
        tags.append("fresh_backup_support_over_stale_primary")
    if coherent_observed_support:
        tags.append("coherent_observed_support")
    if not coherent_observed_support and (stale_or_weak_support or (metar_age is not None and metar_age > 30)):
        tags.append("stale_observed_support")
    if "weak_source_grade_d_obs_support_advisory" in current_issues:
        tags.append("weak_observed_support")
    if not coherent_observed_support and fastest_source == "wu" and (metar_age is not None and metar_age > 20):
        tags.append("wu_leads_stale_metar")
    if not tags:
        tags.append("nowcast_observed_disagreement")

    if "base_config_error" in tags:
        repair_class = "repair_base_config_before_nowcast_promotion"
        next_step = "repair city base/config/data contract before judging nowcast against observed trace"
    elif "missing_nightly_policy_rows" in tags:
        repair_class = "repair_policy_rows_before_nowcast_promotion"
        next_step = "restore nightly policy rows, then compare nowcast against fresh observed heating path"
    elif "shadow_only_policy" in tags:
        repair_class = "shadow_policy_nowcast_review"
        next_step = "keep shadow-only until nowcast/observed disagreement is replayed through current policy"
    elif "coherent_observed_support" in tags:
        repair_class = "direct_nowcast_vs_observed_replay"
        if "fresh_backup_support_over_stale_primary" in tags:
            next_step = "compare nowcast against fresh WU/PWS observed trace while keeping stale primary deweighted for this local window"
        else:
            next_step = "compare nowcast against coherent WU/METAR/PWS observed trace for this local window"
    elif "stale_observed_support" in tags or "weak_observed_support" in tags or "wu_leads_stale_metar" in tags:
        repair_class = "repair_observed_support_before_nowcast_judgment"
        next_step = "refresh observed support and re-score nowcast against temperature trace"
    else:
        repair_class = "direct_nowcast_vs_observed_replay"
        next_step = "compare nowcast, METAR/WU, and observed temperature trace for this local window"

    return {
        "nowcast_repair_class": repair_class,
        "nowcast_repair_tags": tags,
        "next_nowcast_repair_step": next_step,
    }


def post_peak_closeout_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    """Explain which post-peak closeout evidence is missing.

    This is operator diagnostics only. It separates a clean closeout wait from a
    source/daymax gap without changing promotion, Telegram, or paper policy.
    """
    split_decision = str(detail.get("observed_source_split_decision") or "")
    split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    exact_sources = {str(item) for item in detail.get("observed_source_exact_match_sources") or []}
    metar_age = safe_float(detail.get("metar_age_min"))
    fastest_age = safe_float(detail.get("freshest_age_min"))
    nearby_support = safe_float(detail.get("nearby_support_rate"))
    day_state = str(detail.get("day_state") or "").lower()
    phase = str(detail.get("temperature_phase") or "").lower()

    tags: list[str] = []
    if split_decision == "observed_sources_coherent_but_miss_truth":
        tags.append("observed_sources_lag_daymax")
    if exact_sources or {"metar_matches_actual_bucket", "wu_matches_actual_bucket", "pws_matches_actual_bucket"} & split_tags:
        tags.append("observed_sources_match_closeout_bucket")
    if {"metar_matches_daymax", "wu_matches_daymax", "pws_matches_daymax"} & split_tags:
        tags.append("observed_sources_match_daymax")
    if metar_age is not None and metar_age > 20:
        tags.append("primary_metar_stale_for_closeout")
    if fastest_age is not None and fastest_age <= 10:
        tags.append("fresh_observed_support")
    if nearby_support is not None and nearby_support < 0.7:
        tags.append("weak_nearby_support")
    if day_state in {"peak_locked", "neutral"} or phase == "past_peak":
        tags.append("post_peak_regime")

    if "observed_sources_lag_daymax" in tags:
        repair_class = "observed_trace_lags_daymax_closeout"
        next_step = "replay observed trace against official daymax/actual bucket before treating post-peak edge as clean"
    elif {"observed_sources_match_closeout_bucket", "observed_sources_match_daymax"} <= set(tags):
        repair_class = "clean_observed_closeout_wait"
        next_step = "wait for current official closeout; no source repair before closeout result"
    elif "weak_nearby_support" in tags or "primary_metar_stale_for_closeout" in tags:
        repair_class = "refresh_support_before_post_peak_closeout"
        next_step = "refresh observed/nearby support, then replay post-peak forecast against closeout bucket"
    else:
        repair_class = "post_peak_closeout_replay"
        next_step = "replay post-peak forecast against official observed bucket before promotion review"

    return {
        "post_peak_closeout_repair_class": repair_class,
        "post_peak_closeout_repair_tags": tags or ["post_peak_closeout_replay"],
        "next_post_peak_closeout_repair_step": next_step,
    }


def taf_conflict_repair_detail(detail: Mapping[str, Any]) -> dict[str, Any]:
    """Explain whether TAF conflict is a source issue, regime wait, or closeout lag."""
    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    issues = {str(item).lower() for item in detail.get("issues") or []}
    split_decision = str(detail.get("observed_source_split_decision") or "")
    split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    trust = safe_float(detail.get("observation_trust_score"))
    consistency = safe_float(detail.get("source_consistency_score"))
    metar_age = safe_float(detail.get("metar_age_min"))
    fastest_age = safe_float(detail.get("freshest_age_min"))
    day_max_time = str(detail.get("day_max_time_local") or "")
    day_state = str(detail.get("day_state") or "").lower()
    phase = str(detail.get("temperature_phase") or "").lower()

    tags: list[str] = []
    if detail.get("actual_bucket") in (None, "") or detail.get("actual_bucket_scanned") is False:
        tags.append("missing_actual_bucket")
    if "closeout_mode" in flags or "forecast_above_daymax_after_peak" in flags:
        tags.append("post_peak_closeout_context")
    if split_decision == "observed_sources_coherent_but_miss_truth":
        tags.append("observed_sources_lag_daymax")
    if "low_observation_trust" in split_tags or (trust is not None and trust < 0.5):
        tags.append("low_observation_trust")
    if consistency is not None and consistency < 0.6:
        tags.append("low_source_consistency")
    if metar_age is not None and metar_age > 20:
        tags.append("primary_metar_stale")
    if fastest_age is not None and fastest_age <= 10:
        tags.append("fresh_backup_or_observed_support")
    if day_max_time.startswith(("00:", "01:", "02:")) or phase in {"pre_sunrise", "morning_build"}:
        tags.append("early_or_nocturnal_regime")
    if day_state in {"peak_locked", "neutral"} or phase == "past_peak":
        tags.append("post_peak_regime")
    if "weak_source_grade_d_obs_support_advisory" in issues:
        tags.append("weak_source_grade_d_support")

    tag_set = set(tags)
    if "missing_actual_bucket" in tag_set:
        repair_class = "wait_actual_bucket_before_taf_reconcile"
        next_step = "wait for usable actual bucket, then reconcile TAF against observed heating path"
    elif {"post_peak_closeout_context", "observed_sources_lag_daymax"} <= tag_set:
        repair_class = "taf_post_peak_daymax_lag_replay"
        next_step = "replay TAF/observed path against post-peak daymax closeout before promotion review"
    elif {"early_or_nocturnal_regime", "low_observation_trust"} <= tag_set:
        repair_class = "taf_low_trust_regime_replay"
        next_step = "wait for stronger daytime observed trust, then reconcile TAF vs heating path"
    elif "primary_metar_stale" in tag_set and "fresh_backup_or_observed_support" in tag_set:
        repair_class = "taf_reconcile_with_stale_primary_deweighted"
        next_step = "compare TAF against fresh WU/PWS support while keeping stale METAR deweighted"
    elif "low_observation_trust" in tag_set or "low_source_consistency" in tag_set:
        repair_class = "refresh_observed_support_before_taf_reconcile"
        next_step = "refresh observed support, then reconcile TAF against active bucket path"
    else:
        repair_class = "taf_vs_observed_reconcile"
        next_step = "reconcile TAF forecast context against observed heating path and active bucket"

    return {
        "taf_conflict_repair_class": repair_class,
        "taf_conflict_repair_tags": tags or ["taf_vs_observed_reconcile"],
        "next_taf_conflict_repair_step": next_step,
    }


def preview_policy_detail(detail: Mapping[str, Any]) -> dict[str, str]:
    reason = str(detail.get("preview_blocking_reason") or "").lower()
    gates = str(detail.get("preview_blocking_gates") or "").lower()
    text = f"{gates} {reason}".strip()
    if not text:
        return {
            "preview_policy_class": "no_preview_gate_context",
            "next_preview_policy_step": "no preview policy action; continue source/root-cause drilldown",
        }
    if "base_config_error" in text or "base/config/data contract" in text:
        return {
            "preview_policy_class": "base_config_error",
            "next_preview_policy_step": "repair hourly/daily archive and forecast-error-memory contract before source or strict-review promotion",
        }
    if "nightly policy rows are missing" in text or "policy_missing" in text:
        return {
            "preview_policy_class": "policy_coverage_missing",
            "next_preview_policy_step": "restore policy/maturity coverage before judging this as source-ready",
        }
    if "shadow-only mode" in text or "shadow_only_policy" in text:
        return {
            "preview_policy_class": "shadow_only_policy",
            "next_preview_policy_step": "keep shadow-only until current policy/evidence allows strict-review promotion",
        }
    if "forward snapshot" in text or "forward_collection_required" in text:
        return {
            "preview_policy_class": "forward_collection_required",
            "next_preview_policy_step": "collect required forward snapshot days before promotion review",
        }
    if "closeout review" in text or "closeout_review_required" in text:
        return {
            "preview_policy_class": "closeout_review_required",
            "next_preview_policy_step": "finish settlement/source closeout review before promotion",
        }
    if "support-only" in text or "support_only_policy" in text:
        return {
            "preview_policy_class": "support_only_policy",
            "next_preview_policy_step": "keep as supporting context; do not promote as trading base",
        }
    if "weak edge" in text or "weak_edge_review_required" in text:
        return {
            "preview_policy_class": "weak_edge_review_required",
            "next_preview_policy_step": "collect stronger closed evidence before strict-review promotion",
        }
    if "promotion review" in text or "promotion_review_required" in text:
        return {
            "preview_policy_class": "promotion_review_required",
            "next_preview_policy_step": "manual promotion review is needed before preview readiness",
        }
    if "no yes/no action signal" in text or "no_current_action_signal" in text:
        return {
            "preview_policy_class": "no_current_action_signal",
            "next_preview_policy_step": "wait for a current actionable YES/NO signal; do not repair source first",
        }
    return {
        "preview_policy_class": "other_preview_policy_block",
        "next_preview_policy_step": "inspect preview gate row before source or Telegram promotion",
    }


def policy_artifact_detail(
    *,
    icao: str,
    positioning_icaos: set[str],
    city_status_icaos: set[str],
    readiness_rows: list[Mapping[str, Any]],
    maturity_icaos: set[str],
) -> dict[str, Any]:
    gaps: list[str] = []
    if icao not in positioning_icaos:
        gaps.append("current_positioning_matrix")
    if icao not in city_status_icaos:
        gaps.append("city_status_matrix")
    if not readiness_rows:
        gaps.append("confidence_activation_readiness")
    if icao not in maturity_icaos:
        gaps.append("city_promotion_or_maturity")
    return {
        "policy_artifact_state": "policy_artifacts_complete" if not gaps else "policy_artifact_gap",
        "policy_artifact_gaps": gaps,
    }


def latest_local_date_key(row: Mapping[str, Any]) -> str:
    return str(row.get("local_date") or "")


def replay_evidence_detail(payload: Mapping[str, Any], icao: str) -> dict[str, Any]:
    replay_rows = [
        row
        for row in rows(payload)
        if str(row.get("icao") or "").strip().upper() == icao
    ]
    if not replay_rows:
        return {
            "replay_evidence_state": "missing_replay_evidence",
            "replay_promotion_hint": "run_intraday_replay_before_source_promotion",
        }

    replay_rows.sort(key=latest_local_date_key)
    pending_verdicts = {None, "", "no_truth_overlay", "pending_truth"}
    closed_rows = [
        row
        for row in replay_rows
        if (
            row.get("truth_audit_verdict") not in pending_verdicts
            and row.get("truth_bucket") not in (None, "")
        )
        or safe_float(row.get("bucket_error")) is not None
    ]
    truth_hit_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") in {"exact_hit", "runner_up_hit"}
        or safe_float(row.get("bucket_error")) == 0
    ]
    exact_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") == "exact_hit"
        or safe_float(row.get("bucket_error")) == 0
    ]
    miss_rows = [
        row
        for row in closed_rows
        if str(row.get("truth_audit_verdict") or "") in {"neighbor_miss", "wrong_bucket"}
    ]
    current = replay_rows[-1]
    current_truth_pending = current.get("truth_audit_verdict") in pending_verdicts and current.get("truth_bucket") in (None, "")
    if current_truth_pending:
        state = "current_truth_pending"
        hint = "current_truth_pending_keep_tg_suppressed"
    elif miss_rows:
        state = "replay_has_recent_miss"
        hint = "repair_replay_miss_before_source_promotion"
    elif closed_rows and len(closed_rows) == len(exact_rows):
        state = "closed_replay_clean"
        hint = "clean_history_but_keep_current_source_gate"
    elif truth_hit_rows:
        state = "closed_replay_partly_supportive"
        hint = "use_as_supporting_evidence_only"
    else:
        state = "replay_bootstrap_only"
        hint = "collect_more_closed_replay_rows"

    return {
        "replay_evidence_state": state,
        "replay_series_rows": len(replay_rows),
        "replay_closed_rows": len(closed_rows),
        "replay_truth_hit_rows": len(truth_hit_rows),
        "replay_exact_rows": len(exact_rows),
        "replay_miss_rows": len(miss_rows),
        "replay_closed_dates": [row.get("local_date") for row in closed_rows[-8:]],
        "replay_current_local_date": current.get("local_date"),
        "replay_current_status": current.get("replay_status"),
        "replay_current_timing_class": current.get("latest_timing_class"),
        "replay_current_head_visibility": current.get("head_visibility_answer"),
        "replay_current_truth_verdict": current.get("truth_audit_verdict"),
        "replay_current_truth_bucket": current.get("truth_bucket"),
        "replay_current_bucket_error": current.get("bucket_error"),
        "replay_current_primary_path": current.get("primary_path"),
        "replay_current_heating_path": current.get("heating_path"),
        "replay_current_latest_primary_bucket": current.get("latest_primary_bucket"),
        "replay_current_next_action": current.get("next_replay_action"),
        "replay_promotion_hint": hint,
    }


def replay_operator_detail(
    *,
    replay_detail: Mapping[str, Any],
    exposure_detail: Mapping[str, Any],
    hard_source: bool,
) -> dict[str, str]:
    if hard_source and exposure_detail.get("active_lane_exposure"):
        return {
            "replay_operator_state": "active_source_blocker_fix_now",
            "replay_operator_action": "repair source conflict before any strict/TG promotion",
        }
    if hard_source:
        return {
            "replay_operator_state": "source_repair_waiting_for_timing_or_evidence",
            "replay_operator_action": "keep suppressed; collect timing/evidence before promotion review",
        }
    state = str(replay_detail.get("replay_evidence_state") or "")
    lane_state = str(exposure_detail.get("current_lane_exposure_state") or "")
    if not state:
        return {
            "replay_operator_state": "no_replay_required",
            "replay_operator_action": "no replay action required for current source row",
        }
    if state == "missing_replay_evidence":
        return {
            "replay_operator_state": "run_intraday_replay",
            "replay_operator_action": "generate intraday replay before promotion review",
        }
    if state == "current_truth_pending":
        if lane_state in {"strict_blocked_by_timing", "strict_blocked_by_gate_or_policy"}:
            return {
                "replay_operator_state": "wait_current_truth_and_timing",
                "replay_operator_action": "wait for current truth and next valid local entry window",
            }
        return {
            "replay_operator_state": "wait_current_truth",
            "replay_operator_action": "wait for current truth closeout before changing promotion status",
        }
    if state == "replay_has_recent_miss":
        return {
            "replay_operator_state": "repair_replay_miss",
            "replay_operator_action": "inspect replay miss before promotion or source trust upgrade",
        }
    closed_rows = int(replay_detail.get("replay_closed_rows") or 0)
    if state == "closed_replay_clean" and closed_rows >= 10:
        return {
            "replay_operator_state": "replay_clean_review_ready",
            "replay_operator_action": "review clean replay sample; keep TG strict until full gate is clean",
        }
    if state == "closed_replay_clean":
        return {
            "replay_operator_state": "closed_bootstrap_only",
            "replay_operator_action": "clean but small replay sample; collect more closed rows",
        }
    return {
        "replay_operator_state": "collect_more_closed_replay",
        "replay_operator_action": "collect more closed replay rows before promotion review",
    }


def settlement_status_for_icao(settlement_payload: Mapping[str, Any], icao: str) -> tuple[str, list[str]]:
    relevant = [row for row in rows(settlement_payload) if str(row.get("icao") or "").upper() == icao]
    if not relevant:
        return "missing_settlement_audit", []
    statuses = Counter(str(row.get("source_match_status") or "unknown") for row in relevant)
    issues = sorted({issue for row in relevant for issue in listify(row.get("issues"))})
    if statuses.get("mismatch"):
        return "settlement_mismatch", issues
    if statuses.get("event_missing"):
        return "settlement_event_missing", issues
    if statuses.get("needs_manual_review"):
        return "settlement_needs_review", issues
    if statuses.get("match") == len(relevant):
        return "settlement_match", issues
    return "settlement_mixed", issues


def root_cause(
    *,
    source_row: Mapping[str, Any],
    response_row: Mapping[str, Any],
    conflict_row: Mapping[str, Any],
    source_truth_row: Mapping[str, Any],
    settlement_status: str,
    settlement_issues: list[str],
    source_registry_row: Mapping[str, Any] | None = None,
) -> tuple[str, str]:
    evidence_tokens = (
        listify(source_row.get("issues"))
        + listify(source_row.get("source_flags"))
        + listify(response_row.get("issues"))
        + listify(response_row.get("source_flags"))
        + listify(conflict_row.get("issues"))
        + listify(conflict_row.get("source_flags"))
        + settlement_issues
    )
    token_set = {str(token).strip().lower() for token in evidence_tokens if str(token).strip()}
    text = "|".join(sorted(token_set)).lower()
    conflict_class = str(source_row.get("source_conflict_class") or conflict_row.get("conflict_class") or "").lower()
    age = safe_float(source_row.get("freshest_age_min") or response_row.get("fastest_obs_age_min") or response_row.get("metar_age_min"))
    day_max_time = str(response_row.get("day_max_time_local") or "")
    thermal_movement = str(response_row.get("thermal_movement") or "").lower()
    temperature_phase = str(response_row.get("temperature_phase") or "").lower()
    day_state = str(response_row.get("day_state") or "").lower()
    nocturnal_daymax_context = (
        day_max_time.startswith(("00:", "01:", "02:"))
        and temperature_phase in {"morning_build", "pre_sunrise", "building"}
        and day_state in {"building", "pre_sunrise", "preheat", "accelerating", "stalling"}
        and thermal_movement == "post_peak_or_stalling"
        and response_row.get("actual_bucket") not in (None, "")
        and response_row.get("actual_bucket_scanned") is not False
    )
    if settlement_status in {"settlement_mismatch", "settlement_event_missing"}:
        return settlement_status, "verify official market source before candidate promotion"
    if "actual_bucket_pending_intraday" in text or "weak_source_grade_d_intraday_pending" in text:
        return "intraday_pending_bucket", "wait for first usable intraday bucket before source promotion"
    if (
        nocturnal_daymax_context
        and "taf_conflict" in text
        and "nowcast_conflict" in text
    ):
        return (
            "nocturnal_daymax_taf_nowcast_conflict",
            "replay daytime heating against overnight daymax before source promotion",
        )
    if "taf_conflict" in text and ("wu_metar_divergence" in text or "pws_metar_divergence" in text):
        return (
            "taf_observed_source_divergence",
            "resolve TAF and observed-source divergence against active bucket truth before promotion",
        )
    if "pws_metar_divergence" in text and (
        "consensus_local_hotspot" in text or "consensus_local_bias_detected" in text
    ):
        return (
            "pws_metar_local_hotspot_conflict",
            "resolve PWS/METAR local-hotspot divergence against observed heating path before promotion",
        )
    if "taf_conflict" in text or "taf_conflict_advisory" in text:
        return "taf_conflict", "resolve TAF vs observed heating path before bucket judgment"
    taf_policy = str((source_registry_row or {}).get("taf_context_policy") or "").lower()
    if "taf_missing" in text and taf_policy in {"support_only_optional", "settlement_source_bypass"}:
        return (
            "taf_context_bypass_recorded",
            "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
        )
    if "taf_missing" in text:
        return "taf_missing", "restore or confirm missing TAF context before strong candidate promotion"
    if "late_context_conflict_advisory" in text or conflict_class == "late_context_conflict_watch":
        return "late_context_conflict", "wait for fresh in-window context or repair stale observed support before promotion"
    observed_divergence_tokens = {
        "wu_metar_divergence",
        "pws_metar_divergence",
        "wu_metar_soft_divergence",
        "pws_metar_soft_divergence",
    }
    if observed_divergence_tokens & token_set and "nowcast_conflict" not in text and "nowcast_conflict_advisory" not in text:
        return (
            "observed_source_preference_conflict",
            "review durable observed-source preference and keep Telegram suppressed until full strict gate is clean",
        )
    if "nowcast_conflict_advisory" in text or conflict_class == "advisory_nowcast_conflict":
        return "nowcast_conflict", "resolve nowcast vs observed heating path before Telegram readiness"
    if "nowcast_conflict" in text:
        return "nowcast_conflict", "resolve nowcast vs observed heating path before Telegram readiness"
    if "forecast_above_daymax_after_peak" in text and "closeout_mode" in text:
        return (
            "post_peak_forecast_above_daymax_conflict",
            "reconcile post-peak forecast-above-daymax conflict before strict-review promotion",
        )
    if conflict_class == "hard_source_conflict" or "source_conflict" in text or "nowcast_conflict" in text:
        return "source_conflict", "repair or clear source conflict before Telegram readiness"
    parser_tokens = {
        "parser_issue",
        "parser_error",
        "parse_error",
        "schema_parse_error",
        "malformed",
        "malformed_row",
        "malformed_payload",
    }
    if parser_tokens & token_set or any(
        token.startswith(("parser_", "parse_error", "malformed_")) for token in token_set
    ):
        return "parser_issue", "repair parser/schema normalization and rerun source audit"
    if "fallback" in text:
        return "fallback_dependency", "measure fallback frequency and keep source conditional"
    stale_tokens = {
        "actual_stream_stale",
        "city_qc_stale_over_90m",
        "forecast_stale",
        "obs_signal_stale_over_45m",
        "runtime_snapshot_stale",
        "stale_metar",
    }
    if stale_tokens & token_set or (age is not None and age > 90):
        return "stale_observation", "restore freshness or keep city suppressed"
    if int(source_truth_row.get("scored_rows") or 0) <= 0:
        return "no_source_truth_sample", "collect live verification sample before trust upgrade"
    return "low_reliability_or_bootstrap", "keep conditional until source truth sample grows"


def source_detail(
    *,
    source_row: Mapping[str, Any],
    response_row: Mapping[str, Any],
    conflict_row: Mapping[str, Any],
    root_cause_name: str,
    tg_row: Mapping[str, Any],
    source_registry_row: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source_flags = sorted(
        set(
            listify(source_row.get("source_flags"))
            + listify(response_row.get("source_flags"))
            + listify(conflict_row.get("source_flags"))
        )
    )
    issues = sorted(
        set(
            listify(source_row.get("issues"))
            + listify(response_row.get("issues"))
            + listify(conflict_row.get("issues"))
        )
    )
    fastest_source = str(source_row.get("freshest_source") or response_row.get("fastest_obs_source") or "")
    metar_age = safe_float(source_row.get("metar_age_min") or response_row.get("metar_age_min"))
    wu_age = safe_float(source_row.get("wu_age_min") or response_row.get("wu_age_min"))
    pws_age = safe_float(source_row.get("pws_age_min") or response_row.get("pws_age_min"))
    freshest_age = safe_float(source_row.get("freshest_age_min") or response_row.get("fastest_obs_age_min"))
    detail = {
        "source_flags": source_flags,
        "issues": issues,
        "current_response_source_flags": listify(response_row.get("source_flags")),
        "current_response_issues": listify(response_row.get("issues")),
        "fastest_source": fastest_source or None,
        "freshest_age_min": freshest_age,
        "metar_age_min": metar_age,
        "wu_age_min": wu_age,
        "pws_age_min": pws_age,
        "wu_metar_delta_c": safe_float(response_row.get("wu_metar_delta_c")),
        "pws_metar_delta_c": safe_float(response_row.get("pws_metar_delta_c")),
        "source_consistency_score": safe_float(response_row.get("source_consistency_score")),
        "observation_trust_score": safe_float(response_row.get("observation_trust_score")),
        "pws_support_rate": safe_float(response_row.get("pws_support_rate")),
        "pws_metar_divergence_rate": safe_float(response_row.get("pws_metar_divergence_rate")),
        "nearby_support_rate": safe_float(response_row.get("nearby_support_rate")),
        "source_reliability_score": safe_float(response_row.get("source_reliability_score")),
        "source_reliability_sample_size": response_row.get("source_reliability_sample_size"),
        "local_date": response_row.get("local_date"),
        "metar_observation_key": response_row.get("metar_observation_key"),
        "wu_observation_key": response_row.get("wu_observation_key"),
        "pws_observation_key": response_row.get("pws_observation_key"),
        "metar_observed_temp_c": observed_temp_from_key(response_row.get("metar_observation_key"))
        if observed_temp_from_key(response_row.get("metar_observation_key")) is not None
        else safe_float(response_row.get("metar_observed_temp_c")),
        "wu_observed_temp_c": observed_temp_from_key(response_row.get("wu_observation_key"))
        if observed_temp_from_key(response_row.get("wu_observation_key")) is not None
        else safe_float(response_row.get("wu_observed_temp_c")),
        "pws_observed_temp_c": observed_temp_from_key(response_row.get("pws_observation_key"))
        if observed_temp_from_key(response_row.get("pws_observation_key")) is not None
        else safe_float(response_row.get("pws_observed_temp_c")),
        "day_max_c": safe_float(response_row.get("day_max_c")),
        "runtime_cycle_status": response_row.get("runtime_cycle_status"),
        "runtime_updated_this_cycle": response_row.get("runtime_updated_this_cycle"),
        "preview_verdict": response_row.get("preview_verdict") or conflict_row.get("preview_verdict"),
        "preview_blocking_gates": response_row.get("preview_blocking_gates") or conflict_row.get("preview_blocking_gates"),
        "preview_blocking_reason": response_row.get("preview_blocking_reason") or conflict_row.get("preview_blocking_reason"),
        "thermal_issues": listify(response_row.get("thermal_issues")),
        "day_max_time_local": response_row.get("day_max_time_local"),
        "day_state": response_row.get("day_state"),
        "temperature_phase": response_row.get("temperature_phase"),
        "thermal_movement": response_row.get("thermal_movement"),
        "actual_bucket_unit": response_row.get("unit") or response_row.get("market_unit"),
        "actual_bucket": response_row.get("actual_bucket"),
        "actual_bucket_scanned": response_row.get("actual_bucket_scanned"),
        "tg_row_state": tg_row.get("row_state"),
        "source_role": (source_registry_row or {}).get("source_role"),
        "taf_context_policy": (source_registry_row or {}).get("taf_context_policy"),
        "settlement_reference_source": (source_registry_row or {}).get("settlement_reference_source"),
        "support_hourly_icao": (source_registry_row or {}).get("support_hourly_icao"),
    }
    detail.update(observed_source_split_detail(detail))
    detail.update(preview_policy_detail(detail))
    if root_cause_name == "taf_context_bypass_recorded":
        detail["data_gap_type"] = "taf_context_bypass_recorded"
        detail["promotion_safety_state"] = "blocked_until_bypass_is_validated_by_forward_evidence"
        detail["unblock_conditions"] = [
            "city registry explicitly marks TAF as support-only optional for this settlement source",
            "settlement source remains HKO daily extract, not the airport support source",
            "forward source/truth samples prove airport support divergence is not driving bucket judgment",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "taf_missing":
        detail["data_gap_type"] = "taf_context_missing"
        detail["promotion_safety_state"] = "blocked_until_taf_context_or_multisource_bypass"
        detail["unblock_conditions"] = [
            "TAF context restored or explicitly marked unavailable for this city",
            "observed source remains fresh during local entry window",
            "at least one supporting observed source is fresh or missing-TAF bypass is explicitly allowed",
            "nowcast conflict is absent or explained by observed heating path",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "intraday_pending_bucket":
        detail["data_gap_type"] = "actual_bucket_pending_intraday"
        detail["promotion_safety_state"] = "waiting_for_first_usable_intraday_bucket"
        detail["unblock_conditions"] = [
            "first usable intraday actual bucket is visible",
            "observed source remains fresh during local entry window",
            "missing TAF remains support-only or is restored",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "nowcast_conflict":
        detail.update(nowcast_repair_detail(detail))
        detail["data_gap_type"] = "nowcast_vs_observed_conflict"
        detail["promotion_safety_state"] = "blocked_until_nowcast_matches_observed_heating"
        detail["unblock_conditions"] = [
            "nowcast agrees with observed heating path or is downgraded as noisy",
            "temperature trace is present and fresh enough for bucket judgment",
            "primary/supporting observed sources agree on the active bucket",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "pws_metar_local_hotspot_conflict":
        detail["data_gap_type"] = "pws_metar_local_hotspot_divergence"
        detail["promotion_safety_state"] = "blocked_until_local_hotspot_source_split_resolved"
        detail["unblock_conditions"] = [
            "PWS and METAR agree on the active bucket or the local hotspot source is explicitly deweighted",
            "observed heating path supports the chosen bucket without runner-up ambiguity",
            "temperature trace is present and fresh enough for bucket judgment",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "post_peak_forecast_above_daymax_conflict":
        detail.update(post_peak_closeout_repair_detail(detail))
        detail["data_gap_type"] = "post_peak_forecast_vs_observed_daymax_conflict"
        detail["promotion_safety_state"] = "blocked_until_post_peak_forecast_conflict_resolved"
        detail["unblock_conditions"] = [
            "post-peak forecast-above-daymax conflict is replayed against official observed bucket",
            "stale support source is refreshed or explicitly marked support-only",
            "settlement/source closeout review is complete for the city",
            "candidate has real market price, not defaulted price",
            "Telegram gate is strict-paper clean with fresh timing",
        ]
    elif root_cause_name == "late_context_conflict":
        detail["data_gap_type"] = "late_context_or_stale_observed_support"
        detail["promotion_safety_state"] = "blocked_until_fresh_entry_window_context"
        detail["unblock_conditions"] = [
            "city is inside local entry window rather than post-peak/closeout context",
            "observed source freshness is acceptable for bucket judgment",
            "temperature trace is present when the city needs heating-path validation",
            "nowcast conflict advisory is absent or downgraded by fresh observed support",
            "candidate has real market price, not defaulted price",
        ]
    elif root_cause_name == "taf_conflict":
        detail.update(taf_conflict_repair_detail(detail))
        detail["data_gap_type"] = "taf_vs_observed_conflict"
        detail["promotion_safety_state"] = "blocked_until_taf_conflict_resolved"
        detail["unblock_conditions"] = [
            "TAF conflict is reconciled against observed heating path",
            "supporting observed sources agree with the chosen bucket",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "observed_source_preference_conflict":
        detail["data_gap_type"] = "observed_source_preference_conflict"
        detail["promotion_safety_state"] = "blocked_until_operator_source_preference_review"
        detail["unblock_conditions"] = [
            "durable observed-source samples identify a preferred source or unresolved split",
            "operator accepts/deweights the observed-source preference without changing TG/live gates",
            "current city row has clean source, fresh timing, and real price",
            "Telegram gate remains strict-paper clean before any operator-watch send",
        ]
    elif root_cause_name == "taf_observed_source_divergence":
        detail["data_gap_type"] = "taf_plus_observed_source_divergence"
        detail["promotion_safety_state"] = "blocked_until_taf_and_source_divergence_resolved"
        detail["unblock_conditions"] = [
            "TAF conflict is reconciled against observed heating path",
            "METAR/WU/PWS observed sources agree on active bucket or one source is explicitly deweighted",
            "current active bucket matches replay/closeout truth for this regime",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    elif root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        detail["data_gap_type"] = "nocturnal_daymax_vs_daytime_heating_conflict"
        detail["promotion_safety_state"] = "blocked_until_nocturnal_daymax_replay_resolved"
        detail["unblock_conditions"] = [
            "overnight daymax is replayed against daytime heating path",
            "TAF/nowcast disagreement is explained by local regime or corrected",
            "supporting observed sources agree with the active daytime bucket",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    else:
        detail["data_gap_type"] = root_cause_name
        detail["promotion_safety_state"] = "blocked_until_source_root_cause_resolved"
        detail["unblock_conditions"] = [
            "source root cause is resolved or explicitly downgraded",
            "Telegram gate is strict-paper clean with fresh timing and real price",
        ]
    return detail


def resolution_detail(*, root_cause_name: str, detail: Mapping[str, Any]) -> dict[str, Any]:
    """Classify whether a blocker is data/source repair, timing wait, or replay.

    This is deliberately read-only. It gives the operator a narrower next gate
    without weakening source policy or promotion gates.
    """
    sample_size = safe_float(detail.get("source_reliability_sample_size"), 0.0) or 0.0
    pws_support = safe_float(detail.get("pws_support_rate"))
    pws_divergence = safe_float(detail.get("pws_metar_divergence_rate"))
    pws_delta = safe_float(detail.get("pws_metar_delta_c"))
    nowcast_class = str(detail.get("nowcast_repair_class") or "")
    preview_class = str(detail.get("preview_policy_class") or "")
    observed_split_class = str(detail.get("observed_source_split_class") or "")
    observed_split_tags = {str(item) for item in detail.get("observed_source_split_tags") or []}
    durable_decision = str(detail.get("observed_source_durable_decision") or "")
    durable_preferred_source = str(detail.get("observed_source_durable_preferred_source") or "")
    durable_review_ready = durable_decision in {
        "preferred_source_candidate_review_only",
        "closest_source_candidate_review_only",
    }

    if root_cause_name == "intraday_pending_bucket":
        return {
            "resolution_class": "truth_bucket_wait",
            "next_evidence_gate": "wait_for_first_usable_intraday_bucket_then_rescore",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_conditional_not_tg",
            "minimum_evidence_target": "first usable actual bucket plus fresh timing and real price",
        }
    if root_cause_name == "late_context_conflict":
        return {
            "resolution_class": "timing_wait",
            "next_evidence_gate": "rerun_inside_local_entry_window_with_fresh_observed_support",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_fresh_entry_window_context",
            "minimum_evidence_target": "fresh in-window source row and non-defaulted price",
        }
    if root_cause_name == "taf_missing":
        return {
            "resolution_class": "source_context_missing",
            "next_evidence_gate": "restore_taf_or_record_explicit_multisource_bypass",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_taf_context_or_bypass_is_proven",
            "minimum_evidence_target": "TAF context or documented city-level bypass with fresh observed support",
        }
    if root_cause_name == "taf_context_bypass_recorded":
        return {
            "resolution_class": "source_context_bypass_recorded",
            "next_evidence_gate": "collect_forward_hko_settlement_samples_and_keep_airport_support_deweighted",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_shadow_or_review_only_until_forward_evidence_confirms_bypass",
            "minimum_evidence_target": "documented HKO settlement-source samples showing support-only TAF absence does not distort bucket truth",
        }
    if root_cause_name == "taf_conflict":
        return {
            "resolution_class": "source_context_conflict",
            "next_evidence_gate": "reconcile_taf_vs_observed_heating_path",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_conflict_resolved",
            "minimum_evidence_target": "TAF and observed heating path agree on active bucket",
        }
    if root_cause_name == "observed_source_preference_conflict":
        if durable_review_ready:
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support; review/deweight source policy without TG/live promotion"
                ),
            }
        return {
            "resolution_class": "observed_source_split_replay_required",
            "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_or_suppressed_until_observed_source_split_is_resolved",
            "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review",
        }
    if root_cause_name == "taf_observed_source_divergence":
        return {
            "resolution_class": "multi_source_replay_required",
            "next_evidence_gate": "reconcile_taf_metar_wu_pws_against_active_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_multi_source_divergence_clears",
            "minimum_evidence_target": "TAF, METAR/WU/PWS, and active bucket agree or noisy source is explicitly deweighted by replay",
        }
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        return {
            "resolution_class": "nocturnal_daymax_replay_required",
            "next_evidence_gate": "replay_daytime_heating_vs_overnight_daymax",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_for_tg_until_nocturnal_daymax_replay_clears",
            "minimum_evidence_target": "daytime heating path, TAF/nowcast, and active bucket agree after overnight daymax replay",
        }
    if root_cause_name == "pws_metar_local_hotspot_conflict":
        severe_divergence = (
            (pws_delta is not None and abs(pws_delta) >= 2.0)
            or (pws_divergence is not None and pws_divergence >= 0.5)
        )
        weak_support = pws_support is None or pws_support < 0.5 or sample_size < 10
        if severe_divergence and weak_support:
            return {
                "resolution_class": "source_split_validation_required",
                "next_evidence_gate": "collect_pws_metar_support_sample_or_deweight_local_hotspot_source",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_hard_until_source_split_is_validated",
                "minimum_evidence_target": "at least 10 source-split samples or explicit PWS deweight rule with replay",
            }
        return {
            "resolution_class": "source_split_replay_required",
            "next_evidence_gate": "replay_pws_metar_delta_against_observed_bucket_truth",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_hard_until_replay_clears_bucket_risk",
            "minimum_evidence_target": "source split replay proves PWS or METAR tracks bucket truth",
        }
    if root_cause_name == "nowcast_conflict":
        observed_preferred_source = str(detail.get("observed_source_preferred_source") or "")
        durable_rows_to_resolution = safe_float(detail.get("observed_source_split_durable_rows_to_resolution"), 1.0)
        durable_source_matches_current = (
            bool(durable_preferred_source)
            and bool(observed_preferred_source)
            and durable_preferred_source == observed_preferred_source
            and (durable_rows_to_resolution or 0.0) <= 0
        )
        if durable_review_ready and durable_source_matches_current:
            source_label = durable_preferred_source or "closest observed source"
            return {
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
                "minimum_evidence_target": (
                    f"{source_label} has durable observed-source support and matches the current observed-source split; review source preference without TG/live promotion"
                ),
            }
        if observed_split_class in {
            "primary_metar_cold_backup_supports_daymax",
            "primary_metar_vs_backup_split",
            "backup_sources_disagree",
            "observed_sources_split",
            "observed_sources_coherent_low_trust",
        } or observed_split_tags & {
            "low_observation_trust",
            "low_source_consistency",
            "backup_sources_disagree",
            "primary_metar_cold_vs_backups",
            "primary_metar_warm_vs_backups",
            "primary_metar_split_vs_one_backup",
        }:
            return {
                "resolution_class": "observed_source_split_replay_required",
                "next_evidence_gate": "replay_observed_source_split_against_bucket_truth",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_hard_or_suppressed_until_observed_source_split_is_resolved",
                "minimum_evidence_target": "METAR/WU/PWS split replay chooses or deweights the noisy source before strict/TG review",
            }
        if nowcast_class == "repair_observed_support_before_nowcast_judgment":
            return {
                "resolution_class": "observed_support_refresh_required",
                "next_evidence_gate": "refresh_observed_trace_then_rescore_nowcast",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_conditional_or_suppressed_until_observed_support_is_fresh",
                "minimum_evidence_target": "fresh observed trace plus nowcast agreement or explicit nowcast downgrade",
            }
        if nowcast_class in {"shadow_policy_nowcast_review", "repair_policy_rows_before_nowcast_promotion"} or preview_class in {
            "shadow_only_policy",
            "policy_coverage_missing",
        }:
            return {
                "resolution_class": "policy_or_shadow_wait",
                "next_evidence_gate": "restore_policy_coverage_before_nowcast_promotion",
                "auto_unblock_allowed": False,
                "safe_policy_effect": "keep_shadow_or_review_only",
                "minimum_evidence_target": "policy coverage plus replayed nowcast/observed agreement",
            }
        return {
            "resolution_class": "nowcast_replay_required",
            "next_evidence_gate": "compare_nowcast_metar_wu_observed_trace_for_local_window",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_suppressed_until_nowcast_replay_clears",
            "minimum_evidence_target": "nowcast replay agrees with observed heating path and active bucket",
        }
    if root_cause_name == "post_peak_forecast_above_daymax_conflict":
        return {
            "resolution_class": "post_peak_closeout_replay_required",
            "next_evidence_gate": "replay_post_peak_forecast_against_official_observed_bucket",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_review_only_until_closeout_replay_clears",
            "minimum_evidence_target": "settlement/source closeout proves forecast-above-daymax is safe or downgraded",
        }
    if root_cause_name in {"settlement_mismatch", "settlement_event_missing"}:
        return {
            "resolution_class": "settlement_repair_required",
            "next_evidence_gate": "verify_official_market_settlement_source",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "block_scoring_and_promotion_until_settlement_verified",
            "minimum_evidence_target": "official market truth source is matched city-by-city",
        }
    if durable_review_ready:
        source_label = durable_preferred_source or "closest observed source"
        return {
            "resolution_class": "source_preference_review_ready",
            "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            "auto_unblock_allowed": False,
            "safe_policy_effect": "keep_review_only_until_operator_accepts_source_preference_and_full_strict_gate",
            "minimum_evidence_target": (
                f"{source_label} has durable observed-source support; review/deweight source policy without TG/live promotion"
            ),
        }
    return {
        "resolution_class": "source_truth_sample_required",
        "next_evidence_gate": "collect_more_source_truth_or_reclassify_specific_root_cause",
        "auto_unblock_allowed": False,
        "safe_policy_effect": "keep_conditional_until_sample_grows",
        "minimum_evidence_target": "larger source truth sample with stable hit-rate and no source/P0/P1",
    }


def source_replay_queue(*, root_cause_name: str, resolution_class: str, detail: Mapping[str, Any], hard_source: bool) -> str:
    if hard_source and resolution_class == "source_preference_review_ready":
        return "hard_source_operator_review"
    if hard_source:
        return "hard_source_repair"
    nowcast_class = str(detail.get("nowcast_repair_class") or "")
    if resolution_class == "observed_source_split_replay_required":
        return "observed_source_split_replay"
    if resolution_class == "source_preference_review_ready":
        return "source_preference_review"
    if nowcast_class == "direct_nowcast_vs_observed_replay" or resolution_class == "nowcast_replay_required":
        return "direct_nowcast_replay"
    if nowcast_class == "repair_observed_support_before_nowcast_judgment" or resolution_class == "observed_support_refresh_required":
        return "observed_support_refresh"
    if root_cause_name == "taf_missing" or resolution_class == "source_context_missing":
        return "taf_context_or_bypass"
    if root_cause_name == "taf_context_bypass_recorded" or resolution_class == "source_context_bypass_recorded":
        return "source_truth_sample"
    if root_cause_name == "taf_conflict" or resolution_class == "source_context_conflict":
        return "taf_vs_observed_reconcile"
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict" or resolution_class == "nocturnal_daymax_replay_required":
        return "nocturnal_daymax_replay"
    if root_cause_name == "post_peak_forecast_above_daymax_conflict" or resolution_class == "post_peak_closeout_replay_required":
        return "post_peak_closeout_replay"
    if root_cause_name in {"late_context_conflict", "intraday_pending_bucket"} or resolution_class == "timing_wait":
        return "timing_wait"
    if resolution_class == "source_truth_sample_required":
        return "source_truth_sample"
    if resolution_class == "policy_or_shadow_wait":
        return "policy_or_shadow_wait"
    return "bootstrap_watch"


def source_replay_priority(*, queue: str, hard_source: bool) -> str:
    if hard_source:
        return "P1"
    if queue in {
        "direct_nowcast_replay",
        "observed_source_split_replay",
        "observed_support_refresh",
        "taf_vs_observed_reconcile",
        "taf_context_or_bypass",
        "nocturnal_daymax_replay",
        "post_peak_closeout_replay",
    }:
        return "P2"
    return "watch"


def current_flow_block_detail(
    *,
    root_cause_name: str,
    detail: Mapping[str, Any],
    hard_source: bool,
) -> dict[str, str]:
    if hard_source:
        return {
            "current_flow_block_type": "hard_source_repair",
            "current_flow_interpretation": "data/source repair is an active hard blocker before any strict/TG promotion",
        }
    if root_cause_name in {"late_context_conflict", "intraday_pending_bucket"}:
        return {
            "current_flow_block_type": "timing_or_truth_wait",
            "current_flow_interpretation": "current row is waiting for fresh timing/truth context, not a hard source repair",
        }
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        day_state = str(detail.get("day_state") or "").lower()
        temperature_phase = str(detail.get("temperature_phase") or "").lower()
        if day_state in {"pre_sunrise", "building", "preheat"} or temperature_phase in {"pre_sunrise", "morning_build"}:
            return {
                "current_flow_block_type": "regime_replay_with_timing_context",
                "current_flow_interpretation": "nocturnal daymax needs replay, but current flow should be read as timing/regime context rather than a hard source outage",
            }
        return {
            "current_flow_block_type": "regime_replay_required",
            "current_flow_interpretation": "nocturnal daymax regime replay is required before strict/TG promotion",
        }
    if root_cause_name in {"nowcast_conflict", "taf_conflict", "taf_missing", "taf_observed_source_divergence"}:
        return {
            "current_flow_block_type": "source_context_replay",
            "current_flow_interpretation": "source context must be replayed or restored before strict/TG promotion",
        }
    if root_cause_name == "taf_context_bypass_recorded":
        return {
            "current_flow_block_type": "bootstrap_or_watch",
            "current_flow_interpretation": "TAF absence is documented as support-only optional for this city; keep shadow/watch until forward settlement evidence confirms the bypass",
        }
    if root_cause_name == "post_peak_forecast_above_daymax_conflict":
        return {
            "current_flow_block_type": "closeout_replay",
            "current_flow_interpretation": "post-peak closeout replay is required before promotion",
        }
    return {
        "current_flow_block_type": "bootstrap_or_watch",
        "current_flow_interpretation": "insufficient evidence for promotion; keep in watch/shadow mode",
    }


def hard_source_diagnostic(
    *,
    hard_source: bool,
    root_cause_name: str,
    detail: Mapping[str, Any],
) -> dict[str, Any]:
    if not hard_source:
        return {
            "hard_source_diagnostic_class": None,
            "hard_source_diagnostic_components": [],
            "hard_source_operator_reason": None,
        }

    flags = {str(item).lower() for item in detail.get("source_flags") or []}
    components: list[str] = []
    if "taf_conflict" in flags:
        components.append("taf_conflict")
    if "taf_missing" in flags:
        components.append("taf_missing")
    if "nowcast_conflict" in flags:
        components.append("nowcast_conflict")
    if "wu_metar_divergence" in flags:
        components.append("wu_metar_divergence")
    if "pws_metar_divergence" in flags:
        components.append("pws_metar_divergence")
    if "closeout_mode" in flags:
        components.append("closeout_context")
    if "forecast_above_daymax_after_peak" in flags:
        components.append("forecast_above_observed_daymax")
    if "nearby_all_stale" in flags:
        components.append("stale_nearby_support")

    wu_delta = safe_float(detail.get("wu_metar_delta_c"))
    pws_delta = safe_float(detail.get("pws_metar_delta_c"))
    consistency = safe_float(detail.get("source_consistency_score"))
    trust = safe_float(detail.get("observation_trust_score"))
    if wu_delta is not None and abs(wu_delta) >= 2.0:
        components.append("high_wu_metar_delta")
    if pws_delta is not None and abs(pws_delta) >= 2.0:
        components.append("high_pws_metar_delta")
    if consistency is not None and consistency < 0.5:
        components.append("low_source_consistency")
    if trust is not None and trust < 0.5:
        components.append("low_observation_trust")

    if root_cause_name == "taf_observed_source_divergence":
        diagnostic_class = "multi_source_truth_conflict"
        reason = "TAF, nowcast, and observed-source disagreement are active together; keep out of strict/TG until replay or deweighting proves the correct source."
    elif root_cause_name == "observed_source_preference_conflict" and detail.get("observed_source_durable_decision") in {
        "preferred_source_candidate_review_only",
        "closest_source_candidate_review_only",
    }:
        diagnostic_class = "observed_source_preference_review_ready"
        preferred = detail.get("observed_source_durable_preferred_source") or "preferred observed source"
        reason = f"{preferred} has durable truth support, but this is operator-review evidence only; keep TG/live suppressed until full strict gate is clean."
    elif root_cause_name == "observed_source_preference_conflict":
        diagnostic_class = "observed_source_preference_conflict"
        reason = "Observed sources diverge around the active bucket; collect or replay source split samples before strict/TG readiness."
    elif root_cause_name == "nowcast_conflict" and detail.get("observed_source_split_class") in {
        "primary_metar_cold_backup_supports_daymax",
        "primary_metar_vs_backup_split",
        "backup_sources_disagree",
        "observed_sources_split",
        "observed_sources_coherent_low_trust",
    }:
        diagnostic_class = "observed_source_split_conflict"
        reason = "Observed sources disagree around the active bucket; choose or deweight the noisy source before judging nowcast or strict/TG readiness."
    elif root_cause_name == "source_conflict":
        diagnostic_class = "generic_hard_source_conflict"
        reason = "Source conflict is still too broad for promotion; classify into a narrower repair before strict/TG use."
    else:
        diagnostic_class = root_cause_name or "hard_source_repair"
        reason = "Hard source repair is required before strict/TG promotion."

    return {
        "hard_source_diagnostic_class": diagnostic_class,
        "hard_source_diagnostic_components": sorted(dict.fromkeys(components)),
        "hard_source_operator_reason": reason,
    }


def lane_exposure_detail(
    *,
    hard_source: bool,
    paper_rows: list[Mapping[str, Any]],
    strict_rows: list[Mapping[str, Any]],
    tg_row: Mapping[str, Any],
    city_timing_row: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe whether a source repair is currently touching paper/TG flow.

    This is diagnostic only. A city can have a real source repair while not
    being an active strict-paper or Telegram exposure because timing/gate/policy
    already suppresses the row upstream.
    """

    paper_permissions = {
        str(row.get("paper_permission") or "")
        for row in paper_rows
        if str(row.get("paper_permission") or "")
    }
    paper_timing_labels = {
        str(row.get("paper_timing_label") or "")
        for row in paper_rows
        if str(row.get("paper_timing_label") or "")
    }
    strict_blockers: list[str] = []
    strict_timing_labels: set[str] = set()
    for row in strict_rows:
        strict_timing_labels.add(str(row.get("paper_timing_label") or ""))
        blockers = row.get("blockers")
        if isinstance(blockers, list):
            strict_blockers.extend(str(item) for item in blockers if str(item))
        else:
            strict_blockers.extend(listify(blockers))
    strict_blocker_set = sorted(set(strict_blockers))
    tg_blockers = tg_row.get("blockers")
    tg_blocker_names: list[str] = []
    if isinstance(tg_blockers, list):
        for item in tg_blockers:
            if isinstance(item, Mapping):
                blocker = item.get("blocker")
                if blocker:
                    tg_blocker_names.append(str(blocker))
            elif item:
                tg_blocker_names.append(str(item))

    city_timing = city_timing_row or {}
    city_timing_status = str(city_timing.get("timing_status") or "")
    city_timing_recommended_action = str(city_timing.get("recommended_action") or "")
    canonical_timing_blocks_active_exposure = city_timing_status in CANONICAL_TIMING_BLOCK_STATUSES

    strict_candidate_exposed = any(not row.get("blockers") for row in strict_rows)
    paper_supported_exposed = bool(
        paper_permissions
        & {
            "paper_sim_weather_supported",
            "paper_sim_weather_supported_soft",
            "paper_trial_weather_supported",
        }
    )
    tg_row_state = str(tg_row.get("row_state") or "")
    tg_candidate_exposed = tg_row_state in {
        "telegram_candidate",
        "selected",
        "strict_paper_candidate",
        "send_ready",
    }

    if tg_candidate_exposed:
        exposure_state = "telegram_candidate_exposed"
    elif strict_candidate_exposed:
        exposure_state = "strict_signal_candidate_exposed"
    elif canonical_timing_blocks_active_exposure and (strict_rows or paper_rows):
        exposure_state = "strict_blocked_by_timing"
    elif paper_supported_exposed:
        exposure_state = "paper_supported_exposed"
    elif strict_rows and (
        any(str(label).startswith("late") or label == "too_late_entry" for label in strict_timing_labels)
        or any(str(blocker).startswith("late_timing") or blocker == "late_local_time_for_tg_watch" for blocker in strict_blocker_set)
    ):
        exposure_state = "strict_blocked_by_timing"
    elif strict_rows:
        exposure_state = "strict_blocked_by_gate_or_policy"
    elif paper_rows:
        exposure_state = "paper_blocked_by_signal_or_timing"
    else:
        exposure_state = "no_current_lane_exposure"

    active_lane_exposure = exposure_state in {
        "telegram_candidate_exposed",
        "strict_signal_candidate_exposed",
        "paper_supported_exposed",
    }
    if hard_source and active_lane_exposure:
        source_alert_scope = "active_lane_source_blocker"
    elif hard_source:
        source_alert_scope = "quality_repair_no_current_signal_exposure"
    else:
        source_alert_scope = "watch_or_advisory_no_hard_source"

    return {
        "current_lane_exposure_state": exposure_state,
        "source_alert_scope": source_alert_scope,
        "active_lane_exposure": active_lane_exposure,
        "paper_row_count": len(paper_rows),
        "strict_signal_row_count": len(strict_rows),
        "paper_permissions_seen": sorted(paper_permissions),
        "paper_timing_labels_seen": sorted(label for label in paper_timing_labels if label),
        "city_timing_status": city_timing_status or None,
        "city_timing_recommended_action": city_timing_recommended_action or None,
        "city_timing_blocks_active_exposure": canonical_timing_blocks_active_exposure,
        "strict_blockers_seen": strict_blocker_set,
        "telegram_row_state": tg_row_state or None,
        "telegram_blockers_seen": sorted(set(tg_blocker_names)),
    }


def source_repair_operator_priority(row: Mapping[str, Any]) -> str:
    if row.get("source_alert_scope") == "active_lane_source_blocker":
        return "P0"
    if row.get("source_hard_repair_required"):
        return "P1"
    if row.get("source_replay_priority") == "P2":
        return "P2"
    if row.get("repair_queue") in {"timing_wait", "source_preference_review", "source_truth_sample"}:
        return "watch"
    return "watch"


def source_repair_priority_item(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "priority": source_repair_operator_priority(row),
        "icao": row.get("icao"),
        "root_cause": row.get("root_cause"),
        "repair_queue": row.get("repair_queue"),
        "current_flow_block_type": row.get("current_flow_block_type"),
        "source_alert_scope": row.get("source_alert_scope"),
        "active_lane_exposure": row.get("active_lane_exposure"),
        "city_timing_status": row.get("city_timing_status"),
        "city_timing_recommended_action": row.get("city_timing_recommended_action"),
        "replay_priority": row.get("replay_priority"),
        "data_gap_type": row.get("data_gap_type"),
        "next_action": row.get("next_action"),
        "safe_policy_effect": row.get("safe_policy_effect"),
        "minimum_evidence_target": row.get("minimum_evidence_target"),
        "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
        "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
        "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
        "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
        "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
        "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
        "durable_decision": row.get("observed_source_durable_decision"),
        "durable_preferred_source": row.get("observed_source_durable_preferred_source"),
        "durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
        "tg_policy": "keep_suppressed_until_full_strict_gate_clean",
    }


def build_payload(
    *,
    calibration_json: Path = CALIBRATION_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_truth_json: Path = SOURCE_TRUTH_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    intraday_replay_json: Path = INTRADAY_REPLAY_JSON,
    paper_sim_json: Path = PAPER_SIM_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    positioning_csv: Path = POSITIONING_CSV,
    city_status_csv: Path = CITY_STATUS_CSV,
    readiness_csv: Path = READINESS_CSV,
    promotion_review_csv: Path = PROMOTION_REVIEW_CSV,
    maturity_report_csv: Path = MATURITY_REPORT_CSV,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_split_journal_json: Path | None = None,
    write_source_split_journal_enabled: bool = False,
    backtest_snapshot_dir: Path | None = None,
    source_split_backfill_enabled: bool = False,
    source_split_backfill_max_files: int = SOURCE_SPLIT_BACKFILL_MAX_FILES,
    source_split_backfill_icaos: set[str] | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    calibration_payload = read_json(calibration_json)
    response_by_icao = by_icao(read_json(source_response_json))
    conflict_by_icao = by_icao(read_json(source_conflict_json))
    source_truth_map = source_truth_by_name(read_json(source_truth_json))
    settlement_payload = read_json(settlement_json)
    tg_by_icao = by_icao(read_json(tg_blocker_json))
    intraday_replay_payload = read_json(intraday_replay_json)
    paper_by_icao = rows_by_icao_multi(read_json(paper_sim_json))
    strict_by_icao = rows_by_icao_multi(read_json(strict_signal_json))
    city_timing_by_icao = by_icao(read_json(city_timing_json))
    positioning_icaos = csv_icaos(positioning_csv)
    city_status_icaos = csv_icaos(city_status_csv)
    readiness_rows = read_csv_rows(readiness_csv)
    maturity_icaos = csv_icaos(promotion_review_csv) or csv_icaos(maturity_report_csv)
    source_split_journal = read_source_split_journal(source_split_journal_json)
    source_split_journal_changed = False
    city_trust = {
        str(row.get("icao") or "").upper(): row
        for row in calibration_payload.get("city_trust_matrix", [])
        if isinstance(row, Mapping)
    }
    source_candidates: list[Mapping[str, Any]] = [
        row for row in calibration_payload.get("source_scoring_table", []) if isinstance(row, Mapping)
    ]
    candidate_icaos = {
        str(row.get("icao") or "").strip().upper()
        for row in source_candidates
        if str(row.get("operational_status") or "") in {"blocked", "noisy"}
        or str((city_trust.get(str(row.get("icao") or "").strip().upper()) or {}).get("telegram_candidate_risk") or "") == "high"
    }
    for icao, response in response_by_icao.items():
        if icao in candidate_icaos:
            continue
        if (
            response.get("brain_gate_recommendation") != "source_repair_required"
            and response.get("source_conflict_class") != "hard_source_conflict"
        ):
            continue
        source_candidates.append(
            {
                "icao": icao,
                "city": response.get("city"),
                "source_name": response.get("primary_observed_source") or response.get("fastest_obs_source") or "unknown",
                "operational_status": "blocked",
                "source_conflict_class": response.get("source_conflict_class"),
                "reliability_score": response.get("source_reliability_score"),
                "effective_grade": response.get("effective_brain_grade") or response.get("source_grade"),
                "source_flags": response.get("source_flags"),
                "issues": response.get("issues"),
                "freshest_source": response.get("fastest_obs_source"),
                "freshest_age_min": response.get("fastest_obs_age_min"),
                "metar_age_min": response.get("metar_age_min"),
                "wu_age_min": response.get("wu_age_min"),
                "pws_age_min": response.get("pws_age_min"),
            }
        )
        candidate_icaos.add(icao)
    source_split_backfill_added = (
        add_source_split_backfill_samples(
            journal_payload=source_split_journal,
            snapshot_dir=backtest_snapshot_dir,
            candidate_icaos=source_split_backfill_icaos or candidate_icaos,
            generated_at_utc=generated_at,
            max_files=source_split_backfill_max_files,
        )
        if source_split_backfill_enabled
        else 0
    )
    source_split_journal_changed = source_split_backfill_added > 0
    out_rows: list[dict[str, Any]] = []
    for source_row in source_candidates:
        icao = str(source_row.get("icao") or "").upper()
        status = str(source_row.get("operational_status") or "")
        tg_risk = str((city_trust.get(icao) or {}).get("telegram_candidate_risk") or "")
        if status not in {"blocked", "noisy"} and tg_risk != "high":
            continue
        source_name = str(source_row.get("source_name") or source_row.get("primary_source") or "unknown")
        response = response_by_icao.get(icao, {})
        conflict = conflict_by_icao.get(icao, {})
        settlement_status, settlement_issues = settlement_status_for_icao(settlement_payload, icao)
        truth = source_truth_map.get(source_name, {})
        registry = source_registry_entry(icao, source_registry_json)
        cause, action = root_cause(
            source_row=source_row,
            response_row=response,
            conflict_row=conflict,
            source_truth_row=truth,
            settlement_status=settlement_status,
            settlement_issues=settlement_issues,
            source_registry_row=registry,
        )
        tg_row = tg_by_icao.get(icao, {})
        detail = source_detail(
            source_row=source_row,
            response_row=response,
            conflict_row=conflict,
            root_cause_name=cause,
            tg_row=tg_row,
            source_registry_row=registry,
        )
        split_sample = observed_source_split_sample(icao=icao, detail=detail, generated_at_utc=generated_at)
        source_split_journal_changed = add_source_split_sample(source_split_journal, split_sample) or source_split_journal_changed
        detail.update(
            observed_source_split_durable_detail(
                icao=icao,
                journal_payload=source_split_journal,
                journal_path=source_split_journal_json,
            )
        )
        resolution = resolution_detail(root_cause_name=cause, detail=detail)
        output_status = status
        output_tg_risk = tg_risk
        candidate_safety_rule = "suppress Telegram until source root cause is resolved"
        source_gate_recommendation = str(response.get("brain_gate_recommendation") or "")
        current_conflict_class = str(
            response.get("source_conflict_class")
            or source_row.get("source_conflict_class")
            or conflict.get("conflict_class")
            or ""
        )
        source_hard_repair_required = (
            source_gate_recommendation == "source_repair_required"
            or current_conflict_class == "hard_source_conflict"
        )
        if source_hard_repair_required:
            promotion_block_type = "hard_source_repair"
        elif cause in {"intraday_pending_bucket", "late_context_conflict"}:
            promotion_block_type = "timing_or_late_context_wait"
        elif cause in {
            "nowcast_conflict",
            "taf_conflict",
            "taf_missing",
            "taf_observed_source_divergence",
            "nocturnal_daymax_taf_nowcast_conflict",
            "post_peak_forecast_above_daymax_conflict",
        }:
            promotion_block_type = "advisory_source_replay_before_promotion"
        elif cause == "taf_context_bypass_recorded":
            promotion_block_type = "advisory_or_bootstrap_watch"
        else:
            promotion_block_type = "advisory_or_bootstrap_watch"
        if cause == "intraday_pending_bucket":
            output_status = "conditional"
            output_tg_risk = "medium"
            candidate_safety_rule = "suppress Telegram until first usable bucket, fresh timing, and real price"
        queue = source_replay_queue(
            root_cause_name=cause,
            resolution_class=str(resolution.get("resolution_class") or ""),
            detail=detail,
            hard_source=source_hard_repair_required,
        )
        replay_detail = (
            replay_evidence_detail(intraday_replay_payload, icao)
            if queue
            in {
                "direct_nowcast_replay",
                "observed_support_refresh",
                "taf_context_or_bypass",
                "taf_vs_observed_reconcile",
                "nocturnal_daymax_replay",
                "post_peak_closeout_replay",
                "hard_source_repair",
            }
            else {}
        )
        replay_priority = source_replay_priority(queue=queue, hard_source=source_hard_repair_required)
        next_action = str(resolution.get("next_evidence_gate") or action or "")
        flow_detail = current_flow_block_detail(
            root_cause_name=cause,
            detail=detail,
            hard_source=source_hard_repair_required,
        )
        hard_diagnostic = hard_source_diagnostic(
            hard_source=source_hard_repair_required,
            root_cause_name=cause,
            detail=detail,
        )
        exposure_detail = lane_exposure_detail(
            hard_source=source_hard_repair_required,
            paper_rows=paper_by_icao.get(icao, []),
            strict_rows=strict_by_icao.get(icao, []),
            tg_row=tg_row,
            city_timing_row=city_timing_by_icao.get(icao),
        )
        policy_detail = policy_artifact_detail(
            icao=icao,
            positioning_icaos=positioning_icaos,
            city_status_icaos=city_status_icaos,
            readiness_rows=readiness_rows,
            maturity_icaos=maturity_icaos,
        )
        operator_detail = replay_operator_detail(
            replay_detail=replay_detail,
            exposure_detail=exposure_detail,
            hard_source=source_hard_repair_required,
        )
        out_rows.append(
            {
                "icao": icao,
                "city": source_row.get("city"),
                "source_name": source_name,
                "operational_status": output_status,
                "telegram_candidate_risk": output_tg_risk,
                "source_gate_recommendation": source_gate_recommendation,
                "source_hard_repair_required": source_hard_repair_required,
                "hard_source_diagnostic_class": hard_diagnostic.get("hard_source_diagnostic_class"),
                "hard_source_diagnostic_components": hard_diagnostic.get("hard_source_diagnostic_components"),
                "hard_source_operator_reason": hard_diagnostic.get("hard_source_operator_reason"),
                "promotion_block_type": promotion_block_type,
                "source_replay_queue": queue,
                "source_replay_priority": replay_priority,
                "repair_queue": queue,
                "replay_priority": replay_priority,
                "current_flow_block_type": flow_detail.get("current_flow_block_type"),
                "current_flow_interpretation": flow_detail.get("current_flow_interpretation"),
                "current_lane_exposure_state": exposure_detail.get("current_lane_exposure_state"),
                "source_alert_scope": exposure_detail.get("source_alert_scope"),
                "active_lane_exposure": exposure_detail.get("active_lane_exposure"),
                "paper_row_count": exposure_detail.get("paper_row_count"),
                "strict_signal_row_count": exposure_detail.get("strict_signal_row_count"),
                "paper_permissions_seen": exposure_detail.get("paper_permissions_seen"),
                "paper_timing_labels_seen": exposure_detail.get("paper_timing_labels_seen"),
                "city_timing_status": exposure_detail.get("city_timing_status"),
                "city_timing_recommended_action": exposure_detail.get("city_timing_recommended_action"),
                "city_timing_blocks_active_exposure": exposure_detail.get("city_timing_blocks_active_exposure"),
                "strict_blockers_seen": exposure_detail.get("strict_blockers_seen"),
                "telegram_row_state": exposure_detail.get("telegram_row_state"),
                "telegram_blockers_seen": exposure_detail.get("telegram_blockers_seen"),
                "root_cause": cause,
                "recommended_action": action,
                "next_action": next_action,
                "reliability_score": source_row.get("reliability_score"),
                "effective_grade": source_row.get("effective_grade"),
                "conflict_class": source_row.get("source_conflict_class") or conflict.get("conflict_class"),
                "freshest_age_min": source_row.get("freshest_age_min"),
                "source_truth_scored_rows": truth.get("scored_rows"),
                "source_truth_usable_hit_rate": truth.get("usable_hit_rate"),
                "settlement_status": settlement_status,
                "settlement_issues": settlement_issues,
                "tg_row_state": tg_row.get("row_state"),
                "source_role": detail.get("source_role"),
                "taf_context_policy": detail.get("taf_context_policy"),
                "settlement_reference_source": detail.get("settlement_reference_source"),
                "support_hourly_icao": detail.get("support_hourly_icao"),
                "data_gap_type": detail.get("data_gap_type"),
                "promotion_safety_state": detail.get("promotion_safety_state"),
                "source_flags": detail.get("source_flags"),
                "source_issues": detail.get("issues"),
                "fastest_source": detail.get("fastest_source"),
                "metar_age_min": detail.get("metar_age_min"),
                "wu_age_min": detail.get("wu_age_min"),
                "pws_age_min": detail.get("pws_age_min"),
                "wu_metar_delta_c": detail.get("wu_metar_delta_c"),
                "pws_metar_delta_c": detail.get("pws_metar_delta_c"),
                "source_consistency_score": detail.get("source_consistency_score"),
                "observation_trust_score": detail.get("observation_trust_score"),
                "pws_support_rate": detail.get("pws_support_rate"),
                "pws_metar_divergence_rate": detail.get("pws_metar_divergence_rate"),
                "nearby_support_rate": detail.get("nearby_support_rate"),
                "source_reliability_score": detail.get("source_reliability_score"),
                "source_reliability_sample_size": detail.get("source_reliability_sample_size"),
                "metar_observed_temp_c": detail.get("metar_observed_temp_c"),
                "wu_observed_temp_c": detail.get("wu_observed_temp_c"),
                "pws_observed_temp_c": detail.get("pws_observed_temp_c"),
                "day_max_c": detail.get("day_max_c"),
                "actual_bucket_unit": detail.get("actual_bucket_unit"),
                "actual_bucket_c": detail.get("actual_bucket_c"),
                "observed_source_split_class": detail.get("observed_source_split_class"),
                "observed_source_split_tags": detail.get("observed_source_split_tags"),
                "observed_source_split_summary": detail.get("observed_source_split_summary"),
                "observed_source_errors_c": detail.get("observed_source_errors_c"),
                "observed_source_signed_errors_c": detail.get("observed_source_signed_errors_c"),
                "observed_source_exact_match_sources": detail.get("observed_source_exact_match_sources"),
                "observed_source_closest_sources": detail.get("observed_source_closest_sources"),
                "observed_source_split_sample_count": detail.get("observed_source_split_sample_count"),
                "observed_source_split_min_samples": detail.get("observed_source_split_min_samples"),
                "observed_source_split_rows_to_resolution": detail.get("observed_source_split_rows_to_resolution"),
                "observed_source_split_sample_state": detail.get("observed_source_split_sample_state"),
                "observed_source_split_decision": detail.get("observed_source_split_decision"),
                "observed_source_preferred_source": detail.get("observed_source_preferred_source"),
                "observed_source_deweight_candidates": detail.get("observed_source_deweight_candidates"),
                "observed_source_split_operator_decision": detail.get("observed_source_split_operator_decision"),
                "observed_source_split_durable_sample_count": detail.get("observed_source_split_durable_sample_count"),
                "observed_source_split_durable_min_samples": detail.get("observed_source_split_durable_min_samples"),
                "observed_source_split_durable_rows_to_resolution": detail.get("observed_source_split_durable_rows_to_resolution"),
                "observed_source_split_journal_state": detail.get("observed_source_split_journal_state"),
                "observed_source_split_journal_path": detail.get("observed_source_split_journal_path"),
                "observed_source_truth_exact_counts": detail.get("observed_source_truth_exact_counts"),
                "observed_source_truth_closest_counts": detail.get("observed_source_truth_closest_counts"),
                "observed_source_avg_abs_error_c": detail.get("observed_source_avg_abs_error_c"),
                "observed_source_durable_decision": detail.get("observed_source_durable_decision"),
                "observed_source_durable_preferred_source": detail.get("observed_source_durable_preferred_source"),
                "observed_source_durable_deweight_candidates": detail.get("observed_source_durable_deweight_candidates"),
                "observed_source_durable_operator_decision": detail.get("observed_source_durable_operator_decision"),
                "observed_source_recent_split_decisions": detail.get("observed_source_recent_split_decisions"),
                "suggested_source_repair_step": detail.get("suggested_source_repair_step"),
                "runtime_cycle_status": detail.get("runtime_cycle_status"),
                "runtime_updated_this_cycle": detail.get("runtime_updated_this_cycle"),
                "preview_verdict": detail.get("preview_verdict"),
                "preview_blocking_gates": detail.get("preview_blocking_gates"),
                "preview_blocking_reason": detail.get("preview_blocking_reason"),
                "preview_policy_class": detail.get("preview_policy_class"),
                "next_preview_policy_step": detail.get("next_preview_policy_step"),
                "policy_artifact_state": policy_detail.get("policy_artifact_state"),
                "policy_artifact_gaps": policy_detail.get("policy_artifact_gaps"),
                "thermal_issues": detail.get("thermal_issues"),
                "day_max_time_local": detail.get("day_max_time_local"),
                "day_state": detail.get("day_state"),
                "temperature_phase": detail.get("temperature_phase"),
                "thermal_movement": detail.get("thermal_movement"),
                "actual_bucket": detail.get("actual_bucket"),
                "actual_bucket_scanned": detail.get("actual_bucket_scanned"),
                "nowcast_repair_class": detail.get("nowcast_repair_class"),
                "nowcast_repair_tags": detail.get("nowcast_repair_tags"),
                "next_nowcast_repair_step": detail.get("next_nowcast_repair_step"),
                "post_peak_closeout_repair_class": detail.get("post_peak_closeout_repair_class"),
                "post_peak_closeout_repair_tags": detail.get("post_peak_closeout_repair_tags"),
                "next_post_peak_closeout_repair_step": detail.get("next_post_peak_closeout_repair_step"),
                "taf_conflict_repair_class": detail.get("taf_conflict_repair_class"),
                "taf_conflict_repair_tags": detail.get("taf_conflict_repair_tags"),
                "next_taf_conflict_repair_step": detail.get("next_taf_conflict_repair_step"),
                "resolution_class": resolution.get("resolution_class"),
                "next_evidence_gate": resolution.get("next_evidence_gate"),
                "auto_unblock_allowed": resolution.get("auto_unblock_allowed"),
                "safe_policy_effect": resolution.get("safe_policy_effect"),
                "minimum_evidence_target": resolution.get("minimum_evidence_target"),
                "replay_evidence_state": replay_detail.get("replay_evidence_state"),
                "replay_series_rows": replay_detail.get("replay_series_rows"),
                "replay_closed_rows": replay_detail.get("replay_closed_rows"),
                "replay_truth_hit_rows": replay_detail.get("replay_truth_hit_rows"),
                "replay_exact_rows": replay_detail.get("replay_exact_rows"),
                "replay_miss_rows": replay_detail.get("replay_miss_rows"),
                "replay_closed_dates": replay_detail.get("replay_closed_dates"),
                "replay_current_local_date": replay_detail.get("replay_current_local_date"),
                "replay_current_status": replay_detail.get("replay_current_status"),
                "replay_current_timing_class": replay_detail.get("replay_current_timing_class"),
                "replay_current_head_visibility": replay_detail.get("replay_current_head_visibility"),
                "replay_current_truth_verdict": replay_detail.get("replay_current_truth_verdict"),
                "replay_current_truth_bucket": replay_detail.get("replay_current_truth_bucket"),
                "replay_current_bucket_error": replay_detail.get("replay_current_bucket_error"),
                "replay_current_primary_path": replay_detail.get("replay_current_primary_path"),
                "replay_current_heating_path": replay_detail.get("replay_current_heating_path"),
                "replay_current_latest_primary_bucket": replay_detail.get("replay_current_latest_primary_bucket"),
                "replay_current_next_action": replay_detail.get("replay_current_next_action"),
                "replay_promotion_hint": replay_detail.get("replay_promotion_hint"),
                "replay_operator_state": operator_detail.get("replay_operator_state"),
                "replay_operator_action": operator_detail.get("replay_operator_action"),
                "unblock_conditions": detail.get("unblock_conditions"),
                "candidate_safety_rule": candidate_safety_rule,
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    out_rows.sort(key=lambda row: (str(row.get("operational_status") != "blocked"), str(row.get("root_cause")), str(row.get("icao"))))
    priority_rank = {"P1": 0, "P2": 1, "watch": 2}
    immediate_next_actions = [
        {
            "icao": row.get("icao"),
            "root_cause": row.get("root_cause"),
            "repair_queue": row.get("repair_queue"),
            "replay_priority": row.get("replay_priority"),
            "next_action": row.get("next_action"),
            "data_gap_type": row.get("data_gap_type"),
            "observed_source_split_class": row.get("observed_source_split_class"),
            "observed_source_split_summary": row.get("observed_source_split_summary"),
            "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
            "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
            "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
            "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
            "observed_source_split_decision": row.get("observed_source_split_decision"),
            "observed_source_preferred_source": row.get("observed_source_preferred_source"),
            "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
            "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
            "suggested_source_repair_step": row.get("suggested_source_repair_step"),
            "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
            "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
            "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
            "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
            "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
            "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
        }
        for row in sorted(
            out_rows,
            key=lambda item: (
                priority_rank.get(str(item.get("replay_priority") or ""), 9),
                str(item.get("repair_queue") or ""),
                str(item.get("icao") or ""),
            ),
        )
        if row.get("replay_priority") in {"P1", "P2"}
    ][:12]
    active_hard_source_repairs = [
        row
        for row in out_rows
        if row.get("source_hard_repair_required")
        and row.get("source_alert_scope") == "active_lane_source_blocker"
    ]
    background_hard_source_repairs = [
        row
        for row in out_rows
        if row.get("source_hard_repair_required")
        and row.get("source_alert_scope") != "active_lane_source_blocker"
    ]
    source_watch_or_timing_rows = [
        row
        for row in out_rows
        if not row.get("source_hard_repair_required")
        and row.get("source_alert_scope") == "watch_or_advisory_no_hard_source"
    ]
    observed_source_split_repair_rows = [
        row
        for row in out_rows
        if row.get("resolution_class") == "observed_source_split_replay_required"
    ]
    observed_source_split_repair_details = [
        {
            "icao": row.get("icao"),
            "root_cause": row.get("root_cause"),
            "current_lane_exposure_state": row.get("current_lane_exposure_state"),
            "source_alert_scope": row.get("source_alert_scope"),
            "observed_source_split_class": row.get("observed_source_split_class"),
            "observed_source_split_tags": row.get("observed_source_split_tags"),
            "observed_source_split_summary": row.get("observed_source_split_summary"),
            "observed_source_errors_c": row.get("observed_source_errors_c"),
            "observed_source_signed_errors_c": row.get("observed_source_signed_errors_c"),
            "observed_source_exact_match_sources": row.get("observed_source_exact_match_sources"),
            "observed_source_closest_sources": row.get("observed_source_closest_sources"),
            "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
            "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
            "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
            "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
            "observed_source_split_decision": row.get("observed_source_split_decision"),
            "observed_source_preferred_source": row.get("observed_source_preferred_source"),
            "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
            "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
            "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
            "observed_source_split_durable_min_samples": row.get("observed_source_split_durable_min_samples"),
            "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
            "observed_source_durable_decision": row.get("observed_source_durable_decision"),
            "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
            "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
            "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
            "next_evidence_gate": row.get("next_evidence_gate"),
            "minimum_evidence_target": row.get("minimum_evidence_target"),
            "suggested_source_repair_step": row.get("suggested_source_repair_step"),
        }
        for row in observed_source_split_repair_rows
    ]
    nowcast_replay_plan = [
        {
            "icao": row.get("icao"),
            "root_cause": row.get("root_cause"),
            "data_gap_type": row.get("data_gap_type"),
            "repair_queue": row.get("source_replay_queue"),
            "replay_priority": row.get("source_replay_priority"),
            "current_lane_exposure_state": row.get("current_lane_exposure_state"),
            "active_lane_exposure": row.get("active_lane_exposure"),
            "source_alert_scope": row.get("source_alert_scope"),
            "source_hard_repair_required": row.get("source_hard_repair_required"),
            "replay_operator_state": row.get("replay_operator_state"),
            "replay_operator_action": row.get("replay_operator_action"),
            "next_evidence_gate": row.get("next_evidence_gate"),
            "minimum_evidence_target": row.get("minimum_evidence_target"),
            "observed_source_split_class": row.get("observed_source_split_class"),
            "observed_source_split_summary": row.get("observed_source_split_summary"),
            "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
            "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
            "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
            "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
            "observed_source_split_decision": row.get("observed_source_split_decision"),
            "observed_source_preferred_source": row.get("observed_source_preferred_source"),
            "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
            "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
            "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
            "observed_source_split_durable_min_samples": row.get("observed_source_split_durable_min_samples"),
            "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
            "observed_source_split_journal_state": row.get("observed_source_split_journal_state"),
            "observed_source_truth_exact_counts": row.get("observed_source_truth_exact_counts"),
            "observed_source_truth_closest_counts": row.get("observed_source_truth_closest_counts"),
            "observed_source_avg_abs_error_c": row.get("observed_source_avg_abs_error_c"),
            "observed_source_durable_decision": row.get("observed_source_durable_decision"),
            "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
            "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
            "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
            "suggested_source_repair_step": row.get("suggested_source_repair_step"),
        }
        for row in out_rows
        if row.get("source_replay_queue")
        in {"direct_nowcast_replay", "observed_source_split_replay", "observed_support_refresh", "nocturnal_daymax_replay"}
        or row.get("data_gap_type")
        in {"nowcast_vs_observed_conflict", "nocturnal_daymax_vs_daytime_heating_conflict"}
    ]
    operator_priority_rank = {"P0": 0, "P1": 1, "P2": 2, "watch": 3}
    source_repair_priority_queue = [
        source_repair_priority_item(row)
        for row in sorted(
            out_rows,
            key=lambda item: (
                operator_priority_rank.get(source_repair_operator_priority(item), 9),
                str(item.get("repair_queue") or ""),
                str(item.get("root_cause") or ""),
                str(item.get("icao") or ""),
            ),
        )
        if source_repair_operator_priority(row) in {"P0", "P1", "P2"}
        or row.get("repair_queue") in {"source_preference_review", "source_truth_sample"}
    ][:24]
    if source_split_journal_json is not None and write_source_split_journal_enabled and source_split_journal_changed:
        write_source_split_journal(source_split_journal_json, source_split_journal, generated_at)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "weather_brain_source_reliability_drilldown_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_root_cause": dict(Counter(str(row.get("root_cause")) for row in out_rows)),
            "by_nowcast_repair_class": dict(
                Counter(
                    str(row.get("nowcast_repair_class"))
                    for row in out_rows
                    if row.get("nowcast_repair_class")
                )
            ),
            "by_post_peak_closeout_repair_class": dict(
                Counter(
                    str(row.get("post_peak_closeout_repair_class"))
                    for row in out_rows
                    if row.get("post_peak_closeout_repair_class")
                )
            ),
            "by_taf_conflict_repair_class": dict(
                Counter(
                    str(row.get("taf_conflict_repair_class"))
                    for row in out_rows
                    if row.get("taf_conflict_repair_class")
                )
            ),
            "by_preview_policy_class": dict(
                Counter(
                    str(row.get("preview_policy_class"))
                    for row in out_rows
                    if row.get("preview_policy_class")
                )
            ),
            "by_policy_artifact_state": dict(Counter(str(row.get("policy_artifact_state")) for row in out_rows)),
            "by_resolution_class": dict(Counter(str(row.get("resolution_class")) for row in out_rows)),
            "by_replay_evidence_state": dict(
                Counter(
                    str(row.get("replay_evidence_state"))
                    for row in out_rows
                    if row.get("replay_evidence_state")
                )
            ),
            "by_replay_promotion_hint": dict(
                Counter(
                    str(row.get("replay_promotion_hint"))
                    for row in out_rows
                    if row.get("replay_promotion_hint")
                )
            ),
            "by_replay_operator_state": dict(
                Counter(
                    str(row.get("replay_operator_state"))
                    for row in out_rows
                    if row.get("replay_operator_state")
                )
            ),
            "by_operational_status": dict(Counter(str(row.get("operational_status")) for row in out_rows)),
            "by_promotion_block_type": dict(Counter(str(row.get("promotion_block_type")) for row in out_rows)),
            "by_source_replay_queue": dict(Counter(str(row.get("source_replay_queue")) for row in out_rows)),
            "by_source_replay_priority": dict(Counter(str(row.get("source_replay_priority")) for row in out_rows)),
            "by_source_repair_operator_priority": dict(
                Counter(source_repair_operator_priority(row) for row in out_rows)
            ),
            "source_repair_priority_queue": source_repair_priority_queue,
            "by_current_flow_block_type": dict(Counter(str(row.get("current_flow_block_type")) for row in out_rows)),
            "by_current_lane_exposure_state": dict(Counter(str(row.get("current_lane_exposure_state")) for row in out_rows)),
            "by_source_alert_scope": dict(Counter(str(row.get("source_alert_scope")) for row in out_rows)),
            "by_hard_source_diagnostic_class": dict(
                Counter(
                    str(row.get("hard_source_diagnostic_class"))
                    for row in out_rows
                    if row.get("hard_source_diagnostic_class")
                )
            ),
            "by_observed_source_split_class": dict(
                Counter(
                    str(row.get("observed_source_split_class"))
                    for row in out_rows
                    if row.get("observed_source_split_class")
                )
            ),
            "source_split_journal_path": str(source_split_journal_json) if source_split_journal_json else None,
            "source_split_journal_samples": len(source_split_journal.get("samples") or []),
            "source_split_backfill_enabled": source_split_backfill_enabled,
            "source_split_backfill_added": source_split_backfill_added,
            "source_split_backfill_snapshot_dir": str(backtest_snapshot_dir) if backtest_snapshot_dir else None,
            "source_split_backfill_max_files": source_split_backfill_max_files,
            "source_split_backfill_icaos": sorted(source_split_backfill_icaos) if source_split_backfill_icaos else [],
            "by_observed_source_durable_decision": dict(
                Counter(
                    str(row.get("observed_source_durable_decision"))
                    for row in out_rows
                    if row.get("observed_source_durable_decision")
                )
            ),
            "hard_source_repair_icaos": [row.get("icao") for row in out_rows if row.get("source_hard_repair_required")],
            "active_hard_source_repair_icaos": [row.get("icao") for row in active_hard_source_repairs],
            "background_hard_source_repair_icaos": [row.get("icao") for row in background_hard_source_repairs],
            "source_watch_or_timing_icaos": [row.get("icao") for row in source_watch_or_timing_rows],
            "source_watch_or_timing_by_flow_block": dict(
                Counter(str(row.get("current_flow_block_type")) for row in source_watch_or_timing_rows)
            ),
            "observed_source_split_repair_icaos": [row.get("icao") for row in observed_source_split_repair_rows],
            "observed_source_split_repair_details": observed_source_split_repair_details,
            "observed_source_split_replay_details": observed_source_split_repair_details,
            "hard_source_repair_by_alert_scope": dict(
                Counter(
                    str(row.get("source_alert_scope"))
                    for row in out_rows
                    if row.get("source_hard_repair_required") and row.get("source_alert_scope")
                )
            ),
            "hard_source_repair_details": [
                {
                    "icao": row.get("icao"),
                    "root_cause": row.get("root_cause"),
                    "diagnostic_class": row.get("hard_source_diagnostic_class"),
                    "components": row.get("hard_source_diagnostic_components"),
                    "next_evidence_gate": row.get("next_evidence_gate"),
                    "observed_source_split_class": row.get("observed_source_split_class"),
                    "observed_source_split_summary": row.get("observed_source_split_summary"),
                    "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
                    "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
                    "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
                    "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
                    "observed_source_split_decision": row.get("observed_source_split_decision"),
                    "observed_source_preferred_source": row.get("observed_source_preferred_source"),
                    "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
                    "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                    "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
                    "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
                    "observed_source_durable_decision": row.get("observed_source_durable_decision"),
                    "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
                    "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
                    "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
                    "suggested_source_repair_step": row.get("suggested_source_repair_step"),
                    "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                    "source_alert_scope": row.get("source_alert_scope"),
                    "city_timing_status": row.get("city_timing_status"),
                    "city_timing_recommended_action": row.get("city_timing_recommended_action"),
                    "city_timing_blocks_active_exposure": row.get("city_timing_blocks_active_exposure"),
                }
                for row in out_rows
                if row.get("source_hard_repair_required")
            ],
            "active_lane_source_blocker_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_alert_scope") == "active_lane_source_blocker"
            ],
            "source_repair_waiting_for_timing_or_evidence_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_hard_repair_required")
                and row.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
            ],
            "source_repair_waiting_for_timing_or_evidence_details": [
                {
                    "icao": row.get("icao"),
                    "root_cause": row.get("root_cause"),
                    "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                    "city_timing_status": row.get("city_timing_status"),
                    "city_timing_recommended_action": row.get("city_timing_recommended_action"),
                    "city_timing_blocks_active_exposure": row.get("city_timing_blocks_active_exposure"),
                    "next_evidence_gate": row.get("next_evidence_gate"),
                    "safe_policy_effect": row.get("safe_policy_effect"),
                    "observed_source_split_class": row.get("observed_source_split_class"),
                    "observed_source_split_summary": row.get("observed_source_split_summary"),
                    "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
                    "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
                    "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
                    "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
                    "observed_source_split_decision": row.get("observed_source_split_decision"),
                    "observed_source_preferred_source": row.get("observed_source_preferred_source"),
                    "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
                    "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                    "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
                    "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
                    "observed_source_durable_decision": row.get("observed_source_durable_decision"),
                    "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
                    "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
                    "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
                    "suggested_source_repair_step": row.get("suggested_source_repair_step"),
                }
                for row in out_rows
                if row.get("source_hard_repair_required")
                and row.get("source_alert_scope") == "quality_repair_no_current_signal_exposure"
            ],
            "direct_nowcast_replay_icaos": [row.get("icao") for row in out_rows if row.get("source_replay_queue") == "direct_nowcast_replay"],
            "observed_source_split_replay_icaos": [row.get("icao") for row in out_rows if row.get("source_replay_queue") == "observed_source_split_replay"],
            "observed_support_refresh_icaos": [row.get("icao") for row in out_rows if row.get("source_replay_queue") == "observed_support_refresh"],
            "nowcast_vs_observed_replay_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_replay_queue")
                in {"direct_nowcast_replay", "observed_source_split_replay", "observed_support_refresh", "nocturnal_daymax_replay"}
                or row.get("data_gap_type")
                in {"nowcast_vs_observed_conflict", "nocturnal_daymax_vs_daytime_heating_conflict"}
            ],
            "nowcast_vs_observed_replay_details": [
                {
                    "icao": row.get("icao"),
                    "data_gap_type": row.get("data_gap_type"),
                    "repair_queue": row.get("source_replay_queue"),
                    "replay_priority": row.get("source_replay_priority"),
                    "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                    "source_alert_scope": row.get("source_alert_scope"),
                    "active_lane_exposure": row.get("active_lane_exposure"),
                    "replay_evidence_state": row.get("replay_evidence_state"),
                    "replay_closed_rows": row.get("replay_closed_rows"),
                    "replay_miss_rows": row.get("replay_miss_rows"),
                    "replay_operator_state": row.get("replay_operator_state"),
                    "replay_operator_action": row.get("replay_operator_action"),
                    "next_evidence_gate": row.get("next_evidence_gate"),
                    "observed_source_split_class": row.get("observed_source_split_class"),
                    "observed_source_split_summary": row.get("observed_source_split_summary"),
                    "observed_source_split_sample_count": row.get("observed_source_split_sample_count"),
                    "observed_source_split_min_samples": row.get("observed_source_split_min_samples"),
                    "observed_source_split_rows_to_resolution": row.get("observed_source_split_rows_to_resolution"),
                    "observed_source_split_sample_state": row.get("observed_source_split_sample_state"),
                    "observed_source_split_decision": row.get("observed_source_split_decision"),
                    "observed_source_preferred_source": row.get("observed_source_preferred_source"),
                    "observed_source_deweight_candidates": row.get("observed_source_deweight_candidates"),
                    "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                    "observed_source_split_durable_sample_count": row.get("observed_source_split_durable_sample_count"),
                    "observed_source_split_durable_rows_to_resolution": row.get("observed_source_split_durable_rows_to_resolution"),
                    "observed_source_durable_decision": row.get("observed_source_durable_decision"),
                    "observed_source_durable_preferred_source": row.get("observed_source_durable_preferred_source"),
                    "observed_source_durable_deweight_candidates": row.get("observed_source_durable_deweight_candidates"),
                    "observed_source_durable_operator_decision": row.get("observed_source_durable_operator_decision"),
                    "suggested_source_repair_step": row.get("suggested_source_repair_step"),
                }
                for row in out_rows
                if row.get("source_replay_queue")
                in {"direct_nowcast_replay", "observed_source_split_replay", "observed_support_refresh", "nocturnal_daymax_replay"}
                or row.get("data_gap_type")
                in {"nowcast_vs_observed_conflict", "nocturnal_daymax_vs_daytime_heating_conflict"}
            ],
            "nowcast_replay_plan": nowcast_replay_plan,
            "post_peak_closeout_replay_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_replay_queue") == "post_peak_closeout_replay"
            ],
            "post_peak_closeout_replay_details": [
                {
                    "icao": row.get("icao"),
                    "data_gap_type": row.get("data_gap_type"),
                    "repair_queue": row.get("source_replay_queue"),
                    "replay_priority": row.get("source_replay_priority"),
                    "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                    "active_lane_exposure": row.get("active_lane_exposure"),
                    "source_alert_scope": row.get("source_alert_scope"),
                    "post_peak_closeout_repair_class": row.get("post_peak_closeout_repair_class"),
                    "post_peak_closeout_repair_tags": row.get("post_peak_closeout_repair_tags"),
                    "next_post_peak_closeout_repair_step": row.get("next_post_peak_closeout_repair_step"),
                    "observed_source_split_summary": row.get("observed_source_split_summary"),
                    "observed_source_split_decision": row.get("observed_source_split_decision"),
                    "observed_source_split_operator_decision": row.get("observed_source_split_operator_decision"),
                    "replay_evidence_state": row.get("replay_evidence_state"),
                    "replay_closed_rows": row.get("replay_closed_rows"),
                    "replay_exact_rows": row.get("replay_exact_rows"),
                    "replay_miss_rows": row.get("replay_miss_rows"),
                    "replay_current_status": row.get("replay_current_status"),
                    "replay_current_timing_class": row.get("replay_current_timing_class"),
                    "replay_current_next_action": row.get("replay_current_next_action"),
                    "replay_operator_state": row.get("replay_operator_state"),
                    "replay_operator_action": row.get("replay_operator_action"),
                }
                for row in out_rows
                if row.get("source_replay_queue") == "post_peak_closeout_replay"
            ],
            "taf_context_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_replay_queue") in {"taf_context_or_bypass", "taf_vs_observed_reconcile"}
            ],
            "taf_vs_observed_replay_icaos": [
                row.get("icao")
                for row in out_rows
                if row.get("source_replay_queue") == "taf_vs_observed_reconcile"
            ],
            "taf_vs_observed_replay_details": [
                {
                    "icao": row.get("icao"),
                    "data_gap_type": row.get("data_gap_type"),
                    "repair_queue": row.get("source_replay_queue"),
                    "replay_priority": row.get("source_replay_priority"),
                    "current_lane_exposure_state": row.get("current_lane_exposure_state"),
                    "source_alert_scope": row.get("source_alert_scope"),
                    "active_lane_exposure": row.get("active_lane_exposure"),
                    "replay_evidence_state": row.get("replay_evidence_state"),
                    "replay_closed_rows": row.get("replay_closed_rows"),
                    "replay_miss_rows": row.get("replay_miss_rows"),
                    "replay_operator_state": row.get("replay_operator_state"),
                    "replay_operator_action": row.get("replay_operator_action"),
                    "next_evidence_gate": row.get("next_evidence_gate"),
                    "taf_conflict_repair_class": row.get("taf_conflict_repair_class"),
                    "taf_conflict_repair_tags": row.get("taf_conflict_repair_tags"),
                    "next_taf_conflict_repair_step": row.get("next_taf_conflict_repair_step"),
                }
                for row in out_rows
                if row.get("source_replay_queue") == "taf_vs_observed_reconcile"
            ],
            "high_tg_risk_icaos": [row.get("icao") for row in out_rows if row.get("telegram_candidate_risk") == "high"],
            "immediate_next_actions": immediate_next_actions,
            "next_action": "repair blocked/noisy source root causes before Telegram or strict-review promotion",
        },
        "rows": out_rows,
        "source_paths": {
            "calibration_json": str(calibration_json),
            "source_response_json": str(source_response_json),
            "source_conflict_json": str(source_conflict_json),
            "source_truth_json": str(source_truth_json),
            "settlement_json": str(settlement_json),
            "tg_blocker_json": str(tg_blocker_json),
            "intraday_replay_json": str(intraday_replay_json),
            "paper_sim_json": str(paper_sim_json),
            "strict_signal_json": str(strict_signal_json),
            "source_registry_json": str(source_registry_json),
            "source_split_journal_json": str(source_split_journal_json) if source_split_journal_json else None,
            "backtest_snapshot_dir": str(backtest_snapshot_dir) if backtest_snapshot_dir else None,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Source Reliability Drilldown Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no policy changes, no Telegram sends, no trading/live/risk changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By root cause: `{summary.get('by_root_cause')}`",
        f"- By nowcast repair class: `{summary.get('by_nowcast_repair_class')}`",
        f"- By post-peak closeout repair class: `{summary.get('by_post_peak_closeout_repair_class')}`",
        f"- By TAF conflict repair class: `{summary.get('by_taf_conflict_repair_class')}`",
        f"- By preview policy class: `{summary.get('by_preview_policy_class')}`",
        f"- By policy artifact state: `{summary.get('by_policy_artifact_state')}`",
        f"- By resolution class: `{summary.get('by_resolution_class')}`",
        f"- By current flow block type: `{summary.get('by_current_flow_block_type')}`",
        f"- By current lane exposure state: `{summary.get('by_current_lane_exposure_state')}`",
        f"- By source alert scope: `{summary.get('by_source_alert_scope')}`",
        f"- Source repair operator priority: `{summary.get('by_source_repair_operator_priority')}`",
        f"- Source repair priority queue: `{summary.get('source_repair_priority_queue')}`",
        f"- By observed source split: `{summary.get('by_observed_source_split_class')}`",
        f"- Source split journal samples: `{summary.get('source_split_journal_samples')}`",
        f"- Source split backfill added: `{summary.get('source_split_backfill_added')}`",
        f"- By durable source decision: `{summary.get('by_observed_source_durable_decision')}`",
        f"- Active lane source blockers: `{summary.get('active_lane_source_blocker_icaos')}`",
        f"- Active hard source repairs: `{summary.get('active_hard_source_repair_icaos')}`",
        f"- Background hard source repairs: `{summary.get('background_hard_source_repair_icaos')}`",
        f"- Source repairs waiting for timing/evidence: `{summary.get('source_repair_waiting_for_timing_or_evidence_icaos')}`",
        f"- Source watch/timing rows: `{summary.get('source_watch_or_timing_icaos')}`",
        f"- Source watch/timing by flow block: `{summary.get('source_watch_or_timing_by_flow_block')}`",
        f"- Observed source split repairs: `{summary.get('observed_source_split_repair_icaos')}`",
        f"- By replay evidence state: `{summary.get('by_replay_evidence_state')}`",
        f"- By replay operator state: `{summary.get('by_replay_operator_state')}`",
        f"- By replay promotion hint: `{summary.get('by_replay_promotion_hint')}`",
        f"- Nowcast vs observed replay: `{summary.get('nowcast_vs_observed_replay_icaos')}`",
        f"- TAF vs observed replay: `{summary.get('taf_vs_observed_replay_icaos')}`",
        f"- High TG risk: `{summary.get('high_tg_risk_icaos')}`",
        f"- Immediate next actions: `{summary.get('immediate_next_actions')}`",
        "",
        "| ICAO | Status | TG risk | Root cause | Queue | Flow block | Lane exposure | Alert scope | Priority | Resolution | Data gap | Safety state | Score | Settlement | Action |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| `{row.get('icao')}` | {row.get('operational_status')} | {row.get('telegram_candidate_risk')} | "
                f"{row.get('root_cause')} | {row.get('repair_queue')} | {row.get('current_flow_block_type')} | "
                f"{row.get('current_lane_exposure_state')} | {row.get('source_alert_scope')} | {row.get('replay_priority')} | "
                f"{row.get('resolution_class')} | "
                f"{row.get('data_gap_type')} | {row.get('promotion_safety_state')} | "
                f"{row.get('reliability_score')} | {row.get('settlement_status')} | "
                f"{row.get('next_action')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "source_name",
    "operational_status",
    "telegram_candidate_risk",
    "root_cause",
    "repair_queue",
    "replay_priority",
    "current_flow_block_type",
    "current_flow_interpretation",
    "current_lane_exposure_state",
    "source_alert_scope",
    "active_lane_exposure",
    "paper_row_count",
    "strict_signal_row_count",
    "paper_permissions_seen",
    "paper_timing_labels_seen",
    "city_timing_status",
    "city_timing_recommended_action",
    "city_timing_blocks_active_exposure",
    "strict_blockers_seen",
    "telegram_row_state",
    "telegram_blockers_seen",
    "recommended_action",
    "next_action",
    "reliability_score",
    "effective_grade",
    "conflict_class",
    "freshest_age_min",
    "fastest_source",
    "metar_age_min",
    "wu_age_min",
    "pws_age_min",
    "wu_metar_delta_c",
    "pws_metar_delta_c",
    "source_consistency_score",
    "observation_trust_score",
    "metar_observed_temp_c",
    "wu_observed_temp_c",
    "pws_observed_temp_c",
    "day_max_c",
    "actual_bucket_unit",
    "actual_bucket_c",
    "observed_source_split_class",
    "observed_source_split_tags",
    "observed_source_split_summary",
    "observed_source_split_sample_count",
    "observed_source_split_min_samples",
    "observed_source_split_rows_to_resolution",
    "observed_source_split_sample_state",
    "observed_source_split_decision",
    "observed_source_preferred_source",
    "observed_source_deweight_candidates",
    "observed_source_split_operator_decision",
    "observed_source_split_durable_sample_count",
    "observed_source_split_durable_min_samples",
    "observed_source_split_durable_rows_to_resolution",
    "observed_source_split_journal_state",
    "observed_source_truth_exact_counts",
    "observed_source_truth_closest_counts",
    "observed_source_avg_abs_error_c",
    "observed_source_durable_decision",
    "observed_source_durable_preferred_source",
    "observed_source_durable_deweight_candidates",
    "observed_source_durable_operator_decision",
    "observed_source_recent_split_decisions",
    "suggested_source_repair_step",
    "pws_support_rate",
    "pws_metar_divergence_rate",
    "nearby_support_rate",
    "source_reliability_score",
    "source_reliability_sample_size",
    "source_truth_scored_rows",
    "source_truth_usable_hit_rate",
    "settlement_status",
    "tg_row_state",
    "data_gap_type",
    "promotion_safety_state",
    "source_flags",
    "source_issues",
    "runtime_cycle_status",
    "runtime_updated_this_cycle",
    "preview_verdict",
    "preview_blocking_gates",
    "preview_blocking_reason",
    "preview_policy_class",
    "next_preview_policy_step",
    "policy_artifact_state",
    "policy_artifact_gaps",
    "thermal_issues",
    "nowcast_repair_class",
    "nowcast_repair_tags",
    "next_nowcast_repair_step",
    "post_peak_closeout_repair_class",
    "post_peak_closeout_repair_tags",
    "next_post_peak_closeout_repair_step",
    "taf_conflict_repair_class",
    "taf_conflict_repair_tags",
    "next_taf_conflict_repair_step",
    "resolution_class",
    "next_evidence_gate",
    "auto_unblock_allowed",
    "safe_policy_effect",
    "minimum_evidence_target",
    "replay_evidence_state",
    "replay_series_rows",
    "replay_closed_rows",
    "replay_truth_hit_rows",
    "replay_exact_rows",
    "replay_miss_rows",
    "replay_closed_dates",
    "replay_current_local_date",
    "replay_current_status",
    "replay_current_timing_class",
    "replay_current_head_visibility",
    "replay_current_truth_verdict",
    "replay_current_truth_bucket",
    "replay_current_bucket_error",
    "replay_current_primary_path",
    "replay_current_heating_path",
    "replay_current_latest_primary_bucket",
    "replay_current_next_action",
    "replay_promotion_hint",
    "unblock_conditions",
    "candidate_safety_rule",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_source_reliability_drilldown_board() -> dict[str, Any]:
    payload = build_payload(
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
    )
    write_outputs(payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backfill-source-split",
        action="store_true",
        help="Also backfill source-split evidence from recent data/backtest_snapshots files.",
    )
    parser.add_argument(
        "--backfill-max-files",
        type=int,
        default=SOURCE_SPLIT_BACKFILL_MAX_FILES,
        help="Maximum recent backtest snapshot files to scan when --backfill-source-split is enabled.",
    )
    parser.add_argument(
        "--backfill-icaos",
        default="",
        help="Comma-separated ICAOs to backfill. Defaults to current candidate/high-risk ICAOs.",
    )
    args = parser.parse_args()
    backfill_icaos = {
        item.strip().upper()
        for item in str(args.backfill_icaos or "").replace(";", ",").split(",")
        if item.strip()
    }
    payload = build_payload(
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
        backtest_snapshot_dir=BACKTEST_SNAPSHOT_DIR if args.backfill_source_split else None,
        source_split_backfill_enabled=args.backfill_source_split,
        source_split_backfill_max_files=args.backfill_max_files,
        source_split_backfill_icaos=backfill_icaos or None,
    )
    write_outputs(payload)
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
