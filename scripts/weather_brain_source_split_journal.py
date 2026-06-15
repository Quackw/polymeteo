"""Observed-source split journal helpers for source reliability drilldown.

These helpers are diagnostics/evidence plumbing only. They do not change source
policy, forecast gates, paper permissions, Telegram behavior, live flags, risk
limits, or orders.
"""

from __future__ import annotations

import hashlib
import json
import math
import mmap
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from scripts.weather_brain_source_split_detail import observed_source_split_detail


SOURCE_SPLIT_BACKFILL_MAX_FILES = 14


def _read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _observed_temp_from_key(value: Any) -> float | None:
    text = str(value or "").strip()
    if "|" not in text:
        return None
    return _safe_float(text.rsplit("|", 1)[-1])


def _sample_sort_key(sample: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(sample.get("recorded_at_utc") or ""),
        str(sample.get("local_date") or ""),
        str(sample.get("icao") or ""),
    )


def read_source_split_journal(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"schema_version": 1, "samples": []}
    payload = _read_json(path)
    samples = payload.get("samples")
    return {
        "schema_version": 1,
        "samples": [sample for sample in samples if isinstance(sample, Mapping)] if isinstance(samples, list) else [],
    }


def observed_source_split_sample(*, icao: str, detail: Mapping[str, Any], generated_at_utc: str) -> dict[str, Any] | None:
    actual_bucket_c = _safe_float(detail.get("actual_bucket_c"))
    errors = detail.get("observed_source_errors_c")
    if actual_bucket_c is None or not isinstance(errors, Mapping) or not errors:
        return None
    source_temps = {
        "metar": _safe_float(detail.get("metar_observed_temp_c")),
        "wu": _safe_float(detail.get("wu_observed_temp_c")),
        "pws": _safe_float(detail.get("pws_observed_temp_c")),
    }
    source_temps = {name: value for name, value in source_temps.items() if value is not None}
    if not source_temps:
        return None
    local_date = str(detail.get("local_date") or generated_at_utc[:10])
    identity_payload = {
        "icao": icao,
        "local_date": local_date,
        "actual_bucket_c": round(actual_bucket_c, 2),
        "day_max_c": _safe_float(detail.get("day_max_c")),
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
        "day_max_c": _safe_float(detail.get("day_max_c")),
        "source_temps_c": {name: round(value, 2) for name, value in source_temps.items()},
        "observed_source_errors_c": {str(name): _safe_float(value) for name, value in errors.items()},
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
    samples.sort(key=_sample_sort_key)
    if len(samples) > 500:
        del samples[:-500]
    return True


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
    actual_bucket = _safe_float(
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
        "metar_observed_temp_c": _observed_temp_from_key(source_qc.get("metar_observation_key")),
        "wu_observed_temp_c": _observed_temp_from_key(source_qc.get("wu_observation_key")),
        "pws_observed_temp_c": _observed_temp_from_key(source_qc.get("pws_observation_key")),
        "day_max_c": _safe_float(observed.get("market_reference_max") or observed.get("temperature_truth_max")),
        "actual_bucket": actual_bucket,
        "actual_bucket_unit": "C",
        "source_consistency_score": _safe_float(source_qc.get("source_consistency_score")),
        "observation_trust_score": _safe_float(source_qc.get("observation_trust_score")),
        "wu_metar_delta_c": _safe_float(source_qc.get("wu_metar_delta")),
        "pws_metar_delta_c": _safe_float(source_qc.get("pws_metar_delta")),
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
