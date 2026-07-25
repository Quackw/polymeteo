#!/usr/bin/env python3
"""Paper-only exact-YES radar opened only after intraday warming confirms the forecast."""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TAIL_BYTES = 64 * 1024 * 1024
TARGETS = (0.25, 0.50, 1.00)
MIN_LOCAL_ENTRY_MINUTE = 5 * 60 + 30
MAX_LOCAL_ENTRY_MINUTE = 16 * 60
STATION_TIMEZONES = {
    "CYYZ": "America/Toronto", "EDDM": "Europe/Berlin", "EFHK": "Europe/Helsinki",
    "EGLC": "Europe/London", "EHAM": "Europe/Amsterdam", "EPWA": "Europe/Warsaw",
    "FACT": "Africa/Johannesburg", "HKO": "Asia/Hong_Kong", "KATL": "America/New_York",
    "KAUS": "America/Chicago", "KBKF": "America/Denver", "KDAL": "America/Chicago",
    "KHOU": "America/Chicago", "KLAX": "America/Los_Angeles", "KLGA": "America/New_York",
    "KMIA": "America/New_York", "KORD": "America/Chicago", "KSEA": "America/Los_Angeles",
    "KSFO": "America/Los_Angeles", "LEMD": "Europe/Madrid", "LFPB": "Europe/Paris",
    "LIMC": "Europe/Rome", "LLBG": "Asia/Jerusalem", "LTAC": "Europe/Istanbul",
    "LTFM": "Europe/Istanbul", "MMMX": "America/Mexico_City", "NZWN": "Pacific/Auckland",
    "OEJN": "Asia/Riyadh", "OPKC": "Asia/Karachi", "RCSS": "Asia/Taipei",
    "RJTT": "Asia/Tokyo", "RKPK": "Asia/Seoul", "RKSI": "Asia/Seoul",
    "RPLL": "Asia/Manila", "SAEZ": "America/Argentina/Buenos_Aires",
    "SBGR": "America/Sao_Paulo", "UUWW": "Europe/Moscow", "VILK": "Asia/Kolkata",
    "WMKK": "Asia/Kuala_Lumpur", "WSSS": "Asia/Singapore", "ZBAA": "Asia/Shanghai",
    "ZGSZ": "Asia/Shanghai", "ZHHH": "Asia/Shanghai", "ZSPD": "Asia/Shanghai",
    "ZSQD": "Asia/Shanghai", "ZUCK": "Asia/Shanghai", "ZUUU": "Asia/Shanghai",
}


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(path: Path, max_bytes: int | None = None) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        if max_bytes and path.stat().st_size > max_bytes:
            handle.seek(path.stat().st_size - max_bytes)
            handle.readline()
        for line in handle:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def local_entry_context(row: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    station = str(row.get("icao") or "")
    timezone_name = STATION_TIMEZONES.get(station)
    if not timezone_name:
        return {"station_timezone": None, "entry_local_time": None, "entry_local_minute": None}, "station_timezone_missing"
    try:
        captured = datetime.fromisoformat(str(row.get("captured_at_utc") or "").replace("Z", "+00:00"))
        if captured.tzinfo is None:
            captured = captured.replace(tzinfo=timezone.utc)
        local = captured.astimezone(ZoneInfo(timezone_name))
    except (ValueError, ZoneInfoNotFoundError):
        return {"station_timezone": timezone_name, "entry_local_time": None, "entry_local_minute": None}, "entry_timestamp_invalid"
    minute = local.hour * 60 + local.minute
    context = {
        "station_timezone": timezone_name,
        "entry_local_time": local.isoformat(),
        "entry_local_minute": minute,
    }
    if minute < MIN_LOCAL_ENTRY_MINUTE:
        return context, "before_local_warming_window"
    if minute > MAX_LOCAL_ENTRY_MINUTE:
        return context, "after_local_warming_window"
    return context, None


def exact_bucket(value: Any) -> bool:
    text = str(value or "").strip()
    try:
        float(text)
        return "≤" not in text and "≥" not in text
    except ValueError:
        return False


def model_votes(row: dict[str, Any]) -> tuple[dict[str, str], int, int, list[float]]:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    votes, values = {}, []
    for model in ("herbie", "ifs", "aifs"):
        model_row = features.get(model) if isinstance(features.get(model), dict) else {}
        relation = str(model_row.get("relation") or "missing")
        votes[model] = relation
        value = fnum(model_row.get("adjusted_tmax_c") if model == "herbie" else model_row.get("tmax_c"))
        if relation == "supports" and value is not None:
            values.append(value)
    return votes, sum(value == "supports" for value in votes.values()), sum(value == "against" for value in votes.values()), values


def regional_conflict(row: dict[str, Any], low: float, high: float) -> tuple[bool, list[float]]:
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    guidance = weather.get("us_model_guidance_shadow") if isinstance(weather.get("us_model_guidance_shadow"), dict) else {}
    values = [fnum((guidance.get(model) or {}).get("tmax_c")) for model in ("hrrr", "nbm")]
    values = [value for value in values if value is not None]
    return any(value < low - 0.25 or value > high + 0.25 for value in values), values


def qualify(row: dict[str, Any], date: str) -> tuple[bool, dict[str, Any], list[str]]:
    blockers = []
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    entry = fnum(fill.get("avg_price"))
    bid = fnum(row.get("best_bid"))
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    interval = features.get("bucket_interval_c") if isinstance(features.get("bucket_interval_c"), dict) else {}
    low, high = fnum(interval.get("low")), fnum(interval.get("high"))
    observed_max = fnum(weather.get("observed_max_c"))
    probability_row = features.get("exact_bucket_probability") if isinstance(features.get("exact_bucket_probability"), dict) else {}
    probability = fnum(probability_row.get("probability"))
    votes, supports, against, model_values = model_votes(row)
    local_context, local_time_blocker = local_entry_context(row)
    if str(row.get("local_date") or "") != date:
        blockers.append("other_market_date")
    if str(row.get("side") or "") != "YES" or not exact_bucket(row.get("bucket_label")):
        blockers.append("not_exact_yes")
    if not fill.get("fully_filled") or entry is None:
        blockers.append("one_dollar_fill_missing")
    elif not 0.01 <= entry <= 0.30:
        blockers.append("entry_outside_1_to_30c")
    if bid is None or entry is None or entry - bid > 0.08:
        blockers.append("exit_or_spread_unusable")
    if row.get("fetch_status") != "ok":
        blockers.append("book_error")
    if not features.get("captured_with_book") or supports < 2 or against:
        blockers.append("model_support_unusable")
    if weather.get("fresh") is not True or weather.get("date_aligned") is not True:
        blockers.append("weather_not_fresh_and_aligned")
    if str(weather.get("day_state") or "") not in {"BUILDING", "UNSTABLE"}:
        blockers.append("warming_not_active")
    if str(weather.get("time_of_day_phase") or "") not in {"morning", "midday"}:
        blockers.append("outside_active_phase")
    if local_time_blocker:
        blockers.append(local_time_blocker)
    target_gap = None if low is None or observed_max is None else max(low - observed_max, 0.0)
    if target_gap is None or target_gap > 4.0:
        blockers.append("target_more_than_4c_from_observed_max")
    conflict, regional_values = (False, []) if low is None or high is None else regional_conflict(row, low, high)
    if conflict:
        blockers.append("regional_model_conflict")
    if probability is not None and entry is not None and probability <= entry:
        blockers.append("model_probability_not_above_entry")
    details = {
        "entry_fill": entry, "entry_bid": bid, "model_votes": votes, "model_values_c": model_values,
        "supporting_models": supports, "model_spread_c": None if not model_values else max(model_values) - min(model_values),
        "exact_bucket_probability": probability,
        "model_edge_vs_entry": None if probability is None or entry is None else probability - entry,
        "bucket_interval_low_c": low, "bucket_interval_high_c": high,
        "current_temp_c": fnum(weather.get("current_temp_c")), "observed_max_c": observed_max,
        "target_gap_c": target_gap, "remaining_gain_c": fnum(weather.get("remaining_gain_c")),
        "day_state": weather.get("day_state"), "time_of_day_phase": weather.get("time_of_day_phase"),
        "weather_source_grade": weather.get("source_quality_grade"),
        "regional_model_tmax_c": regional_values, "regional_model_conflict": conflict,
        **local_context,
    }
    return not blockers, details, blockers


def sell(levels: Any, shares: float) -> tuple[bool, float | None, float | None]:
    remaining, proceeds = shares, 0.0
    for level in levels if isinstance(levels, list) else []:
        price, size = fnum(level.get("price")), fnum(level.get("size"))
        if price is None or size is None or price <= 0 or size <= 0:
            continue
        used = min(remaining, size)
        proceeds += used * price
        remaining -= used
        if remaining <= 1e-9:
            return True, proceeds / shares, proceeds - 1.0
    return False, None, None


def price_band(entry: float) -> str:
    if entry <= 0.05:
        return "BOTTOM_1_TO_5C"
    if entry <= 0.15:
        return "VALUE_5_TO_15C"
    return "CONFIRMED_15_TO_30C"


def build(rows: Iterable[dict[str, Any]], date: str, prior: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    cases = prior.get("cases", {}) if prior.get("schema_version") == "trajectory_edge_state_v2" and isinstance(prior.get("cases"), dict) else {}
    opened, screen = [], Counter()
    for row in rows:
        if str(row.get("local_date") or "") != date or not row.get("token_id"):
            continue
        token = str(row["token_id"])
        if token not in cases:
            ok, details, blockers = qualify(row, date)
            if not ok:
                screen.update(blockers)
                continue
            entry = float(details["entry_fill"])
            case = {
                "schema_version": "trajectory_edge_case_v2",
                "candidate_key": "|".join([str(row.get("icao")), date, "YES", str(row.get("bucket_label")), token]),
                "opened_at_utc": row.get("captured_at_utc"), "station": row.get("icao"), "city": row.get("city"),
                "date": date, "side": "YES", "bucket": row.get("bucket_label"), "token_id": token,
                "entry_fill": entry, "entry_bid": details["entry_bid"], "price_band": price_band(entry),
                **{key: value for key, value in details.items() if key not in {"entry_fill", "entry_bid"}},
                "status": "OPEN", "tp25_hit": False, "tp50_hit": False, "tp100_hit": False,
                "depth_observations": 0, "event_url": row.get("event_url"),
                "telegram_sent": False, "live_order_allowed": False,
            }
            cases[token] = case
            opened.append(case.copy())
        case = cases.get(token)
        if not case or str(row.get("captured_at_utc") or "") < str(case.get("opened_at_utc") or ""):
            continue
        full, average, pnl = sell(row.get("bids_top"), 1.0 / float(case["entry_fill"]))
        if not full or average is None or pnl is None:
            continue
        case["depth_observations"] = int(case.get("depth_observations") or 0) + 1
        case["latest_exit_at_utc"] = row.get("captured_at_utc")
        case["latest_exit_avg_bid"] = round(average, 6)
        case["latest_depth_pnl_usd"] = round(pnl, 6)
        if pnl > (fnum(case.get("peak_depth_pnl_usd")) or -1.0):
            case["peak_depth_pnl_usd"] = round(pnl, 6)
            case["peak_exit_at_utc"] = row.get("captured_at_utc")
        for target in TARGETS:
            label = f"tp{int(target * 100)}"
            if not case.get(label + "_hit") and pnl >= target:
                case[label + "_hit"] = True
                case[label + "_at_utc"] = row.get("captured_at_utc")
                case[label + "_pnl_usd"] = round(pnl, 6)
        if case.get("tp25_hit"):
            case["status"] = "TP25_DEPTH_PROVEN"
    state = {
        "schema_version": "trajectory_edge_state_v2",
        "updated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cases": cases,
    }
    return state, opened, screen


def policy_pnl(case: dict[str, Any]) -> float:
    if case.get("tp25_hit"):
        return fnum(case.get("tp25_pnl_usd")) or 0.0
    latest = fnum(case.get("latest_depth_pnl_usd"))
    return -1.0 if latest is None else latest


def report(state: dict[str, Any], date: str, opened: list[dict[str, Any]], screen: Counter) -> dict[str, Any]:
    rows = [case for case in state.get("cases", {}).values() if str(case.get("date")) == date]
    rows.sort(key=lambda case: str(case.get("opened_at_utc") or ""))
    bands = {}
    for band in ("BOTTOM_1_TO_5C", "VALUE_5_TO_15C", "CONFIRMED_15_TO_30C"):
        selected = [case for case in rows if case.get("price_band") == band]
        bands[band] = {
            "cases": len(selected), "tp25_depth_proven": sum(bool(case.get("tp25_hit")) for case in selected),
            "policy_pnl_usd_on_1_each": round(sum(policy_pnl(case) for case in selected), 6),
        }
    summary = {
        "schema_version": "trajectory_edge_summary_v2", "generated_at_utc": state["updated_at_utc"], "date": date,
        "cases": len(rows), "opened_this_run": len(opened),
        "tp25_depth_proven": sum(bool(case.get("tp25_hit")) for case in rows),
        "first_tp25_paper_pnl_usd": round(sum(fnum(case.get("tp25_pnl_usd")) or 0.0 for case in rows), 6),
        "policy_pnl_usd_on_1_each": round(sum(policy_pnl(case) for case in rows), 6),
        "price_bands": bands, "screen_reasons": dict(screen.most_common()),
        "policy": "paper-only; exact YES 1-30c; independent local 05:30-16:00 warming window; active warming; target <=4C from observed max; regional models cannot conflict; full-depth exits",
        "safety": "no Telegram, live, risk, or order changes",
    }
    return {"summary": summary, "rows": rows}


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / "trajectory_edge_state.json", state)
    atomic_json(out / "TRAJECTORY_EDGE_RADAR.json", payload)
    if opened:
        with (out / "trajectory_edge_journal.jsonl").open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    rows = payload["rows"]
    fields = sorted({key for row in rows for key in row}) if rows else ["candidate_key"]
    with (out / "TRAJECTORY_EDGE_RADAR.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)
    summary = payload["summary"]
    lines = [
        "# Trajectory Edge Radar", "", f"- cases: `{summary['cases']}`", f"- opened this run: `{summary['opened_this_run']}`",
        f"- depth-proven TP25: `{summary['tp25_depth_proven']}`", f"- first-TP25 paper PnL: `{summary['first_tp25_paper_pnl_usd']}`",
        f"- policy PnL: `{summary['policy_pnl_usd_on_1_each']}`", f"- safety: `{summary['safety']}`", "",
        "| City/date | Bucket | Entry | Band | Gap C | Models | TP25 | PnL/mark |", "|---|---:|---:|---|---:|---:|---|---:|",
    ]
    for case in rows:
        value = case.get("tp25_pnl_usd") if case.get("tp25_hit") else case.get("latest_depth_pnl_usd")
        lines.append(f"| {case['city']} {case['date']} | {case['bucket']} | {case['entry_fill']} | `{case['price_band']}` | {case['target_gap_c']} | {case['supporting_models']} | {case['tp25_hit']} | {value} |")
    (out / "TRAJECTORY_EDGE_RADAR.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--full-history", action="store_true")
    args = parser.parse_args()
    day = datetime.fromisoformat(args.date).date()
    paths = [
        args.outputs / "temperature_ladder_books" / f"books_{(day - timedelta(days=1)).isoformat()}.jsonl",
        args.outputs / "temperature_ladder_books" / f"books_{args.date}.jsonl",
    ]
    max_bytes = None if args.full_history else TAIL_BYTES
    streams = (read_jsonl(path, max_bytes) or [] for path in paths)
    rows = (row for stream in streams for row in stream)
    state, opened, screen = build(rows, args.date, read_json(args.outputs / "trajectory_edge_state.json"))
    payload = report(state, args.date, opened, screen)
    write(args.outputs, state, payload, opened)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
