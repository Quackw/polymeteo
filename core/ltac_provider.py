import hashlib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Optional
from zoneinfo import ZoneInfo

from core.ltac_status import ltac_status_severity, normalize_ltac_status
from project_paths import BASE_DIR
from core.project_runtime import log_event


LTAC_TZ = ZoneInfo("Europe/Istanbul")
LTAC_STATION_ID = "LTAC"
LTAC_STATION_LABEL = "LTAC Ankara"
LTAC_CURRENT_DIR = BASE_DIR / "data" / "ltac" / "current"
LTAC_CANONICAL_PUBLISHED_PATH = BASE_DIR / "data" / "live" / "ltac_published_result.json"
LTAC_PUBLISHED_INPUT_PATH = BASE_DIR / "data" / "live" / "latest_forecast_input.json"
_LTAC_FORECAST_DATE_MISMATCH_LOG_INTERVAL = timedelta(hours=1)
_LAST_FORECAST_DATE_MISMATCH_LOG_AT: Dict[str, datetime] = {}


def _target_date(target_date: Optional[date] = None) -> date:
    return target_date or datetime.now(LTAC_TZ).date()


def canonical_ltac_result_path(target_date: Optional[date] = None) -> Path:
    override = os.getenv("LTAC_PROVIDER_SOURCE_PATH")
    if override:
        return Path(override)
    day = _target_date(target_date)
    return LTAC_CURRENT_DIR / f"ltac_today_nowcast_{day.isoformat()}.json"


def _payload_forecast_date(payload: Optional[Dict]) -> Optional[str]:
    if not isinstance(payload, dict):
        return None
    for key in ("forecast_date", "local_date", "latest_obs_date_local"):
        value = payload.get(key)
        if value:
            return str(value)
    return None


def _safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _artifact_hash(existing_hash: Optional[str], artifact_path: Optional[str]) -> Optional[str]:
    if existing_hash:
        return str(existing_hash)
    if not artifact_path:
        return None
    path = Path(artifact_path)
    if not path.exists() or not path.is_file():
        return None
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except Exception:
        return None


def _prediction_timestamp(payload: Dict) -> Optional[str]:
    contract = payload.get("temperature_output_contract") or {}
    for key in ("prediction_timestamp", "as_of_local", "current_local_time"):
        value = contract.get(key) if isinstance(contract, dict) else None
        if value:
            return str(value)
        if payload.get(key):
            return str(payload.get(key))
    return None


def _build_snapshot(payload: Dict, source_path: Path) -> Dict:
    status, error_reason, status_context = normalize_ltac_status(payload)
    contract = payload.get("temperature_output_contract") or {}
    model_artifact = (
        payload.get("model_artifact_path")
        or payload.get("model_artifact")
        or contract.get("model_artifact")
    )
    snapshot = {
        "station_id": LTAC_STATION_ID,
        "station_label": LTAC_STATION_LABEL,
        "source_path": str(source_path),
        "source_kind": (
            "canonical_published_surface"
            if source_path == LTAC_CANONICAL_PUBLISHED_PATH
            else "legacy_published_latest_forecast_input"
            if source_path == LTAC_PUBLISHED_INPUT_PATH
            else "legacy_direct_today_result"
        ),
        "legacy_fallback_used": source_path != LTAC_CANONICAL_PUBLISHED_PATH,
        "status": status,
        "status_severity": ltac_status_severity(status),
        "error_reason": error_reason,
        "current_temperature_nowcast": _safe_float(payload.get("current_temperature_nowcast")),
        "predicted_daily_temperature": _safe_float(payload.get("predicted_daily_temperature"))
        if status == "success"
        else None,
        "daily_target_name": payload.get("daily_target_name") or payload.get("target_name") or "daily_tmax",
        "forecast_date": str(payload.get("forecast_date") or _target_date()),
        "prediction_timestamp": _prediction_timestamp(payload),
        "fallback_used": bool(payload.get("fallback_used")),
        "model_name": payload.get("model_name"),
        "model_version": payload.get("model_version"),
        "artifact_path": model_artifact,
        "artifact_hash": _artifact_hash(payload.get("artifact_hash"), model_artifact),
        "input_observation_cutoff": contract.get("input_observation_cutoff") or payload.get("input_observation_cutoff"),
        "input_latest_observation_used": contract.get("input_latest_observation_used") or payload.get("input_latest_observation_used"),
        "confidence": contract.get("confidence") or payload.get("confidence"),
        "publish_status": payload.get("publish_status"),
        "publish_block_reason": payload.get("publish_block_reason"),
        "fetch_failure_kind": payload.get("fetch_failure_kind"),
        "validation_reasons": payload.get("validation_reasons") or [],
        "status_context": status_context,
        "metadata_note": "live observations are used as input features; daily forecast remains model-driven",
    }
    return snapshot


def _load_payload(path: Path) -> Optional[Dict]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def _source_priority(path: Path) -> int:
    if path == LTAC_CANONICAL_PUBLISHED_PATH:
        return 3
    if path == LTAC_PUBLISHED_INPUT_PATH:
        return 2
    return 1


def _candidate_sort_key(path: Path, payload: Dict) -> tuple[str, int, float]:
    try:
        mtime = float(path.stat().st_mtime)
    except Exception:
        mtime = 0.0
    return (
        str(_payload_forecast_date(payload) or ""),
        _source_priority(path),
        mtime,
    )


def _choose_ltac_payload_source(target_date: Optional[date]) -> tuple[Path, Optional[Dict]]:
    target_day = str(_target_date(target_date))

    canonical_published_payload = _load_payload(LTAC_CANONICAL_PUBLISHED_PATH)
    if canonical_published_payload and str(
        canonical_published_payload.get("forecast_date") or canonical_published_payload.get("local_date") or ""
    ) == target_day:
        return LTAC_CANONICAL_PUBLISHED_PATH, canonical_published_payload

    published_payload = _load_payload(LTAC_PUBLISHED_INPUT_PATH)
    if published_payload and str(published_payload.get("forecast_date") or published_payload.get("local_date") or "") == target_day:
        return LTAC_PUBLISHED_INPUT_PATH, published_payload

    canonical_path = canonical_ltac_result_path(target_date)
    canonical_payload = _load_payload(canonical_path)
    if canonical_payload and str(canonical_payload.get("forecast_date") or _target_date(target_date)) == target_day:
        return canonical_path, canonical_payload

    return canonical_path, canonical_payload


def _latest_available_ltac_payload() -> tuple[Optional[Path], Optional[Dict]]:
    candidates: list[tuple[Path, Dict]] = []

    for path in (LTAC_CANONICAL_PUBLISHED_PATH, LTAC_PUBLISHED_INPUT_PATH):
        payload = _load_payload(path)
        if payload:
            candidates.append((path, payload))

    try:
        for path in LTAC_CURRENT_DIR.glob("ltac_today_nowcast_*.json"):
            payload = _load_payload(path)
            if payload:
                candidates.append((path, payload))
    except Exception:
        pass

    if not candidates:
        return None, None
    best_path, best_payload = max(candidates, key=lambda item: _candidate_sort_key(item[0], item[1]))
    return best_path, best_payload


def _build_stale_day_snapshot(payload: Dict, source_path: Path, requested_day: str) -> Dict:
    snapshot = _build_snapshot(payload, source_path)
    available_day = str(_payload_forecast_date(payload) or requested_day)
    original_status = str(snapshot.get("status") or "")
    status_context = dict(snapshot.get("status_context") or {})
    status_context.update(
        {
            "requested_forecast_date": requested_day,
            "available_forecast_date": available_day,
            "stale_original_status": original_status or None,
        }
    )
    snapshot.update(
        {
            "status": "stale",
            "status_severity": ltac_status_severity("stale"),
            "error_reason": f"forecast_date_mismatch:{available_day}->{requested_day}",
            "status_context": status_context,
            "metadata_note": "latest LTAC result exists, but it belongs to an older local day",
        }
    )
    return snapshot


def _log_snapshot(snapshot: Dict) -> None:
    error_reason = str(snapshot.get("error_reason") or "-")
    if error_reason.startswith("forecast_date_mismatch:"):
        now = datetime.now(LTAC_TZ)
        last_logged = _LAST_FORECAST_DATE_MISMATCH_LOG_AT.get(error_reason)
        if last_logged is not None and now - last_logged < _LTAC_FORECAST_DATE_MISMATCH_LOG_INTERVAL:
            return
        _LAST_FORECAST_DATE_MISMATCH_LOG_AT[error_reason] = now

    severity = snapshot.get("status_severity", "info").upper()
    log_event(
        "LTACProvider",
        f"[{severity}] event=ltac_read station=LTAC status={snapshot['status']} "
        f"publish_status={snapshot.get('publish_status') or '-'} "
        f"source_kind={snapshot.get('source_kind') or '-'} "
        f"legacy_fallback_used={str(bool(snapshot.get('legacy_fallback_used'))).lower()} "
        f"model_version={snapshot['model_version'] or '-'} "
        f"fallback_used={str(snapshot['fallback_used']).lower()} "
        f"error_reason={error_reason}",
    )


def read_ltac_model_snapshot(target_date: Optional[date] = None) -> Dict:
    source_path, payload = _choose_ltac_payload_source(target_date)
    requested_day = str(_target_date(target_date))
    if payload is None and not source_path.exists():
        stale_source_path, stale_payload = _latest_available_ltac_payload()
        if stale_payload is not None and stale_source_path is not None:
            snapshot = _build_stale_day_snapshot(stale_payload, stale_source_path, requested_day)
            _log_snapshot(snapshot)
            return snapshot
        snapshot = {
            "station_id": LTAC_STATION_ID,
            "station_label": LTAC_STATION_LABEL,
            "source_path": str(source_path),
            "source_kind": "missing",
            "legacy_fallback_used": False,
            "status": "invalid/latest_missing",
            "status_severity": ltac_status_severity("invalid/latest_missing"),
            "error_reason": "latest_missing",
            "current_temperature_nowcast": None,
            "predicted_daily_temperature": None,
            "daily_target_name": "daily_tmax",
            "forecast_date": requested_day,
            "prediction_timestamp": None,
            "fallback_used": False,
            "model_name": None,
            "model_version": None,
            "artifact_path": None,
            "artifact_hash": None,
            "input_observation_cutoff": None,
            "input_latest_observation_used": None,
            "confidence": None,
            "publish_status": None,
            "publish_block_reason": None,
            "fetch_failure_kind": None,
            "validation_reasons": [],
            "status_context": {},
            "metadata_note": "no canonical LTAC result file was found for the requested day",
        }
        _log_snapshot(snapshot)
        return snapshot

    if payload is None:
        snapshot = {
            "station_id": LTAC_STATION_ID,
            "station_label": LTAC_STATION_LABEL,
            "source_path": str(source_path),
            "source_kind": "invalid_json",
            "legacy_fallback_used": False,
            "status": "invalid/latest_missing",
            "status_severity": ltac_status_severity("invalid/latest_missing"),
            "error_reason": "invalid_json",
            "current_temperature_nowcast": None,
            "predicted_daily_temperature": None,
            "daily_target_name": "daily_tmax",
            "forecast_date": requested_day,
            "prediction_timestamp": None,
            "fallback_used": False,
            "model_name": None,
            "model_version": None,
            "artifact_path": None,
            "artifact_hash": None,
            "input_observation_cutoff": None,
            "input_latest_observation_used": None,
            "confidence": None,
            "publish_status": None,
            "publish_block_reason": None,
            "fetch_failure_kind": None,
            "validation_reasons": [],
            "status_context": {},
            "metadata_note": "LTAC result file could not be parsed",
        }
        _log_snapshot(snapshot)
        return snapshot

    snapshot = _build_snapshot(payload, source_path)
    _log_snapshot(snapshot)
    return snapshot
