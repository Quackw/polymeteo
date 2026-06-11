from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from scripts.signal_alerter_market_context import _ensure_market_label_unit, _numeric_outcome


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def load_day_state(path: Path) -> Dict[str, Any]:
    payload = read_json(path)
    return payload if isinstance(payload, dict) else {}


def load_signal_context(path: Path) -> Dict[str, Mapping[str, Any]]:
    payload = read_json(path)
    if not isinstance(payload, Mapping):
        return {}
    rows = payload.get("cities")
    if not isinstance(rows, list):
        return {}
    contexts: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or row.get("station") or "").strip().upper()
        if icao:
            contexts[icao] = row
    return contexts


def merge_station_and_signal_context(
    station_payload: Mapping[str, Any],
    signal_context: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    if not isinstance(signal_context, Mapping):
        return dict(station_payload)
    merged = dict(station_payload)
    for key in (
        "target_strike",
        "market_strike",
        "market_implied_prob",
        "bot_true_prob",
        "quant_memory_probability_pct",
        "history_matches",
        "edge_pct",
        "live_odds",
        "odds",
        "raw_tmr_odds",
        "last_signal_snapshot",
        "best_signal_snapshot",
    ):
        if key in signal_context and merged.get(key) in (None, "", {}, []):
            merged[key] = signal_context.get(key)

    if merged.get("target_strike") in (None, ""):
        contract_target = _numeric_outcome(signal_context.get("contract_label"))
        merged["target_strike"] = contract_target or signal_context.get("next_level_target_c")
    if merged.get("market_implied_prob") in (None, ""):
        merged["market_implied_prob"] = signal_context.get("market_prob")
    if merged.get("bot_true_prob") in (None, ""):
        merged["bot_true_prob"] = signal_context.get("our_prob")
    if merged.get("live_odds") in (None, {}, []):
        label = signal_context.get("contract_label")
        market_prob = signal_context.get("market_prob")
        if label not in (None, "") and market_prob not in (None, ""):
            merged["live_odds"] = {_ensure_market_label_unit(label): market_prob}
    merged["signal_context"] = dict(signal_context)
    return merged
