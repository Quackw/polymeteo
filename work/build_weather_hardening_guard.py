#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", "/Users/mac/Documents/Codex/2026-06-30/new-chat"))
PM = Path(os.environ.get("WEATHER_HUNT_POLYMETEO_ROOT", "/Users/mac/Projects/polymeteo"))
CAL = Path(os.environ.get("WEATHER_HUNT_CAL_ROOT", "/Users/mac/Documents/Codex/2026-06-19/conformal-tail-calibrator"))
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
LIVE_LOOP_INTERVAL_SEC = int(os.environ.get("WEATHER_HUNT_LIVE_INTERVAL_SEC", "600"))
LIVE_LOOP_STALE_LIMIT_MINUTES = max(5.0, LIVE_LOOP_INTERVAL_SEC / 60.0 + 5.0)
HOT_LOOP_INTERVAL_SEC = int(os.environ.get("WEATHER_HUNT_HOT_INTERVAL_SEC", "600"))
HOT_LOOP_STALE_LIMIT_MINUTES = max(5.0, HOT_LOOP_INTERVAL_SEC / 60.0 + 5.0)
HOT_LOOP_COVERAGE_MODES = {
    "hot",
    "hot_deferred_recent_main_cycle",
    "hot_deferred_server_load",
}

DAY_STATE = PM / "data/day_state.json"
DAY_STATE_SHADOW = OUT / "weather_day_state_full_shadow.json"
DAY_STATE_GUARD = OUT / "weather_day_state_guard.json"
LEGACY_DAY_STATE_GUARD = OUT / f"weather_day_state_guard_{RUN_DATE}.json"
CITY_STATION_DAY_HEALTH = OUT / "city_station_day_health" / "latest.json"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"
FRESH_PAIR_CSV = CAL / "outputs/fresh_pair_candidates.csv"

REPORT_JSON = OUT / f"weather_hardening_guard_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_hardening_guard_{RUN_DATE}.md"


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def age_minutes(path: Path) -> float | None:
    if not path.exists():
        return None
    return round((now_utc().timestamp() - path.stat().st_mtime) / 60.0, 1)


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def csv_count(path: Path) -> int:
    return len(read_csv(path))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def count_by(rows: list[dict[str, str]], key: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        value = row.get(key, "")
        out[value] = out.get(value, 0) + 1
    return out


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "not_live_day"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def key_for(row: dict[str, str], bucket_field: str = "bucket") -> tuple[str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get(bucket_field, "")).strip(),
    )


def mtime(path: Path) -> float | None:
    if not path.exists():
        return None
    return path.stat().st_mtime


def dated(name: str) -> Path:
    return OUT / name.format(date=RUN_DATE)


def loop_payload(name: str) -> dict[str, Any]:
    path = dated(name)
    payload = read_json(path)
    return {
        "path": str(path),
        "status": payload.get("status", "missing"),
        "mode": payload.get("mode", ""),
        "age_minutes": age_minutes(path),
        "cycles_completed": payload.get("cycles_completed", ""),
        "hot_count": payload.get("hot_count", ""),
        "failed_steps": payload.get("failed_steps", []),
        "warning_steps": payload.get("warning_steps", []),
    }


def loop_integrity_warning_only(loop: dict[str, Any]) -> bool:
    return bool(
        loop.get("status") == "warning_integrity_incomplete"
        and not (loop.get("failed_steps") or [])
        and set(loop.get("warning_steps") or [])
        <= {"build_project_integrity_audit"}
    )


def hot_loop_covers_hotlist(loop: dict[str, Any]) -> bool:
    """Require active work or an explicit safe deferral for a nonempty hotlist."""

    return bool(
        loop.get("status") in {"ok", "running"}
        and loop.get("mode") in HOT_LOOP_COVERAGE_MODES
    )


def main() -> None:
    canonical = read_json(DAY_STATE)
    shadow = read_json(DAY_STATE_SHADOW)
    guard_path = DAY_STATE_GUARD if DAY_STATE_GUARD.exists() else LEGACY_DAY_STATE_GUARD
    guard = read_json(guard_path)
    city_station_day = read_json(CITY_STATION_DAY_HEALTH)
    control = read_json(dated("weather_system_control_board_{date}.json"))
    money = read_json(dated("weather_money_hunt_board_{date}.json"))
    launch = read_json(dated("weather_live_launch_pack_{date}.json"))
    outcome_safety = read_json(dated("weather_outcome_safety_audit_{date}.json"))
    integrity = read_json(dated("weather_core_data_integrity_audit_{date}.json"))

    money_summary = money.get("summary", {}) if isinstance(money.get("summary"), dict) else {}
    safety_summary = outcome_safety.get("summary", {}) if isinstance(outcome_safety.get("summary"), dict) else {}
    integrity_status = integrity.get("status", "missing")
    city_station_day_summary = (
        city_station_day.get("summary", {})
        if isinstance(city_station_day.get("summary"), dict)
        else {}
    )
    current_city_events = int(
        city_station_day_summary.get("current_day_events") or 0
    )
    current_city_proven = int(
        city_station_day_summary.get("current_day_proven") or 0
    )
    current_city_no_evidence = int(
        city_station_day_summary.get("current_day_no_evidence") or 0
    )
    current_city_broken = int(
        city_station_day_summary.get("current_day_broken") or 0
    )
    city_station_day_proven = bool(
        current_city_events >= 40
        and current_city_proven == current_city_events
        and current_city_no_evidence == 0
        and current_city_broken == 0
    )
    current_city_rows = [
        row
        for row in city_station_day.get("events") or []
        if isinstance(row, dict)
        and (row.get("source_contract") or {}).get("event_phase") == "current_day"
    ]
    rollover_pending_rows = [
        row
        for row in current_city_rows
        if row.get("status") == "NO_EVIDENCE"
        and "source_day_rollover_pending"
        in ((row.get("source_contract") or {}).get("missing_evidence") or [])
    ]
    city_station_day_safe_for_integrity = bool(
        city_station_day_proven
        or (
            current_city_events >= 40
            and current_city_broken == 0
            and current_city_no_evidence > 0
            and current_city_proven + current_city_no_evidence == current_city_events
            and len(rollover_pending_rows) == current_city_no_evidence
        )
    )

    live_loop = loop_payload("weather_live_preprint_loop_{date}.json")
    hot_loop = loop_payload("weather_hot_city_watch_loop_{date}.json")

    passport_count = csv_count(dated("weather_signal_passport_{date}.csv"))
    city_count = csv_count(dated("weather_city_passports_{date}.csv"))
    pult_count = csv_count(dated("weather_live_preprint_pult_{date}.csv"))
    money_rows = read_csv(dated("weather_money_hunt_board_{date}.csv"))
    hot_rows = read_csv(dated("weather_hot_city_watchlist_{date}.csv"))
    launch_rows = read_csv(dated("weather_live_launch_pack_{date}.csv"))
    repair_rows = read_csv(dated("weather_freshness_repair_board_{date}.csv"))
    case_rows = read_csv(dated("weather_case_outcome_tracker_{date}.csv"))
    proof_rows = read_csv(dated("weather_execution_proof_scorecard_{date}.csv"))

    canonical_count = len(canonical)
    shadow_count = len(shadow)
    trusted_count = max(canonical_count, shadow_count)
    external_writer_isolated = canonical_count < 40 <= shadow_count

    blockers: list[str] = []
    warnings: list[str] = []

    if trusted_count < 40:
        blockers.append("protected weather snapshot has too few cities")
    if external_writer_isolated:
        warnings.append("old Polymeteo day_state writer is isolated; protected shadow is used for decisions")
    shadow_age = age_minutes(DAY_STATE_SHADOW)
    if shadow_age is None or shadow_age > 10:
        blockers.append("protected weather snapshot is stale")
    if guard.get("status") not in {"ok", "running"}:
        blockers.append("day_state guard is not ok")

    live_integrity_latch_only = bool(
        city_station_day_safe_for_integrity
        and guard.get("status") == "ok"
        and live_loop.get("status") == "blocked_integrity"
        and set(live_loop.get("failed_steps") or [])
        == {"build_project_integrity_audit"}
    )
    live_integrity_warning_only = loop_integrity_warning_only(live_loop)

    for label, loop, stale_limit in [
        ("live pre-print", live_loop, LIVE_LOOP_STALE_LIMIT_MINUTES),
        ("hot/scout", hot_loop, HOT_LOOP_STALE_LIMIT_MINUTES),
    ]:
        if loop["status"] not in {"ok", "running"}:
            if label == "live pre-print" and (
                live_integrity_latch_only or live_integrity_warning_only
            ):
                warnings.append(
                    "live pre-print integrity state is non-fatal with "
                    "nonbroken city evidence; bounded source rollover remains "
                    "explicit NO_EVIDENCE"
                )
            else:
                blockers.append(f"{label} loop status is {loop['status']}")
        if loop["age_minutes"] is None or loop["age_minutes"] > stale_limit:
            blockers.append(f"{label} loop is stale")

    for label, count in [
        ("signal passport", passport_count),
        ("city passport", city_count),
        ("live pult", pult_count),
    ]:
        if count < 40:
            if city_station_day_safe_for_integrity:
                warnings.append(
                    f"legacy {label} is intentionally narrow ({count} rows); "
                    "canonical city station-day health has no contradictions"
                )
            else:
                blockers.append(f"{label} has too few rows")

    fresh_pair_count = csv_count(FRESH_PAIR_CSV)
    if fresh_pair_count < 50:
        blockers.append("fresh pair candidates missing/too small")
    fresh_pair_age = age_minutes(FRESH_PAIR_CSV)
    if fresh_pair_age is not None and fresh_pair_age > 30:
        blockers.append("fresh pair candidates stale")

    money_auto = money.get("money_auto_allowed") or money_summary.get("money_auto_allowed")
    control_money = control.get("money_status") or control.get("money") or control.get("money_mode") or "off"
    if str(money_auto).lower() == "true" or str(control_money).lower() not in {"off", "false", "0", ""}:
        blockers.append("money safety is not OFF")

    if safety_summary and safety_summary.get("status") not in {"pass", "", None}:
        blockers.append(f"outcome safety status is {safety_summary.get('status')}")
    integrity_blockers = set(integrity.get("blockers") or [])
    derived_integrity_latch_only = bool(
        (live_integrity_latch_only or live_integrity_warning_only)
        and integrity_status == "repair_first"
        and integrity_blockers
        in (
            {"live loop status=blocked_integrity"},
            {"live loop status=warning_integrity_incomplete"},
        )
    )
    if integrity_status == "repair_first":
        if derived_integrity_latch_only:
            warnings.append(
                "core integrity contains only the recoverable live-loop latch"
            )
        else:
            blockers.append("core data integrity audit says repair_first")
    elif integrity_status == "watch_warnings":
        warnings.append("core data integrity audit has warnings")
    elif integrity_status not in {"ok", "missing"}:
        warnings.append(f"core data integrity status is {integrity_status}")

    repair_counts = count_by(repair_rows, "audit_status")
    red_repair = int(repair_counts.get("red", 0))
    if red_repair:
        warnings.append(f"{red_repair} weather rows still need repair/source review")

    manual_count = int(money_summary.get("manual_review_count") or 0)
    watch_fast = int(money_summary.get("watch_fast_count") or count_by(money_rows, "hunt_status").get("WATCH_FAST", 0))
    if manual_count:
        warnings.append(f"{manual_count} MANUAL_$1_REVIEW candidate(s) need human confirmation")
    elif watch_fast:
        warnings.append(f"{watch_fast} WATCH_FAST candidate(s), no money permission")

    hotlist_path = dated("weather_hot_city_watchlist_{date}.csv")
    money_path = dated("weather_money_hunt_board_{date}.csv")
    hot_ts = mtime(hotlist_path)
    money_ts = mtime(money_path)
    hotlist_lag_seconds = None
    if hot_ts and money_ts:
        hotlist_lag_seconds = round(money_ts - hot_ts, 1)

    hot_keys = {key_for(row, "next_bucket") for row in hot_rows}
    fresh_money_rows = []
    for row in money_rows:
        status = row.get("hunt_status", "")
        if status not in {"MANUAL_$1_REVIEW", "WATCH_FAST"}:
            continue
        quote_age = fnum(row.get("quote_age_min"))
        if quote_age is not None and quote_age > 5:
            continue
        fresh_money_rows.append(row)
    missing_hot = [row for row in fresh_money_rows if key_for(row) not in hot_keys]
    missing_manual_hot = [row for row in missing_hot if row.get("hunt_status") == "MANUAL_$1_REVIEW"]
    hotlist_waiting_for_next_cycle = hotlist_lag_seconds is not None and 0 < hotlist_lag_seconds <= 120
    if hotlist_lag_seconds is not None and hotlist_lag_seconds > 120:
        blockers.append("hotlist is older than money board by more than 2 minutes")
    if missing_manual_hot:
        if hotlist_waiting_for_next_cycle:
            warnings.append(f"{len(missing_manual_hot)} manual review signal(s) appeared after hotlist; waiting next cycle")
        else:
            blockers.append(f"{len(missing_manual_hot)} manual review signal(s) not routed to hotlist")
    elif missing_hot:
        if hotlist_waiting_for_next_cycle:
            warnings.append(f"{len(missing_hot)} WATCH_FAST signal(s) appeared after hotlist; waiting next cycle")
        else:
            warnings.append(f"{len(missing_hot)} WATCH_FAST signal(s) not routed to hotlist")

    hot_file_age = age_minutes(hotlist_path)
    hot_loop_age = hot_loop.get("age_minutes")
    if hot_rows and not hot_loop_covers_hotlist(hot_loop):
        age_number = fnum(hot_loop_age)
        if age_number is None or age_number > 3:
            blockers.append(
                "hotlist has cities but hot loop has no active or safe deferred coverage"
            )
        else:
            warnings.append("hotlist has cities; hot loop has not published coverage yet")

    launch_path = dated("weather_live_launch_pack_{date}.csv")
    launch_age = age_minutes(launch_path)
    launch_ts = mtime(launch_path)
    if money_ts and launch_ts and money_ts - launch_ts > 180:
        blockers.append("live launch pack is older than money board by more than 3 minutes")
    if (manual_count or watch_fast) and (launch_age is None or launch_age > 5):
        blockers.append("live launch pack is stale while hunt has active signals")

    money_manual_keys = {key_for(row) for row in money_rows if row.get("hunt_status") == "MANUAL_$1_REVIEW"}
    launch_ready = [row for row in launch_rows if row.get("launch_status") == "READY_FOR_$1_CONFIRM"]
    stale_ready = [row for row in launch_ready if key_for(row) not in money_manual_keys]
    if stale_ready:
        blockers.append(f"{len(stale_ready)} READY launch row(s) do not match current manual-review board")

    quote_age = age_minutes(QUOTE_CACHE)
    if quote_age is not None and quote_age > 10:
        warnings.append(f"Polymarket quote cache age {quote_age} min")

    status = "pass"
    if blockers:
        status = "block"
    elif warnings:
        status = "warn"

    payload = {
        "schema_version": 1,
        "generated_at_utc": now_utc().isoformat(),
        "status": status,
        "money_allowed": False,
        "blockers": blockers,
        "warnings": warnings,
        "protected_weather": {
            "canonical_count": canonical_count,
            "shadow_count": shadow_count,
            "trusted_count": trusted_count,
            "external_writer_isolated": external_writer_isolated,
            "shadow_age_minutes": shadow_age,
            "guard_status": guard.get("status", "missing"),
            "guard_action": guard.get("action", ""),
            "guard_path": str(guard_path),
            "guard_age_minutes": age_minutes(guard_path),
            "city_station_day_health": {
                "status": "PROVEN" if city_station_day_proven else "NO_EVIDENCE",
                "current_day_events": current_city_events,
                "current_day_proven": current_city_proven,
                "current_day_no_evidence": current_city_no_evidence,
                "current_day_broken": current_city_broken,
            },
        },
        "loops": {"live": live_loop, "hot": hot_loop},
        "boards": {
            "signal_passport_rows": passport_count,
            "city_passport_rows": city_count,
            "pult_rows": pult_count,
            "money_rows": len(money_rows),
            "hotlist_rows": len(hot_rows),
            "hotlist_age_minutes": hot_file_age,
            "launch_rows": len(launch_rows),
            "launch_age_minutes": launch_age,
            "launch_status": launch.get("status", ""),
            "fresh_pair_rows": fresh_pair_count,
            "fresh_pair_age_minutes": fresh_pair_age,
            "quote_cache_age_minutes": quote_age,
            "core_integrity_status": integrity_status,
            "core_integrity_blockers": integrity.get("blockers", []),
            "core_integrity_warnings": integrity.get("warnings", []),
        },
        "signals": {
            "money_hunt_counts": count_by(money_rows, "hunt_status"),
            "manual_review_count": manual_count,
            "watch_fast_count": watch_fast,
            "case_outcomes": count_by(case_rows, "outcome_status"),
            "execution_proof_rows": len(proof_rows),
            "freshness_repair_counts": repair_counts,
        },
        "bridges": {
            "fresh_money_signal_count": len(fresh_money_rows),
            "missing_hot_route_count": len(missing_hot),
            "missing_manual_hot_route_count": len(missing_manual_hot),
            "hotlist_lag_seconds_vs_money_board": hotlist_lag_seconds,
            "hotlist_count": len(hot_rows),
            "hot_loop_mode": hot_loop.get("mode", ""),
            "launch_ready_count": len(launch_ready),
            "stale_launch_ready_count": len(stale_ready),
        },
    }
    write_json(REPORT_JSON, payload)

    lines = [
        f"# Weather Hardening Guard - {RUN_DATE}",
        "",
        f"- status: `{status}`",
        "- money: `OFF`",
        f"- trusted weather cities: `{trusted_count}`",
        f"- canonical/shadow: `{canonical_count}` / `{shadow_count}`",
        f"- external writer isolated: `{'yes' if external_writer_isolated else 'no'}`",
        f"- manual $1 review: `{manual_count}`",
        f"- WATCH_FAST: `{watch_fast}`",
        f"- hotlist rows: `{len(hot_rows)}`",
        f"- launch READY rows: `{len(launch_ready)}`",
        "",
        "## Что Значит",
        "",
    ]
    if blockers:
        lines.append("Нельзя доверять картине до ремонта:")
        for item in blockers:
            lines.append(f"- {item}")
    else:
        lines.append("Картине можно доверять для paper/watch. Реальные деньги всё равно OFF.")
    if warnings:
        lines.extend(["", "## Предупреждения", ""])
        for item in warnings:
            lines.append(f"- {item}")
    lines.extend(["", "Файлы:", "", f"- `{REPORT_JSON}`", f"- `{REPORT_MD}`"])
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(REPORT_MD)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
