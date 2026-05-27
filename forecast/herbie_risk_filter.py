"""Shadow-only Herbie/correction risk context for station cards."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from project_paths import BASE_DIR


DEFAULT_RISK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.json"

_CACHE: Dict[Path, Tuple[float, Mapping[Tuple[str, str], list[Mapping[str, Any]]]]] = {}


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


def _load_index(path: Path) -> Mapping[Tuple[str, str], list[Mapping[str, Any]]]:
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
    indexed: Dict[Tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed.setdefault((icao, local_date), []).append(row)

    _CACHE[path] = (mtime, indexed)
    return indexed


def _sort_key(row: Mapping[str, Any]) -> tuple[int, float]:
    severity = {"high": 0, "medium": 1, "low": 2}.get(str(row.get("severity") or ""), 3)
    score = _safe_float(row.get("risk_score")) or 0.0
    return severity, -score


def risk_context_for(
    icao: str,
    local_date: str,
    *,
    target_bucket: Any = None,
    current_market_probability: Any = None,
    risk_json: Path = DEFAULT_RISK_JSON,
) -> Optional[Dict[str, Any]]:
    """Return compact card context for a Herbie/correction risk row.

    This is display-only. It must not change BUY/WAIT/NO, sizing, or execution.
    """

    key = (str(icao or "").upper(), str(local_date or ""))
    if not key[0] or not key[1]:
        return None
    rows = list(_load_index(risk_json).get(key) or [])
    if not rows:
        return None

    target = _round_half_up(target_bucket)
    if target is not None:
        target_rows = [row for row in rows if _round_half_up(row.get("bucket_c")) == target]
        if target_rows:
            rows = target_rows

    rows.sort(key=_sort_key)
    row = rows[0]
    severity = str(row.get("severity") or "low")
    row_market_probability = _safe_float(row.get("market_probability"))
    live_market_probability = _safe_float(current_market_probability)
    if (
        live_market_probability is not None
        and row_market_probability is not None
        and abs(live_market_probability - row_market_probability) >= 0.10
    ):
        return None
    return {
        "available": True,
        "mode": "shadow_only",
        "source": "herbie_risk_filter",
        "risk_json": str(risk_json),
        "icao": key[0],
        "local_date": key[1],
        "bucket_c": _round_half_up(row.get("bucket_c")),
        "market_probability": row_market_probability,
        "no_price": _safe_float(row.get("no_price")),
        "edge_pct": _safe_float(row.get("edge_pct")),
        "severity": severity,
        "risk_score": _safe_float(row.get("risk_score")),
        "action": row.get("action"),
        "action_text": row.get("action_text"),
        "short_reason": row.get("short_reason"),
        "warning_flags": list(row.get("warning_flags") or []),
        "danger_flags": list(row.get("danger_flags") or []),
        "model_disagreement_status": row.get("model_disagreement_status"),
        "bma_status": row.get("bma_status"),
        "bias_gate_status": row.get("bias_gate_status"),
    }


def money_side_context_from_risk(risk: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """Translate a risk row into a compact display-only money-side hint."""

    if not isinstance(risk, Mapping) or not risk.get("available"):
        return None
    action = str(risk.get("action") or "")
    bucket = _round_half_up(risk.get("bucket_c"))
    if action == "NO_candidate_shadow":
        return {
            "available": True,
            "mode": "shadow_only",
            "side": "NO",
            "label": "NO-кандидат",
            "bucket_c": bucket,
            "severity": risk.get("severity"),
            "reason": risk.get("short_reason") or "YES выглядит переоценённым",
        }
    if action == "avoid_yes":
        return {
            "available": True,
            "mode": "shadow_only",
            "side": "WAIT",
            "label": "WAIT",
            "bucket_c": bucket,
            "severity": risk.get("severity"),
            "reason": risk.get("short_reason") or "YES не усиливать",
        }
    if action == "watch_only":
        return {
            "available": True,
            "mode": "shadow_only",
            "side": "WAIT",
            "label": "наблюдать",
            "bucket_c": bucket,
            "severity": risk.get("severity"),
            "reason": risk.get("short_reason") or "только наблюдать",
        }
    return None
