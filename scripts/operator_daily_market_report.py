#!/usr/bin/env python3
from __future__ import annotations

"""Build a daily operator report from Polymeteo backtest snapshots.

This is not a trading module. It turns the day's machine snapshots into a
readable casebook draft: weather chronology, market leader changes, source
conflicts, and lessons to review.
"""

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "operator_daily_market_report.md"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "operator_daily_market_report_latest.json"


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _fmt_temp(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}°C"
    return f"{number:.1f}°C"


def _fmt_prob(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def _label_bucket(label: Any) -> Optional[float]:
    match = re.search(r"-?\d+(?:[.,]\d+)?", str(label or ""))
    if not match:
        return None
    return _safe_float(match.group(0).replace(",", "."))


def _best_market(odds: Mapping[str, Any]) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    for label, raw_prob in (odds or {}).items():
        prob = _safe_float(raw_prob)
        if prob is None:
            continue
        if abs(prob) > 1.0:
            prob /= 100.0
        if not best or prob > float(best.get("probability") or -1.0):
            best = {
                "label": str(label),
                "bucket": _label_bucket(label),
                "probability": max(0.0, min(1.0, prob)),
            }
    return best


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _latest_snapshot_date(snapshot_dir: Path) -> Optional[str]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    return paths[-1].stem if paths else None


def _snapshot_time(row: Mapping[str, Any]) -> str:
    return str(row.get("timestamp_utc") or row.get("timestamp_iso_utc") or "")


def _observed(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("observed") if isinstance(row.get("observed"), dict) else {}


def _metar(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("metar") if isinstance(row.get("metar"), dict) else {}


def _market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("market") if isinstance(row.get("market"), dict) else {}


def _signals(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("signals") if isinstance(row.get("signals"), dict) else {}


def _weather_core(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("weather_core") if isinstance(row.get("weather_core"), dict) else {}


def _core_bucket(row: Mapping[str, Any]) -> Optional[float]:
    core = _weather_core(row)
    for value in (core.get("corrected_forecast_bucket"), core.get("forecast_bucket")):
        number = _safe_float(value)
        if number is not None:
            return number
    return None


def _scenario_bucket(row: Mapping[str, Any]) -> Optional[float]:
    core = _weather_core(row)
    for value in (core.get("scenario_center_bucket"), core.get("scenario_center_c")):
        number = _safe_float(value)
        if number is not None:
            return round(number)
    return None


def _anti_guard_active(row: Mapping[str, Any]) -> bool:
    signals = _signals(row)
    if signals.get("anti_upper_neighbor_guard_active"):
        return True
    for key in ("last_signal", "best_signal"):
        payload = signals.get(key)
        if isinstance(payload, dict) and payload.get("anti_upper_neighbor_guard_active"):
            return True
    return False


def _leader(row: Mapping[str, Any]) -> Dict[str, Any]:
    market = _market(row)
    leader = market.get("market_leader") if isinstance(market.get("market_leader"), dict) else {}
    if leader:
        return {
            "label": str(leader.get("label") or ""),
            "bucket": _safe_float(leader.get("bucket")),
            "probability": _safe_float(leader.get("probability")),
        }
    return _best_market(market.get("odds") if isinstance(market.get("odds"), dict) else {})


def _compact_leader(leader: Mapping[str, Any]) -> str:
    label = str(leader.get("label") or "").strip()
    bucket = _safe_float(leader.get("bucket"))
    if not label and bucket is not None:
        label = _fmt_temp(bucket)
    elif label and "°C" not in label and "≤" not in label and "≥" not in label:
        label = f"{label}°C"
    return f"{label or 'n/a'} {_fmt_prob(leader.get('probability'))}"


def _market_changes(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    changes: List[Dict[str, Any]] = []
    previous_key: Optional[Tuple[str, Optional[float]]] = None
    for row in rows:
        leader = _leader(row)
        if not leader:
            continue
        key = (str(leader.get("label") or ""), _safe_float(leader.get("bucket")))
        if key == previous_key:
            continue
        changes.append(
            {
                "local_time": row.get("local_time"),
                "leader_label": leader.get("label"),
                "leader_bucket": leader.get("bucket"),
                "probability": leader.get("probability"),
            }
        )
        previous_key = key
    return changes


def _temperature_points(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    points: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        metar = _metar(row)
        observed = _observed(row)
        current = _safe_float(metar.get("temp"))
        day_max = _safe_float(observed.get("day_max"))
        key = (row.get("local_time"), current, day_max)
        if key in seen:
            continue
        seen.add(key)
        points.append(
            {
                "local_time": row.get("local_time"),
                "current_temp_c": current,
                "raw_temp_c": _safe_float(metar.get("raw_temp")),
                "day_max_c": day_max,
                "day_state": (_signals(row).get("day_state") or _weather_core(row).get("day_state")),
            }
        )
    if len(points) <= 7:
        return points
    keep_indexes = {0, len(points) - 1}
    max_idx = max(range(len(points)), key=lambda idx: _safe_float(points[idx].get("day_max_c")) or -99)
    keep_indexes.add(max_idx)
    step = max(1, len(points) // 4)
    keep_indexes.update(range(0, len(points), step))
    return [points[idx] for idx in sorted(keep_indexes)]


def build_operator_daily_report_payload(snapshot_dir: Path, *, date: Optional[str] = None) -> Dict[str, Any]:
    target_date = date or _latest_snapshot_date(snapshot_dir)
    if not target_date:
        return {"status": "no_snapshots", "date": date, "cities": []}
    path = snapshot_dir / f"{target_date}.jsonl"
    rows = sorted(_iter_jsonl(path), key=_snapshot_time)
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        if icao:
            grouped[icao].append(row)

    cities: List[Dict[str, Any]] = []
    for icao, city_rows in sorted(grouped.items()):
        first = city_rows[0]
        latest = city_rows[-1]
        observed_latest = _observed(latest)
        metar_latest = _metar(latest)
        leaders = _market_changes(city_rows)
        temp_points = _temperature_points(city_rows)
        raw_touch_count = sum(1 for row in city_rows if (row.get("raw_metar_touch") or {}).get("active"))
        anti_guard_count = sum(1 for row in city_rows if _anti_guard_active(row))
        conflict_count = sum(
            1
            for row in city_rows
            if (_signals(row).get("market_leader_conflict") or (row.get("raw_metar_touch") or {}).get("active"))
        )
        day_max_values = [
            value
            for value in (_safe_float(_observed(row).get("day_max")) for row in city_rows)
            if value is not None
        ]
        max_day = max(day_max_values) if day_max_values else None
        latest_leader = _leader(latest)
        cities.append(
            {
                "icao": icao,
                "city": latest.get("city") or first.get("city") or icao,
                "snapshot_count": len(city_rows),
                "first_local_time": first.get("local_time"),
                "last_local_time": latest.get("local_time"),
                "latest_current_temp_c": _safe_float(metar_latest.get("temp")),
                "latest_raw_temp_c": _safe_float(metar_latest.get("raw_temp")),
                "max_day_c": max_day,
                "truth_bucket": _safe_float(observed_latest.get("temperature_truth_bucket") or observed_latest.get("market_reference_bucket")),
                "truth_status": observed_latest.get("temperature_truth_status") or observed_latest.get("market_reference_status"),
                "latest_forecast_c": _safe_float((_weather_core(latest) or {}).get("corrected_forecast_max_c") or (_weather_core(latest) or {}).get("forecast_max_c") or (latest.get("forecast") or {}).get("final_max")),
                "latest_core_bucket": _core_bucket(latest),
                "latest_scenario_bucket": _scenario_bucket(latest),
                "latest_day_state": _signals(latest).get("day_state") or _weather_core(latest).get("day_state"),
                "latest_boundary_risk": _signals(latest).get("boundary_risk_status") or _weather_core(latest).get("boundary_risk_status"),
                "latest_market_leader": latest_leader,
                "market_changes": leaders[:12],
                "temperature_points": temp_points,
                "raw_metar_touch_count": raw_touch_count,
                "anti_guard_count": anti_guard_count,
                "conflict_count": conflict_count,
            }
        )
    return {
        "status": "ok",
        "date": target_date,
        "snapshot_path": str(path),
        "snapshot_count": len(rows),
        "city_count": len(cities),
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "cities": cities,
    }


def render_report(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Operator Daily Market Report",
        "",
        f"- Date: `{payload.get('date')}`",
        f"- Snapshots: `{payload.get('snapshot_count')}`",
        f"- Cities: `{payload.get('city_count')}`",
        "- Mode: report-only; no trading decisions are changed.",
        "",
    ]
    for city in payload.get("cities") or []:
        leader = city.get("latest_market_leader") if isinstance(city.get("latest_market_leader"), dict) else {}
        lines.extend(
            [
                f"## {city.get('city')} / {city.get('icao')}",
                "",
                (
                    f"- Погода: сейчас `{_fmt_temp(city.get('latest_current_temp_c'))}`, "
                    f"raw `{_fmt_temp(city.get('latest_raw_temp_c'))}`, максимум дня `{_fmt_temp(city.get('max_day_c'))}`, "
                    f"статус `{city.get('truth_status')}`."
                ),
                (
                    f"- Ядро: прогноз `{_fmt_temp(city.get('latest_forecast_c'))}`, "
                    f"core bucket `{_fmt_temp(city.get('latest_core_bucket'))}`, "
                    f"scenario `{_fmt_temp(city.get('latest_scenario_bucket'))}`, "
                    f"режим `{city.get('latest_day_state')}`, boundary `{city.get('latest_boundary_risk')}`."
                ),
                f"- Рынок сейчас: `{_compact_leader(leader)}`; итоговый/референс бакет `{_fmt_temp(city.get('truth_bucket'))}`.",
                f"- Конфликты/raw/anti-guard: `{city.get('conflict_count')}` / `{city.get('raw_metar_touch_count')}` / `{city.get('anti_guard_count')}`.",
                "",
                "### Хронология погоды",
            ]
        )
        for point in city.get("temperature_points") or []:
            lines.append(
                f"- `{point.get('local_time')}`: T `{_fmt_temp(point.get('current_temp_c'))}`, "
                f"raw `{_fmt_temp(point.get('raw_temp_c'))}`, day max `{_fmt_temp(point.get('day_max_c'))}`, "
                f"режим `{point.get('day_state')}`."
            )
        lines.extend(["", "### Хронология рынка"])
        changes = city.get("market_changes") or []
        if not changes:
            lines.append("- Нет котировок/лидера в snapshots.")
        for change in changes:
            label = change.get("leader_label") or _fmt_temp(change.get("leader_bucket"))
            lines.append(f"- `{change.get('local_time')}`: лидер `{label}` `{_fmt_prob(change.get('probability'))}`.")
        lines.extend(["", "### Вывод для урока"])
        if city.get("anti_guard_count"):
            lines.append("- Проверить anti-upper-neighbor: фильтр сработал, нужно сравнить с финальным бакетом.")
        elif city.get("raw_metar_touch_count"):
            lines.append("- Проверить raw METAR touch: был ли верхний бакет ранним подтверждением или ложной тревогой.")
        elif str(city.get("latest_day_state") or "").upper() in {"PEAK_LOCKED", "PAST_PEAK", "STALLING"}:
            lines.append("- Главный урок: после замедления/пика не покупать верхнего соседа без нового подтверждения температуры.")
        else:
            lines.append("- Главный урок: сравнить темп прогрева с движением лидера рынка и финальным бакетом.")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def run_operator_daily_market_report(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    date: Optional[str] = None,
) -> Dict[str, Any]:
    payload = build_operator_daily_report_payload(snapshot_dir, date=date)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "status": payload.get("status"),
        "date": payload.get("date"),
        "snapshot_count": payload.get("snapshot_count"),
        "city_count": payload.get("city_count"),
        "report_path": str(report_path),
        "json_path": str(json_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--date", default=None)
    args = parser.parse_args()
    result = run_operator_daily_market_report(
        snapshot_dir=args.snapshot_dir,
        report_path=args.report,
        json_path=args.json,
        date=args.date,
    )
    print(
        "operator_daily_market_report "
        f"status={result.get('status')} date={result.get('date')} "
        f"cities={result.get('city_count')} report={result.get('report_path')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
