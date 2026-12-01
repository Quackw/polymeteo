from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from core.ltac_status import normalize_ltac_status


SURFACE_NAME = "ltac_published_result"
SURFACE_VERSION = "ltac_published_result_v1"
STATION_LABEL = "LTAC Ankara"


def _prediction_timestamp(payload: Dict) -> Optional[str]:
    contract = payload.get("temperature_output_contract") or {}
    for key in ("prediction_timestamp", "as_of_local", "current_local_time"):
        if isinstance(contract, dict) and contract.get(key):
            return str(contract[key])
        if payload.get(key):
            return str(payload[key])
    return None


def _canonical_state(payload: Dict, normalized_status: str) -> str:
    publish_status = payload.get("publish_status")
    if publish_status == "published" and normalized_status == "success":
        return "fresh_published"
    if publish_status == "blocked":
        return "status_only_published"
    return "unpublished"


def build_canonical_ltac_surface(
    payload: Dict,
    *,
    published_at: datetime,
    source_payload_kind: str,
    canonical_path: Path,
    legacy_payload_path: Path,
    report_path: Path,
    direct_today_result_path: Optional[Path] = None,
    live_today_view_path: Optional[Path] = None,
    live_features_path: Optional[Path] = None,
) -> Dict[str, object]:
    normalized_status, error_reason, _context = normalize_ltac_status(payload)
    prediction_timestamp = _prediction_timestamp(payload)
    canonical_state = _canonical_state(payload, normalized_status)
    publish_status = payload.get("publish_status") or ("published" if normalized_status == "success" else "blocked")
    publish_eligible = normalized_status == "success" and publish_status == "published"

    surface = dict(payload)
    surface.update(
        {
            "surface_name": SURFACE_NAME,
            "surface_version": SURFACE_VERSION,
            "station_label": payload.get("station_label") or STATION_LABEL,
            "context_id": payload.get("station_id") or "LTAC",
            "generated_at": prediction_timestamp or payload.get("as_of_local"),
            "published_at": published_at.isoformat(),
            "status": normalized_status,
            "publish_status": publish_status,
            "publish_eligible": publish_eligible,
            "canonical_state": canonical_state,
            "error_reason": error_reason or payload.get("failure_reason") or payload.get("publish_block_reason"),
            "source_freshness": {
                "live_data_status": payload.get("live_data_status"),
                "latest_obs_local": payload.get("latest_obs_local"),
                "latest_obs_date_local": payload.get("latest_obs_date_local"),
                "today_rows": payload.get("today_rows"),
                "fetch_failure_kind": payload.get("fetch_failure_kind"),
                "validation_reasons": payload.get("validation_reasons") or [],
            },
            "model_result_summary": {
                "current_temperature_nowcast": payload.get("current_temperature_nowcast"),
                "predicted_daily_temperature": payload.get("predicted_daily_temperature"),
                "daily_target_name": payload.get("daily_target_name") or payload.get("target_name") or "daily_tmax",
                "confidence": (
                    (payload.get("temperature_output_contract") or {}).get("confidence")
                    if isinstance(payload.get("temperature_output_contract"), dict)
                    else None
                )
                or payload.get("confidence"),
                "uncertainty_interval_c": (
                    (payload.get("temperature_output_contract") or {}).get("uncertainty_interval_c")
                    if isinstance(payload.get("temperature_output_contract"), dict)
                    else None
                ),
            },
            "model_identity": {
                "model_name": payload.get("model_name"),
                "model_version": payload.get("model_version"),
                "artifact_path": payload.get("model_artifact_path") or payload.get("model_artifact"),
                "artifact_hash": payload.get("artifact_hash"),
                "fallback_used": bool(payload.get("fallback_used")),
                "inference_status": payload.get("inference_status"),
                "inference_path": payload.get("inference_path"),
            },
            "supporting_artifacts": {
                "canonical_surface_path": str(canonical_path),
                "legacy_payload_path": str(legacy_payload_path),
                "latest_forecast_report_path": str(report_path),
                "direct_today_result_path": str(direct_today_result_path) if direct_today_result_path else None,
                "live_today_view_path": str(live_today_view_path) if live_today_view_path else None,
                "live_features_path": str(live_features_path) if live_features_path else None,
                "source_payload_kind": source_payload_kind,
            },
            "legacy_contract": {
                "latest_forecast_input_path": str(legacy_payload_path),
                "is_legacy_mirror": True,
            },
        }
    )
    return surface
