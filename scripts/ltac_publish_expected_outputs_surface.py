#!/usr/bin/env python3
"""
LTAC expected-output publishing surface/status helpers.

This module holds canonical-surface writes, publish-history appends, and
status-only publish flows used by the main LTAC expected-output publisher.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict

import pandas as pd


def write_ltac_published_surface(
    payload: Dict[str, object],
    *,
    published_at: datetime,
    source_payload_kind: str,
    build_canonical_ltac_surface: Callable[..., Dict[str, object]],
    canonical_path: Path,
    legacy_payload_path: Path,
    report_path: Path,
    direct_today_result_path: Callable[[datetime], Path],
    live_today_view_path: Path,
    live_features_path: Path,
) -> Dict[str, object]:
    canonical_surface = build_canonical_ltac_surface(
        payload,
        published_at=published_at,
        source_payload_kind=source_payload_kind,
        canonical_path=canonical_path,
        legacy_payload_path=legacy_payload_path,
        report_path=report_path,
        direct_today_result_path=direct_today_result_path(published_at),
        live_today_view_path=live_today_view_path,
        live_features_path=live_features_path,
    )
    canonical_path.write_text(
        json.dumps(canonical_surface, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    legacy_payload = dict(payload)
    legacy_payload["legacy_surface"] = True
    legacy_payload["canonical_surface_path"] = str(canonical_path)
    legacy_payload["canonical_surface_name"] = canonical_surface.get("surface_name")
    legacy_payload["canonical_surface_version"] = canonical_surface.get("surface_version")
    legacy_payload_path.write_text(
        json.dumps(legacy_payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return canonical_surface


def append_publish_history(canonical_surface: Dict[str, object], *, publish_history_path: Path) -> None:
    support = canonical_surface.get("supporting_artifacts", {}) if isinstance(canonical_surface.get("supporting_artifacts"), dict) else {}
    source_freshness = canonical_surface.get("source_freshness", {}) if isinstance(canonical_surface.get("source_freshness"), dict) else {}
    model_identity = canonical_surface.get("model_identity", {}) if isinstance(canonical_surface.get("model_identity"), dict) else {}
    live_context = canonical_surface.get("live_context", {}) if isinstance(canonical_surface.get("live_context"), dict) else {}
    row = pd.DataFrame(
        [
            {
                "forecast_date_local": canonical_surface.get("forecast_date"),
                "generated_at": canonical_surface.get("generated_at"),
                "published_at": canonical_surface.get("published_at"),
                "station_id": canonical_surface.get("station_id"),
                "status": canonical_surface.get("status"),
                "canonical_state": canonical_surface.get("canonical_state"),
                "publish_status": canonical_surface.get("publish_status"),
                "publish_eligible": canonical_surface.get("publish_eligible"),
                "source_payload_kind": support.get("source_payload_kind"),
                "live_data_status": source_freshness.get("live_data_status") or canonical_surface.get("live_data_status"),
                "fetch_failure_kind": source_freshness.get("fetch_failure_kind") or canonical_surface.get("fetch_failure_kind"),
                "validation_reasons": "|".join(source_freshness.get("validation_reasons", []) or canonical_surface.get("validation_reasons", [])),
                "inference_status": canonical_surface.get("inference_status"),
                "inference_path": canonical_surface.get("inference_path"),
                "publish_block_reason": canonical_surface.get("publish_block_reason"),
                "error_reason": canonical_surface.get("error_reason"),
                "current_temperature_nowcast": canonical_surface.get("current_temperature_nowcast"),
                "predicted_daily_temperature": canonical_surface.get("predicted_daily_temperature"),
                "daily_target_name": canonical_surface.get("daily_target_name") or canonical_surface.get("target_name"),
                "model_name": model_identity.get("model_name") or canonical_surface.get("model_name"),
                "model_version": model_identity.get("model_version") or canonical_surface.get("model_version"),
                "model_artifact_path": model_identity.get("artifact_path") or canonical_surface.get("model_artifact_path"),
                "artifact_hash": model_identity.get("artifact_hash") or canonical_surface.get("artifact_hash"),
                "fallback_used": model_identity.get("fallback_used") if "fallback_used" in model_identity else canonical_surface.get("fallback_used"),
                "checkpoint_local": canonical_surface.get("checkpoint_local"),
                "forecast_mode": canonical_surface.get("forecast_mode"),
                "latest_obs_local": source_freshness.get("latest_obs_local") or live_context.get("latest_obs_local") or canonical_surface.get("latest_obs_local"),
                "today_rows": source_freshness.get("today_rows"),
                "canonical_surface_path": support.get("canonical_surface_path"),
            }
        ]
    )
    if publish_history_path.exists():
        existing = pd.read_csv(publish_history_path)
        combined = pd.concat([existing, row], ignore_index=True, sort=False)
    else:
        combined = row
    combined = combined.drop_duplicates(
        subset=["published_at", "source_payload_kind", "status", "publish_status"],
        keep="last",
    ).sort_values(["forecast_date_local", "published_at"], na_position="last")
    combined.to_csv(publish_history_path, index=False)


def clear_stale_today_outputs(*, live_today_view_path: Path, live_features_path: Path) -> None:
    for path in [live_today_view_path, live_features_path]:
        if path.exists():
            path.unlink()


def clear_today_forecast_outputs(*, live_features_path: Path) -> None:
    for path in [live_features_path]:
        if path.exists():
            path.unlink()


def publish_temperature_output_contract(
    result,
    prediction_timestamp: datetime,
    *,
    operational_forecast_type,
    target_name: str,
    training_target_column: str,
    hour_result_output_contract: Callable[[object, datetime], Dict[str, object]],
) -> Dict[str, object]:
    if isinstance(result, operational_forecast_type):
        return {
            "forecast_product": "daily_temperature_forecast",
            "current_temperature_nowcast": result.live_context.get("latest_obs_temp_c"),
            "predicted_daily_temperature": round(float(result.final_forecast_c), 1),
            "predicted_daily_max_temperature": round(float(result.final_forecast_c), 1),
            "predicted_temperature": round(float(result.final_forecast_c), 1),
            "target_name": target_name,
            "daily_target_name": target_name,
            "training_target_column": training_target_column,
            "forecast_date": prediction_timestamp.date().isoformat(),
            "prediction_timestamp": prediction_timestamp.isoformat(),
            "status": "success",
            "fallback_used": False,
            "model_name": result.checkpoint_model,
            "model_version": None,
            "model_artifact": None,
            "artifact_path": None,
            "artifact_hash": None,
            "input_observation_cutoff": (
                result.rolling_row.iloc[0]["current_obs_local"].isoformat()
                if result.rolling_row is not None and pd.notna(result.rolling_row.iloc[0].get("current_obs_local"))
                else result.live_context.get("input_observation_cutoff_local")
            ),
            "confidence": result.confidence,
            "uncertainty_interval_c": [result.interval_low_c, result.interval_high_c],
        }
    return hour_result_output_contract(result, prediction_timestamp)


def merge_today_status_with_ingest(today_status: Dict[str, object], *, live_ingest_status_path: Path) -> Dict[str, object]:
    enriched = dict(today_status)
    if not live_ingest_status_path.exists():
        return enriched
    try:
        ingest_payload = json.loads(live_ingest_status_path.read_text(encoding="utf-8"))
    except Exception:
        return enriched
    if ingest_payload.get("today_data_status") != today_status.get("status"):
        return enriched
    if not enriched.get("reasons"):
        enriched["reasons"] = ingest_payload.get("today_validation_reasons", [])
    if "validation_checks" not in enriched or not enriched.get("validation_checks"):
        enriched["validation_checks"] = ingest_payload.get("today_validation_checks", {})
    if "quarantine_staging_path" not in enriched or not enriched.get("quarantine_staging_path"):
        enriched["quarantine_staging_path"] = ingest_payload.get("today_quarantine_staging_path")
    if "quarantine_mode" not in enriched:
        enriched["quarantine_mode"] = ingest_payload.get("quarantine_mode", False)
    if "fetch_failure_kind" not in enriched:
        enriched["fetch_failure_kind"] = ingest_payload.get("fetch_failure_kind")
    return enriched


def write_live_status_only(
    today_status: Dict[str, object],
    as_of_local: datetime,
    *,
    live_ingest_status_path: Path,
    live_today_view_path: Path,
    live_features_path: Path,
    target_name: str,
    training_target_column: str,
    build_live_status_only_payload: Callable[..., tuple[Dict[str, object], str | None]],
    live_status_only_markdown_lines: Callable[..., list[str]],
    write_surface: Callable[..., Dict[str, object]],
    append_history: Callable[[Dict[str, object]], None],
    canonical_result_path: Path,
    latest_forecast_markdown_path: Path,
) -> None:
    today_status = merge_today_status_with_ingest(today_status, live_ingest_status_path=live_ingest_status_path)
    clear_stale_today_outputs(
        live_today_view_path=live_today_view_path,
        live_features_path=live_features_path,
    )
    payload, publish_block_reason = build_live_status_only_payload(
        today_status,
        as_of_local,
        target_name=target_name,
        training_target_column=training_target_column,
    )
    canonical_surface = write_surface(
        payload,
        published_at=as_of_local,
        source_payload_kind="status_only_live_validation",
    )
    append_history(canonical_surface)
    lines = live_status_only_markdown_lines(
        today_status,
        as_of_local,
        publish_block_reason=publish_block_reason,
        canonical_result_path=canonical_result_path,
    )
    latest_forecast_markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_inference_status_only(
    status: str,
    reason: str,
    as_of_local: datetime,
    *,
    audit_trail: Dict[str, object],
    artifact_path: str | None,
    live_features_path: Path,
    target_name: str,
    training_target_column: str,
    build_inference_status_only_payload: Callable[..., Dict[str, object]],
    inference_status_only_markdown_lines: Callable[..., list[str]],
    write_surface: Callable[..., Dict[str, object]],
    append_history: Callable[[Dict[str, object]], None],
    canonical_result_path: Path,
    latest_forecast_markdown_path: Path,
) -> None:
    clear_today_forecast_outputs(live_features_path=live_features_path)
    payload = build_inference_status_only_payload(
        status,
        reason,
        as_of_local,
        audit_trail=audit_trail,
        artifact_path=artifact_path,
        target_name=target_name,
        training_target_column=training_target_column,
    )
    canonical_surface = write_surface(
        payload,
        published_at=as_of_local,
        source_payload_kind="status_only_inference_blocked",
    )
    append_history(canonical_surface)
    lines = inference_status_only_markdown_lines(
        status,
        reason,
        as_of_local,
        audit_trail=audit_trail,
        artifact_path=artifact_path,
        target_name=target_name,
        training_target_column=training_target_column,
        canonical_result_path=canonical_result_path,
    )
    latest_forecast_markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
