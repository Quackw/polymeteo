#!/usr/bin/env python3
from __future__ import annotations

"""
Nightly dynamic ensemble weight calculator.

Reads enriched `data/source_verification.jsonl`, calculates per-city/per-model
MAE from `models_performance`, and writes `data/model_weights.json`.

The output is shadow-safe and intentionally conservative: when a city has too
few enriched rows, it writes equal fallback weights instead of overfitting a
one-day lucky model.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_model_performance_analyzer import normalize_model_family
from project_paths import BASE_DIR, data_file


SOURCE_PATH = BASE_DIR / "data" / "source_verification.jsonl"
OUTPUT_PATH = BASE_DIR / "data" / "model_weights.json"
FORECAST_HISTORY_PATH = BASE_DIR / "forecast_history.json"
DAY_STATE_PATH = data_file("day_state.json")

DEFAULT_CORE_MODELS = ("ecmwf_ifs025", "gfs_seamless", "icon_seamless")
DEFAULT_WINDOW_DAYS = 7
DEFAULT_MIN_MODEL_ROWS = 3
DEFAULT_POWER = 2.0
DEFAULT_MAE_FLOOR_C = 0.35


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?", "nan", "NaN"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed_date = date.fromisoformat(text[:10])
        except ValueError:
            return None
        parsed = datetime.combine(parsed_date, time(12, 0), tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _row_datetime(row: Mapping[str, Any]) -> Optional[datetime]:
    return _parse_dt(row.get("issued_at_utc")) or _parse_dt(row.get("date_local"))


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _latest_model_universe_by_city() -> Dict[str, List[str]]:
    universe: Dict[str, List[str]] = {}
    history = _load_json(FORECAST_HISTORY_PATH)
    if isinstance(history, Mapping):
        for icao, rows in history.items():
            if not isinstance(rows, list):
                continue
            for row in reversed(rows):
                if not isinstance(row, Mapping):
                    continue
                model_maxes = row.get("model_maxes")
                if not isinstance(model_maxes, Mapping):
                    continue
                families = [normalize_model_family(key) for key in model_maxes if normalize_model_family(key)]
                if families:
                    universe[str(icao).upper()] = sorted(set(families))
                    break

    day_state = _load_json(DAY_STATE_PATH)
    if isinstance(day_state, Mapping):
        for icao in day_state:
            universe.setdefault(str(icao).upper(), list(DEFAULT_CORE_MODELS))
    return universe


def _equal_weights(families: Iterable[str]) -> Dict[str, float]:
    ordered = sorted({normalize_model_family(item) for item in families if normalize_model_family(item)})
    if not ordered:
        ordered = list(DEFAULT_CORE_MODELS)
    raw = {family: round(1.0 / len(ordered), 6) for family in ordered}
    raw[ordered[-1]] = round(raw[ordered[-1]] + (1.0 - sum(raw.values())), 6)
    return raw


def _iew_weights(mae_by_model: Mapping[str, float], *, power: float, mae_floor_c: float) -> Dict[str, float]:
    scores: Dict[str, float] = {}
    for family, mae in mae_by_model.items():
        value = _safe_float(mae)
        if value is None or value < 0:
            continue
        scores[family] = (1.0 / max(value, mae_floor_c)) ** power
    total = sum(scores.values())
    if total <= 0:
        return {}
    ordered = sorted(scores)
    weights = {family: round(scores[family] / total, 6) for family in ordered}
    weights[ordered[-1]] = round(weights[ordered[-1]] + (1.0 - sum(weights.values())), 6)
    return weights


def build_weights(
    rows: Sequence[Mapping[str, Any]],
    *,
    window_days: int,
    min_model_rows: int,
    power: float,
    mae_floor_c: float,
    as_of: Optional[datetime] = None,
) -> Dict[str, Any]:
    as_of = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = as_of.timestamp() - (int(window_days) * 86400)
    errors: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    enriched_rows_by_city: Dict[str, int] = defaultdict(int)

    for row in rows:
        row_dt = _row_datetime(row)
        if row_dt is None or row_dt.timestamp() < cutoff:
            continue
        icao = str(row.get("icao") or row.get("station") or "").strip().upper()
        if not icao:
            continue
        models_performance = row.get("models_performance")
        if not isinstance(models_performance, Mapping) or not models_performance:
            continue
        enriched_rows_by_city[icao] += 1
        for model_name, payload in models_performance.items():
            if not isinstance(payload, Mapping):
                continue
            err = _safe_float(payload.get("err") or payload.get("abs_error") or payload.get("mae"))
            family = normalize_model_family(model_name)
            if family and err is not None and err >= 0:
                errors[icao][family].append(float(err))

    universe = _latest_model_universe_by_city()
    all_cities = sorted(set(universe) | set(errors))
    stations: Dict[str, Dict[str, Any]] = {}

    for icao in all_cities:
        city_errors = errors.get(icao, {})
        mae_by_model = {
            family: round(sum(values) / len(values), 6)
            for family, values in sorted(city_errors.items())
            if values
        }
        enough_history = bool(mae_by_model) and all(len(city_errors.get(family, [])) >= min_model_rows for family in mae_by_model)
        if enough_history:
            weights = _iew_weights(mae_by_model, power=power, mae_floor_c=mae_floor_c)
            fallback_required = False
            reason_codes: List[str] = []
        else:
            weights = _equal_weights(universe.get(icao) or DEFAULT_CORE_MODELS)
            fallback_required = True
            reason_codes = ["insufficient_models_performance_history"]

        stations[icao] = {
            "weights": weights,
            "weight_sum": round(sum(weights.values()), 6),
            "fallback_required": fallback_required,
            "quality_flag": "equal_weight_fallback" if fallback_required else "iew_weighted_candidate",
            "reason_codes": reason_codes,
            "window_days": int(window_days),
            "min_model_rows": int(min_model_rows),
            "sample_rows": int(enriched_rows_by_city.get(icao, 0)),
            "model_count": len(weights),
            "mae_by_model": mae_by_model,
            "samples_by_model": {family: len(values) for family, values in sorted(city_errors.items())},
        }

    return {
        "version": "nightly_iew_v1",
        "generated_at_utc": as_of.isoformat(),
        "source_path": str(SOURCE_PATH),
        "active_window_days": int(window_days),
        "config": {
            "method": "inverse_error_weighting",
            "power": float(power),
            "mae_floor_c": float(mae_floor_c),
            "min_model_rows": int(min_model_rows),
            "fallback": "equal_weights",
        },
        "stations": stations,
        "station_count": len(stations),
        "fallback_station_count": sum(1 for payload in stations.values() if payload.get("fallback_required")),
    }


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calculate nightly model weights from enriched source verification rows.")
    parser.add_argument("--source", type=Path, default=SOURCE_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--window-days", type=int, default=DEFAULT_WINDOW_DAYS)
    parser.add_argument("--min-model-rows", type=int, default=DEFAULT_MIN_MODEL_ROWS)
    parser.add_argument("--power", type=float, default=DEFAULT_POWER)
    parser.add_argument("--mae-floor-c", type=float, default=DEFAULT_MAE_FLOOR_C)
    parser.add_argument("--dry-run", action="store_true", help="Print summary without writing model_weights.json.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    rows = _load_jsonl(args.source)
    artifact = build_weights(
        rows,
        window_days=args.window_days,
        min_model_rows=args.min_model_rows,
        power=args.power,
        mae_floor_c=args.mae_floor_c,
    )
    if not args.dry_run:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        "calculate_weights "
        f"stations={artifact['station_count']} fallback={artifact['fallback_station_count']} "
        f"window_days={artifact['active_window_days']} output={args.output if not args.dry_run else 'DRY_RUN'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
