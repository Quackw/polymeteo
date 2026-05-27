#!/usr/bin/env python3
from __future__ import annotations

"""Daily card-vs-outcome scoreboard for Polymeteo.

Report-only layer. It summarizes what the operator card was effectively saying
per city: weather-core bucket, scenario center, market leader, anti-guard, raw
METAR conflicts, and the latest available WU/market-reference outcome.
"""

import argparse
import csv
import json
import math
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
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "card_signal_scoreboard.md"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "card_signal_scoreboard_latest.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "card_signal_scoreboard.csv"


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_bucket(value: Any) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    return float(math.floor(number + 0.5))


def fmt_temp(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}C"
    return f"{number:.1f}C"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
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


def latest_snapshot_date(snapshot_dir: Path) -> Optional[str]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    return paths[-1].stem if paths else None


def snapshot_time(row: Mapping[str, Any]) -> str:
    return str(row.get("timestamp_utc") or row.get("timestamp_iso_utc") or "")


def observed(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("observed") if isinstance(row.get("observed"), dict) else {}


def forecast(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("forecast") if isinstance(row.get("forecast"), dict) else {}


def market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("market") if isinstance(row.get("market"), dict) else {}


def signals(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("signals") if isinstance(row.get("signals"), dict) else {}


def weather_core(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("weather_core") if isinstance(row.get("weather_core"), dict) else {}


def truth_bucket(row: Mapping[str, Any]) -> Optional[float]:
    obs = observed(row)
    wc = weather_core(row)
    truth = wc.get("truth") if isinstance(wc.get("truth"), dict) else {}
    for value in (
        truth.get("bucket"),
        obs.get("temperature_truth_bucket"),
        obs.get("market_reference_bucket"),
    ):
        number = safe_float(value)
        if number is not None:
            return number
    return None


def truth_status(row: Mapping[str, Any]) -> str:
    obs = observed(row)
    wc = weather_core(row)
    truth = wc.get("truth") if isinstance(wc.get("truth"), dict) else {}
    return str(
        truth.get("status")
        or obs.get("temperature_truth_contract_status")
        or obs.get("temperature_truth_status")
        or obs.get("market_reference_status")
        or ""
    )


def market_leader(row: Mapping[str, Any]) -> Dict[str, Any]:
    leader = market(row).get("market_leader")
    if isinstance(leader, dict) and leader:
        return {
            "label": leader.get("label"),
            "bucket": safe_float(leader.get("bucket")),
            "probability": safe_float(leader.get("probability")),
        }
    odds = market(row).get("odds")
    if not isinstance(odds, dict):
        return {}
    best: Dict[str, Any] = {}
    for label, raw_prob in odds.items():
        prob = safe_float(raw_prob)
        if prob is None:
            continue
        if abs(prob) > 1.0:
            prob /= 100.0
        if not best or prob > float(best.get("probability") or -1.0):
            best = {"label": str(label), "bucket": label_bucket(label), "probability": prob}
    return best


def label_bucket(label: Any) -> Optional[float]:
    import re

    match = re.search(r"-?\d+(?:[.,]\d+)?", str(label or ""))
    if not match:
        return None
    return safe_float(match.group(0).replace(",", "."))


def core_pick(row: Mapping[str, Any]) -> Optional[float]:
    wc = weather_core(row)
    for value in (
        wc.get("corrected_forecast_bucket"),
        wc.get("forecast_bucket"),
        round_bucket(forecast(row).get("final_max")),
    ):
        number = safe_float(value)
        if number is not None:
            return number
    return None


def scenario_pick(row: Mapping[str, Any]) -> Optional[float]:
    wc = weather_core(row)
    for value in (wc.get("scenario_center_bucket"), round_bucket(wc.get("scenario_center_c"))):
        number = safe_float(value)
        if number is not None:
            return number
    return None


def target_bucket(row: Mapping[str, Any]) -> Optional[float]:
    sig = signals(row)
    label = sig.get("contract_label") or market(row).get("predicted_contract")
    return label_bucket(label)


def anti_guard_active(row: Mapping[str, Any]) -> bool:
    sig = signals(row)
    if sig.get("anti_upper_neighbor_guard_active"):
        return True
    for key in ("last_signal", "best_signal"):
        payload = sig.get(key)
        if isinstance(payload, dict) and payload.get("anti_upper_neighbor_guard_active"):
            return True
    return False


def build_city_row(icao: str, city_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    latest = sorted(city_rows, key=snapshot_time)[-1]
    first = sorted(city_rows, key=snapshot_time)[0]
    leader = market_leader(latest)
    final_bucket = truth_bucket(latest)
    weather_pick = core_pick(latest)
    scenario = scenario_pick(latest)
    leader_bucket = safe_float(leader.get("bucket"))
    raw_touch_count = sum(1 for row in city_rows if (row.get("raw_metar_touch") or {}).get("active"))
    anti_count = sum(1 for row in city_rows if anti_guard_active(row))
    conflict_count = sum(
        1
        for row in city_rows
        if signals(row).get("market_leader_conflict") or (row.get("raw_metar_touch") or {}).get("active")
    )
    flags: List[str] = []
    if weather_pick is not None and final_bucket is not None:
        if weather_pick > final_bucket:
            flags.append("core_overheat")
        elif weather_pick < final_bucket:
            flags.append("core_cold_bias")
    if scenario is not None and final_bucket is not None and scenario > final_bucket:
        flags.append("scenario_overheat")
    if leader_bucket is not None and final_bucket is not None and leader_bucket > final_bucket:
        flags.append("market_upper_trap")
    if raw_touch_count:
        flags.append("raw_metar_watch")
    if anti_count:
        flags.append("anti_guard_used")
    if not flags:
        flags.append("clean_or_learning")

    exact_core_hit = bool(weather_pick is not None and final_bucket is not None and abs(weather_pick - final_bucket) < 0.01)
    scenario_hit = bool(scenario is not None and final_bucket is not None and abs(scenario - final_bucket) < 0.01)
    market_hit = bool(leader_bucket is not None and final_bucket is not None and abs(leader_bucket - final_bucket) < 0.01)
    return {
        "icao": icao,
        "city": latest.get("city") or first.get("city") or icao,
        "local_date": latest.get("local_date"),
        "first_local_time": first.get("local_time"),
        "last_local_time": latest.get("local_time"),
        "snapshot_count": len(city_rows),
        "weather_core_bucket": weather_pick,
        "scenario_center_bucket": scenario,
        "target_bucket": target_bucket(latest),
        "market_leader_label": leader.get("label"),
        "market_leader_bucket": leader_bucket,
        "market_leader_probability": leader.get("probability"),
        "final_bucket": final_bucket,
        "truth_status": truth_status(latest),
        "latest_day_state": signals(latest).get("day_state") or weather_core(latest).get("day_state"),
        "latest_boundary_risk": signals(latest).get("boundary_risk_status") or weather_core(latest).get("boundary_risk_status"),
        "core_exact_hit": exact_core_hit,
        "scenario_exact_hit": scenario_hit,
        "market_leader_exact_hit": market_hit,
        "raw_metar_touch_count": raw_touch_count,
        "anti_guard_count": anti_count,
        "conflict_count": conflict_count,
        "problem_flags": flags,
    }


def build_card_signal_scoreboard_payload(snapshot_dir: Path, *, date: Optional[str] = None) -> Dict[str, Any]:
    target_date = date or latest_snapshot_date(snapshot_dir)
    if not target_date:
        return {"status": "no_snapshots", "date": date, "cities": []}
    path = snapshot_dir / f"{target_date}.jsonl"
    rows = sorted(iter_jsonl(path), key=snapshot_time)
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        if icao:
            grouped[icao].append(row)
    cities = [build_city_row(icao, city_rows) for icao, city_rows in sorted(grouped.items())]
    scored_core = [row for row in cities if row.get("weather_core_bucket") is not None and row.get("final_bucket") is not None]
    scored_market = [row for row in cities if row.get("market_leader_bucket") is not None and row.get("final_bucket") is not None]
    problem_cities = [
        row
        for row in cities
        if any(flag in set(row.get("problem_flags") or []) for flag in {"core_overheat", "scenario_overheat", "market_upper_trap", "raw_metar_watch", "anti_guard_used"})
    ]
    return {
        "status": "ok",
        "date": target_date,
        "snapshot_path": str(path),
        "snapshot_count": len(rows),
        "city_count": len(cities),
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "core_exact_hit_rate": (sum(1 for row in scored_core if row.get("core_exact_hit")) / len(scored_core)) if scored_core else None,
        "market_leader_exact_hit_rate": (sum(1 for row in scored_market if row.get("market_leader_exact_hit")) / len(scored_market)) if scored_market else None,
        "problem_city_count": len(problem_cities),
        "cities": cities,
        "problem_cities": problem_cities,
    }


def render_report(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Card Signal Scoreboard",
        "",
        f"- Date: `{payload.get('date')}`",
        f"- Snapshots: `{payload.get('snapshot_count')}`",
        f"- Cities: `{payload.get('city_count')}`",
        f"- Core exact hit rate: `{fmt_pct(payload.get('core_exact_hit_rate'))}`",
        f"- Market leader exact hit rate: `{fmt_pct(payload.get('market_leader_exact_hit_rate'))}`",
        "- Mode: report-only; Polymarket is evaluated separately from weather core.",
        "",
        "## City Table",
        "",
        "| City | Core | Scenario | Market leader | Final/ref | Day state | Flags |",
        "|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("cities") or []:
        leader = f"{fmt_temp(row.get('market_leader_bucket'))} {fmt_pct(row.get('market_leader_probability'))}"
        lines.append(
            "| "
            f"`{row.get('icao')}` | "
            f"{fmt_temp(row.get('weather_core_bucket'))} | "
            f"{fmt_temp(row.get('scenario_center_bucket'))} | "
            f"{leader} | "
            f"{fmt_temp(row.get('final_bucket'))} | "
            f"{row.get('latest_day_state') or 'n/a'} / {row.get('latest_boundary_risk') or 'n/a'} | "
            f"{', '.join(row.get('problem_flags') or [])} |"
        )

    lines.extend(
        [
            "",
            "## Problem City Queue",
            "",
            "| City | What happened | Practical read |",
            "|---|---|---|",
        ]
    )
    for row in payload.get("problem_cities") or []:
        flags = set(row.get("problem_flags") or [])
        if "market_upper_trap" in flags:
            read = "рынок смотрел выше финального бакета; держать анти-верхний-сосед"
        elif "scenario_overheat" in flags:
            read = "сценарный центр был горячее факта; сценарии показывают риск, не финал"
        elif "core_overheat" in flags:
            read = "weather core завысил; нужна холодная поправка/WAIT-heavy"
        elif "raw_metar_watch" in flags:
            read = "raw METAR давал сигнал; сравнить с WU подтверждением"
        elif "anti_guard_used" in flags:
            read = "фильтр сработал; проверить, спас или срезал хороший вход"
        else:
            read = "наблюдать"
        lines.append(
            f"| `{row.get('icao')}` | {', '.join(row.get('problem_flags') or [])} | {read} |"
        )
    return "\n".join(lines) + "\n"


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "local_date",
        "icao",
        "city",
        "snapshot_count",
        "weather_core_bucket",
        "scenario_center_bucket",
        "target_bucket",
        "market_leader_bucket",
        "market_leader_probability",
        "final_bucket",
        "truth_status",
        "latest_day_state",
        "latest_boundary_risk",
        "core_exact_hit",
        "scenario_exact_hit",
        "market_leader_exact_hit",
        "raw_metar_touch_count",
        "anti_guard_count",
        "conflict_count",
        "problem_flags",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            payload = {key: row.get(key) for key in fieldnames}
            payload["problem_flags"] = ",".join(row.get("problem_flags") or [])
            writer.writerow(payload)


def run_card_signal_scoreboard(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    date: Optional[str] = None,
) -> Dict[str, Any]:
    payload = build_card_signal_scoreboard_payload(snapshot_dir, date=date)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    write_csv(payload.get("cities") or [], csv_path)
    return {
        "status": payload.get("status"),
        "date": payload.get("date"),
        "snapshot_count": payload.get("snapshot_count"),
        "city_count": payload.get("city_count"),
        "problem_city_count": payload.get("problem_city_count"),
        "core_exact_hit_rate": payload.get("core_exact_hit_rate"),
        "market_leader_exact_hit_rate": payload.get("market_leader_exact_hit_rate"),
        "report_path": str(report_path),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--date", default=None)
    args = parser.parse_args()
    result = run_card_signal_scoreboard(
        snapshot_dir=args.snapshot_dir,
        report_path=args.report,
        json_path=args.json,
        csv_path=args.csv,
        date=args.date,
    )
    print(
        "card_signal_scoreboard "
        f"date={result.get('date')} cities={result.get('city_count')} "
        f"problems={result.get('problem_city_count')} report={result.get('report_path')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
