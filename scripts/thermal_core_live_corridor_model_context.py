#!/usr/bin/env python3
"""Model-spread context helpers for thermal-core live corridor.

These helpers only read forecast-history context and classify model-spread
availability/warnings. They do not decide corridor permissions.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence


def _read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def _lower(value: Any) -> str:
    return str(value or "").strip().lower()


def model_spread_from_history_row(row: Mapping[str, Any]) -> Optional[float]:
    range_value = row.get("model_range")
    if isinstance(range_value, Sequence) and not isinstance(range_value, (str, bytes)) and len(range_value) >= 2:
        values = [_safe_float(item) for item in range_value]
        values = [item for item in values if item is not None]
        if len(values) >= 2:
            return round(max(values) - min(values), 3)
    model_maxes = row.get("model_maxes")
    if isinstance(model_maxes, Mapping):
        values = [_safe_float(item) for item in model_maxes.values()]
        values = [item for item in values if item is not None]
        if len(values) >= 2:
            return round(max(values) - min(values), 3)
    return _safe_float(row.get("model_spread_c"), _safe_float(row.get("consensus_spread")))


def latest_model_context(
    history: Mapping[str, Any],
    *,
    icao: str,
    local_date: str,
    station_aliases: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    aliases = station_aliases or {}
    rows = history.get(icao)
    source_icao = icao
    if not isinstance(rows, list):
        for alias in aliases.get(icao, ()):
            alias_rows = history.get(alias)
            if isinstance(alias_rows, list):
                rows = alias_rows
                source_icao = alias
                break
    if not isinstance(rows, list):
        return {"status": "missing_forecast_history"}
    selected: Optional[Mapping[str, Any]] = None
    if local_date:
        for row in reversed(rows):
            if isinstance(row, Mapping) and str(row.get("date") or row.get("local_date") or "") == local_date:
                selected = row
                break
    if selected is None:
        for row in reversed(rows):
            if isinstance(row, Mapping):
                selected = row
                break
    if selected is None:
        return {"status": "missing_forecast_history_row"}
    spread = model_spread_from_history_row(selected)
    return {
        "status": "ok" if spread is not None else "missing_model_spread",
        "model_spread_c": spread,
        "model_context_date": selected.get("date") or selected.get("local_date"),
        "model_context_source": "forecast_history",
        "model_context_icao": source_icao,
        "model_count": len(selected.get("model_maxes") or {}) if isinstance(selected.get("model_maxes"), Mapping) else None,
    }


def model_context_index(
    rows: Sequence[Mapping[str, Any]],
    *,
    forecast_history_json: Path,
    fallback_json: Path | None = None,
    station_aliases: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, dict[str, Any]]:
    history = _read_json(forecast_history_json)
    if not history and fallback_json is not None and forecast_history_json != fallback_json:
        history = _read_json(fallback_json)
    if not isinstance(history, Mapping):
        return {}
    output: dict[str, dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in output:
            continue
        inline_spread = _safe_float(row.get("model_spread_c"), _safe_float(row.get("consensus_spread")))
        if inline_spread is not None:
            output[icao] = {
                "status": "ok",
                "model_spread_c": inline_spread,
                "model_context_date": row.get("local_date"),
                "model_context_source": "thermal_core_row",
                "model_count": row.get("model_count"),
            }
            continue
        output[icao] = latest_model_context(
            history,
            icao=icao,
            local_date=str(row.get("local_date") or "").strip(),
            station_aliases=station_aliases,
        )
    return output


def model_spread_gate_blockers(
    model_context: Mapping[str, Any],
    *,
    max_live_model_spread_c: float,
    warn_model_spread_c: float,
) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    status = _lower(model_context.get("status"))
    spread = _safe_float(model_context.get("model_spread_c"))
    if status != "ok" or spread is None:
        blockers.append(f"model_spread_unavailable:{status or 'missing'}")
    elif spread >= max_live_model_spread_c:
        blockers.append(f"model_spread_too_wide:{spread:.2f}c>{max_live_model_spread_c:.2f}c")
    elif spread >= warn_model_spread_c:
        warnings.append(f"model_spread_wide_warning:{spread:.2f}c")
    return blockers, warnings
