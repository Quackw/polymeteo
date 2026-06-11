"""Status-only payload helpers for LTAC expected-output publishing.

These helpers build in-memory payloads and markdown lines only. They do not
write files, publish canonical surfaces, append history, or clear runtime
artifacts.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple


def empty_temperature_output_contract(
    *,
    forecast_date: str,
    prediction_timestamp: str,
    status: str,
    target_name: str,
    training_target_column: str,
    artifact_path: str | None = None,
) -> Dict[str, object]:
    return {
        "forecast_product": "daily_temperature_forecast",
        "current_temperature_nowcast": None,
        "predicted_daily_temperature": None,
        "predicted_daily_max_temperature": None,
        "predicted_temperature": None,
        "target_name": target_name,
        "daily_target_name": target_name,
        "training_target_column": training_target_column,
        "forecast_date": forecast_date,
        "prediction_timestamp": prediction_timestamp,
        "status": status,
        "fallback_used": False,
        "model_name": None,
        "model_version": None,
        "model_artifact": artifact_path,
        "artifact_path": artifact_path,
        "artifact_hash": None,
        "input_observation_cutoff": None,
        "confidence": None,
        "uncertainty_interval_c": None,
    }


def build_live_status_only_payload(
    today_status: Dict[str, object],
    as_of_local: datetime,
    *,
    target_name: str,
    training_target_column: str,
) -> Tuple[Dict[str, object], str]:
    publish_block_reason = f"live_data_status:{today_status['status']}"
    forecast_date = str(as_of_local.date())
    payload = {
        "station_id": "LTAC",
        "local_date": forecast_date,
        "as_of_local": as_of_local.isoformat(),
        "live_data_status": today_status["status"],
        "publish_status": "blocked",
        "publish_block_reason": publish_block_reason,
        "forecast_product": "daily_temperature_forecast",
        "target_name": target_name,
        "daily_target_name": target_name,
        "training_target_column": training_target_column,
        "forecast_date": forecast_date,
        "current_temperature_nowcast": (
            None if today_status.get("latest_obs_local") is None else None
        ),
        "latest_obs_local": today_status.get("latest_obs_local"),
        "latest_obs_date_local": today_status.get("latest_obs_date_local"),
        "today_rows": today_status.get("today_rows"),
        "validation_reasons": today_status.get("reasons", []),
        "validation_checks": today_status.get("validation_checks", {}),
        "quarantine_mode": today_status.get("quarantine_mode", False),
        "quarantine_staging_path": today_status.get("quarantine_staging_path"),
        "fetch_failure_kind": today_status.get("fetch_failure_kind"),
        "temperature_output_contract": empty_temperature_output_contract(
            forecast_date=forecast_date,
            prediction_timestamp=as_of_local.isoformat(),
            status=today_status["status"],
            target_name=target_name,
            training_target_column=training_target_column,
        ),
        "message": "Fresh LTAC live observations for the current local day are unavailable, so no today forecast was published.",
    }
    return payload, publish_block_reason


def live_status_only_markdown_lines(
    today_status: Dict[str, object],
    as_of_local: datetime,
    *,
    publish_block_reason: str,
    canonical_result_path: Path,
) -> List[str]:
    return [
        "# LTAC Latest Forecast",
        "",
        f"- As of local time: `{as_of_local.strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Live data status: `{today_status['status']}`",
        "- Forecast publish status: `skipped`",
        f"- Latest available observation: `{today_status.get('latest_obs_local')}`",
        f"- Latest available observation date: `{today_status.get('latest_obs_date_local')}`",
        f"- Today rows available: `{today_status.get('today_rows')}`",
        f"- Validation reasons: `{today_status.get('reasons', [])}`",
        f"- Quarantine mode: `{today_status.get('quarantine_mode', False)}`",
        f"- Quarantine staging artifact: `{today_status.get('quarantine_staging_path')}`",
        f"- Fetch failure kind: `{today_status.get('fetch_failure_kind')}`",
        f"- Publish block reason: `{publish_block_reason}`",
        f"- Canonical LTAC surface: `{canonical_result_path}`",
        "",
        "## Guard",
        "- The pipeline refused to publish `current_day_observations_today.csv` and today forecast artifacts from stale, partial, or missing live data.",
        "- A new forecast will be published only after fresh LTAC observations for the current local date arrive.",
    ]


def build_inference_status_only_payload(
    status: str,
    reason: str,
    as_of_local: datetime,
    *,
    audit_trail: Dict[str, object],
    artifact_path: str | None,
    target_name: str,
    training_target_column: str,
) -> Dict[str, object]:
    forecast_date = str(as_of_local.date())
    output_contract = empty_temperature_output_contract(
        forecast_date=forecast_date,
        prediction_timestamp=as_of_local.isoformat(),
        status=status,
        target_name=target_name,
        training_target_column=training_target_column,
        artifact_path=artifact_path,
    )
    return {
        "station_id": "LTAC",
        "local_date": forecast_date,
        "as_of_local": as_of_local.isoformat(),
        "live_data_status": "fresh_today_data",
        "publish_status": "blocked",
        "publish_block_reason": reason,
        "forecast_product": "daily_temperature_forecast",
        "inference_status": status,
        "failure_reason": reason,
        "current_temperature_nowcast": None,
        "model_artifact_path": artifact_path,
        "fallback_used": False,
        "audit_trail": audit_trail,
        "target_name": target_name,
        "daily_target_name": target_name,
        "training_target_column": training_target_column,
        "forecast_date": forecast_date,
        "temperature_output_contract": output_contract,
        "message": "Live observations are available, but model inference did not complete. No model-driven forecast was published.",
    }


def inference_status_only_markdown_lines(
    status: str,
    reason: str,
    as_of_local: datetime,
    *,
    audit_trail: Dict[str, object],
    artifact_path: str | None,
    target_name: str,
    training_target_column: str,
    canonical_result_path: Path,
) -> List[str]:
    return [
        "# LTAC Latest Forecast",
        "",
        f"- As of local time: `{as_of_local.strftime('%Y-%m-%d %H:%M %z')}`",
        "- Forecast publish status: `skipped`",
        f"- Live data status: `fresh_today_data`",
        f"- Inference status: `{status}`",
        f"- Failure reason: `{reason}`",
        f"- Model artifact path: `{artifact_path}`",
        f"- Temperature target name: `{target_name}` (training column `{training_target_column}`)",
        "- Fallback used: `False`",
        f"- Publish block reason: `{reason}`",
        f"- Canonical LTAC surface: `{canonical_result_path}`",
        "",
        "## Model Audit",
        f"- Audit trail: `{audit_trail}`",
        "",
        "## Guard",
        "- The pipeline refused to publish a forecast that was not produced by serialized LTAC model artifacts.",
        "- Live observations remain available as inputs, but no fresh model forecast was emitted.",
    ]
