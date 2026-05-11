"""Shadow-only Herbie model voice helpers for station cards."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from project_paths import BASE_DIR


DEFAULT_COMPARE_JSON = (
    BASE_DIR
    / "reports"
    / "analysis"
    / "polymeteo_2_0_herbie_model_compare_gfs_vs_gefs6_fxx72_allcities.json"
)

_CACHE: Dict[Path, Tuple[float, Mapping[Tuple[str, str], Mapping[str, Any]]]] = {}


def _safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _round_half_up(value: Any) -> Optional[int]:
    parsed = _safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def _load_index(path: Path) -> Mapping[Tuple[str, str], Mapping[str, Any]]:
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    cached = _CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    rows = payload.get("rows") if isinstance(payload, dict) else []
    indexed: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed[(icao, local_date)] = row

    _CACHE[path] = (mtime, indexed)
    return indexed


def _classify(row: Mapping[str, Any]) -> Tuple[str, str]:
    status = str(row.get("disagreement_status") or "").lower()
    bucket_delta = _safe_float(row.get("bucket_delta_left_minus_right"))
    mean_delta = _safe_float(row.get("mean_delta_left_minus_right_c"))
    abs_bucket = abs(bucket_delta) if bucket_delta is not None else None
    abs_mean = abs(mean_delta) if mean_delta is not None else None

    if status == "agree" or ((abs_bucket is not None and abs_bucket == 0) and (abs_mean is None or abs_mean <= 1.0)):
        return "ok", "confidence_flat"
    if status == "soft_disagreement" or (abs_bucket is not None and abs_bucket <= 1):
        return "watch", "confidence_flat"
    return "conflict", "confidence_down"


def model_voice_context_for(
    icao: str,
    local_date: str,
    *,
    compare_json: Path = DEFAULT_COMPARE_JSON,
) -> Optional[Dict[str, Any]]:
    """Return a compact GFS-vs-GEFS voice for a city/date.

    This is deliberately shadow-only: it produces UI context and caution flags,
    but no decision, no sizing, and no BUY/WAIT/NO influence.
    """

    key = (str(icao or "").upper(), str(local_date or ""))
    if not key[0] or not key[1]:
        return None
    row = _load_index(compare_json).get(key)
    if not row:
        return None

    left_bucket = _round_half_up(row.get("left_best_bucket_c"))
    right_bucket = _round_half_up(row.get("right_best_bucket_c"))
    if left_bucket is None or right_bucket is None:
        return None

    status, recommendation = _classify(row)
    if status == "ok":
        short_reason = "согласие моделей"
    elif status == "watch":
        short_reason = "соседний бакет, уверенность не повышать"
    else:
        short_reason = "конфликт, уверенность не повышать"

    return {
        "available": True,
        "mode": "shadow_only",
        "source": "herbie_model_compare",
        "compare_json": str(compare_json),
        "generated_at_utc": row.get("generated_at_utc"),
        "icao": key[0],
        "local_date": key[1],
        "left_label": row.get("left_label") or "GFS",
        "right_label": row.get("right_label") or "GEFS",
        "left_bucket_c": left_bucket,
        "right_bucket_c": right_bucket,
        "left_mean_tmax_c": _safe_float(row.get("left_mean_true_tmax_c")),
        "right_mean_tmax_c": _safe_float(row.get("right_mean_true_tmax_c")),
        "bucket_delta_left_minus_right": row.get("bucket_delta_left_minus_right"),
        "mean_delta_left_minus_right_c": row.get("mean_delta_left_minus_right_c"),
        "disagreement_status": row.get("disagreement_status"),
        "status": status,
        "recommendation": recommendation,
        "short_reason": short_reason,
        "caution": row.get("caution"),
    }
