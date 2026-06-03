#!/usr/bin/env python3
"""Global market-session execution watch.

This report prevents region/time-window misses like treating US markets as if
they were active during non-US hours. It is read-only: no live flags, no risk
limits, no orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import ICAO_TIMEZONES  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXECUTION_MONEY_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
FORWARD_CORE_JSON = ANALYSIS_DIR / "forward_core_evidence_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
ACTIVE_WINDOW_JSON = ANALYSIS_DIR / "thermal_core_active_window_audit.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "market_session_execution_watch.json"
OUTPUT_MD = ANALYSIS_DIR / "market_session_execution_watch.md"
OUTPUT_CSV = ANALYSIS_DIR / "market_session_execution_watch.csv"

WATCHABLE_STATUSES = {"manual_micro_ready", "manual_micro_review", "paper_rehearsal", "watch_only"}
MONEY_REVIEW_STATUSES = {"manual_micro_ready", "manual_micro_review"}
ACTIVE_SESSION_PHASES = {"morning_build", "thermal_active", "peak_plateau", "post_peak_review"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_of(row: Mapping[str, Any]) -> float | None:
    value = safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))
    return round(value, 6) if value is not None else None


def signal_key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def unique_list(values: Sequence[Any], limit: int | None = None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if limit is not None and len(out) >= limit:
            break
    return out


def index_exact(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def index_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def city_index(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def match_row(
    probe: Mapping[str, Any],
    exact: Mapping[tuple[str, str, str, float | None], Mapping[str, Any]],
    pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    return exact.get(signal_key(probe)) or pair.get(pair_key(probe))


def collect_keys(*payloads: Mapping[str, Any]) -> set[tuple[str, str, str, float | None]]:
    keys: set[tuple[str, str, str, float | None]] = set()
    for payload in payloads:
        for row in rows(payload):
            key = signal_key(row)
            if key[0] and key[1] and key[2]:
                keys.add(key)
    return keys


def region_for_timezone(tz_name: str) -> str:
    if tz_name.startswith("America/"):
        if tz_name in {"America/New_York", "America/Toronto"}:
            return "NORTH_AMERICA_EAST"
        if tz_name in {"America/Chicago", "America/Denver", "America/Los_Angeles"}:
            return "NORTH_AMERICA_CENTRAL_WEST"
        return "AMERICAS_OTHER"
    if tz_name.startswith("Europe/"):
        return "EUROPE"
    if tz_name.startswith("Asia/"):
        return "ASIA_MIDEAST"
    if tz_name.startswith("Pacific/"):
        return "OCEANIA"
    if tz_name.startswith("Africa/"):
        return "AFRICA"
    return "UNKNOWN_REGION"


def local_context(icao: str, generated_at_utc: str) -> tuple[str, str, int | None, float | None, str]:
    tz_name = ICAO_TIMEZONES.get(icao, "")
    utc_dt = parse_dt(generated_at_utc)
    if not tz_name or ZoneInfo is None:
        return tz_name, utc_dt.isoformat(), None, None, region_for_timezone(tz_name)
    local_dt = utc_dt.astimezone(ZoneInfo(tz_name))
    hour_float = local_dt.hour + local_dt.minute / 60.0 + local_dt.second / 3600.0
    return tz_name, local_dt.replace(microsecond=0).isoformat(), local_dt.hour, round(hour_float, 4), region_for_timezone(tz_name)


def active_window_index(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return city_index(payload)


def default_session_phase(local_hour: float | None) -> str:
    if local_hour is None:
        return "unknown_time"
    if local_hour < 6.5:
        return "pre_day"
    if local_hour < 9.5:
        return "morning_build"
    if local_hour < 15.5:
        return "thermal_active"
    if local_hour < 18.5:
        return "post_peak_review"
    return "post_day"


def session_phase(local_hour: float | None, active_window: Mapping[str, Any] | None) -> str:
    if local_hour is None:
        return "unknown_time"
    active = active_window or {}
    active_start = safe_float(active.get("active_warm_start_hour"))
    active_end = safe_float(active.get("active_warm_end_hour"))
    peak_start = safe_float(active.get("peak_plateau_start_hour"))
    peak_end = safe_float(active.get("peak_plateau_end_hour"))
    post_start = safe_float(active.get("post_peak_review_start_hour"))
    post_end = safe_float(active.get("post_peak_review_end_hour"))
    if active_start is None or active_end is None:
        return default_session_phase(local_hour)
    if local_hour < active_start:
        return "pre_day"
    if active_start <= local_hour <= active_end:
        return "thermal_active"
    if peak_start is not None and peak_end is not None and peak_start <= local_hour <= peak_end:
        return "peak_plateau"
    if post_start is not None and post_end is not None and post_start <= local_hour <= post_end:
        return "post_peak_review"
    if post_end is not None and local_hour > post_end:
        return "post_day"
    return default_session_phase(local_hour)


def classify(
    *,
    money_status: str,
    phase: str,
    blockers: Sequence[str],
    forward_core: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    city: Mapping[str, Any] | None,
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
) -> tuple[str, str]:
    city_status = str((city or {}).get("money_status") or (city or {}).get("status") or "")
    core_verdict = str((temp_core or {}).get("core_verdict") or "")
    temp_phase = str((temp_core or {}).get("temperature_phase") or "").lower()
    thermal_class = str((temp_core or {}).get("thermal_class") or "").lower()
    heating_state = str((heating_path or {}).get("heating_path") or "")
    heating_blockers = listify((heating_path or {}).get("blockers"))
    if any("after_fact" in blocker or "late" in blocker for blocker in blockers):
        return "lesson_only_after_fact", "already late; keep as lesson, not an entry"
    if (
        core_verdict == "blocked_late"
        or temp_phase in {"past_peak", "closing_day"}
        or "post_peak_stall" in thermal_class
        or heating_state in {"peak_locked", "stalling"}
        or any("after_peak_or_closeout" in blocker for blocker in heating_blockers)
    ):
        return "lesson_only_after_fact", "local heating path is late/spent; keep as closeout lesson, not an entry"
    if city_status in {"blocked_repair", "runtime_repair", "blocked"}:
        return "city_repair_first", "city/source layer blocks this signal before money review"
    if money_status in MONEY_REVIEW_STATUSES and phase in ACTIVE_SESSION_PHASES:
        return "manual_review_in_session", "manual package review candidate inside local session"
    if str((forward_core or {}).get("outcome") or "") == "forward_core_clean" and phase in ACTIVE_SESSION_PHASES:
        return "forward_clean_in_session", "forward-clean evidence inside local session; review package"
    if str((pre or {}).get("verdict") or "") == "pre_helicopter_rehearsal_candidate" and phase in ACTIVE_SESSION_PHASES:
        return "pre_signal_in_session", "current pre-signal in local session; simulation/watch"
    if money_status in WATCHABLE_STATUSES and phase not in ACTIVE_SESSION_PHASES:
        return "watchable_outside_session", "good watch item, but current local window is not active"
    if money_status in WATCHABLE_STATUSES:
        return "watchable_in_session", "watch/simulation item inside local session"
    if phase not in ACTIVE_SESSION_PHASES:
        return "outside_session", "wait for city-local thermal window"
    return "blocked_or_learning", "not money-ready; keep learning/repair queue"


def score_row(status: str, phase: str, money_status: str, forward_core: Mapping[str, Any] | None, pre: Mapping[str, Any] | None) -> int:
    score = 0
    if phase in ACTIVE_SESSION_PHASES:
        score += 25
    if money_status == "manual_micro_ready":
        score += 90
    elif money_status == "manual_micro_review":
        score += 70
    elif money_status == "paper_rehearsal":
        score += 45
    elif money_status == "watch_only":
        score += 25
    if str((forward_core or {}).get("outcome") or "") == "forward_core_clean":
        score += 55
    if str((pre or {}).get("verdict") or "") == "pre_helicopter_rehearsal_candidate":
        score += 45
    if status in {"lesson_only_after_fact", "city_repair_first"}:
        score -= 60
    if status == "watchable_outside_session":
        score -= 15
    return score


def build_payload(
    *,
    execution_money_json: Path = EXECUTION_MONEY_JSON,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    forward_core_json: Path = FORWARD_CORE_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    money_payload = read_json(execution_money_json)
    decision_payload = read_json(strategy_decision_json)
    forward_core_payload = read_json(forward_core_json)
    forward_monitor_payload = read_json(forward_monitor_json)
    pre_payload = read_json(pre_helicopter_json)
    active_payload = read_json(active_window_json)
    city_payload = read_json(city_money_json)
    temp_core_payload = read_json(temperature_core_json)
    heating_payload = read_json(heating_path_json)

    money_exact = index_exact(money_payload)
    money_pair = index_pair(money_payload)
    decision_exact = index_exact(decision_payload)
    decision_pair = index_pair(decision_payload)
    forward_core_exact = index_exact(forward_core_payload)
    forward_core_pair = index_pair(forward_core_payload)
    forward_monitor_exact = index_exact(forward_monitor_payload)
    forward_monitor_pair = index_pair(forward_monitor_payload)
    pre_exact = index_exact(pre_payload)
    pre_pair = index_pair(pre_payload)
    active_by_icao = active_window_index(active_payload)
    city_by_icao = city_index(city_payload)
    temp_core_by_icao = city_index(temp_core_payload)
    heating_by_icao = city_index(heating_payload)

    output_rows: list[dict[str, Any]] = []
    keys = collect_keys(money_payload, decision_payload, forward_core_payload, forward_monitor_payload, pre_payload)
    for key in sorted(keys, key=lambda item: (item[0], item[1], item[2], item[3] if item[3] is not None else -1.0)):
        icao, strategy, side, bucket = key
        probe = {"icao": icao, "strategy": strategy, "side": side, "bucket": bucket}
        money = match_row(probe, money_exact, money_pair)
        decision = match_row(probe, decision_exact, decision_pair)
        forward_core = match_row(probe, forward_core_exact, forward_core_pair)
        forward_monitor = match_row(probe, forward_monitor_exact, forward_monitor_pair)
        pre = match_row(probe, pre_exact, pre_pair)
        active = active_by_icao.get(icao)
        city = city_by_icao.get(icao)
        temp_core = temp_core_by_icao.get(icao)
        heating = heating_by_icao.get(icao)
        tz_name, local_time, local_hour, local_hour_float, region = local_context(icao, generated_at)
        phase = session_phase(local_hour_float, active)
        money_status = str((money or {}).get("money_status") or (decision or {}).get("decision") or "missing")
        blockers = unique_list(
            listify((money or {}).get("blockers"))
            + listify((decision or {}).get("blockers"))
            + listify((forward_monitor or {}).get("blockers"))
            + listify((pre or {}).get("blockers")),
            limit=12,
        )
        status, next_action = classify(
            money_status=money_status,
            phase=phase,
            blockers=blockers,
            forward_core=forward_core,
            pre=pre,
            city=city,
            temp_core=temp_core,
            heating_path=heating,
        )
        price = (
            (money or {}).get("price")
            or (decision or {}).get("price")
            or (pre or {}).get("current_price")
            or (forward_core or {}).get("entry_price")
        )
        output_rows.append(
            {
                "session_status": status,
                "session_score": score_row(status, phase, money_status, forward_core, pre),
                "next_action": next_action,
                "icao": icao,
                "city": (money or {}).get("city") or (decision or {}).get("city") or (active or {}).get("city") or icao,
                "region": region,
                "timezone": tz_name,
                "local_time": local_time,
                "local_hour": local_hour,
                "session_phase": phase,
                "active_window_source": "thermal_core_active_window_audit" if active else "fallback_clock_window",
                "active_warm_window_local": (active or {}).get("active_warm_window_local"),
                "peak_plateau_window_local": (active or {}).get("peak_plateau_window_local"),
                "post_peak_review_window_local": (active or {}).get("post_peak_review_window_local"),
                "strategy": strategy,
                "side": side,
                "bucket": bucket,
                "price": price,
                "money_status": money_status,
                "strategy_decision": (decision or {}).get("decision"),
                "forward_core_outcome": (forward_core or {}).get("outcome"),
                "forward_monitor_status": (forward_monitor or {}).get("monitor_status"),
                "pre_signal_verdict": (pre or {}).get("verdict"),
                "city_money_status": (city or {}).get("money_status") or (city or {}).get("status"),
                "core_verdict": (temp_core or {}).get("core_verdict"),
                "temperature_phase": (temp_core or {}).get("temperature_phase"),
                "thermal_class": (temp_core or {}).get("thermal_class"),
                "hours_to_peak": (temp_core or {}).get("hours_to_peak"),
                "heating_path": (heating or {}).get("heating_path"),
                "early_signal_verdict": (heating or {}).get("early_signal_verdict"),
                "heating_path_explanation": (heating or {}).get("explanation"),
                "blockers": blockers,
                "money_allowed_by_this_report": False,
                "real_orders_sent": 0,
                "live_flags_changed": False,
            }
        )

    output_rows.sort(key=lambda row: (-int(row.get("session_score") or 0), str(row.get("region") or ""), str(row.get("icao") or "")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "read_only_global_market_session_watch",
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(output_rows),
        "rows": output_rows,
    }


def summarize(output_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("session_status")) for row in output_rows)
    by_region = Counter(str(row.get("region")) for row in output_rows)
    by_phase = Counter(str(row.get("session_phase")) for row in output_rows)
    risky = [
        row for row in output_rows
        if row.get("session_status") in {"watchable_outside_session", "lesson_only_after_fact", "city_repair_first"}
    ]
    top = list(output_rows[:15])
    return {
        "rows": len(output_rows),
        "active_session_rows": sum(1 for row in output_rows if row.get("session_phase") in ACTIVE_SESSION_PHASES),
        "watchable_rows": sum(1 for row in output_rows if row.get("money_status") in WATCHABLE_STATUSES),
        "watchable_outside_session": by_status.get("watchable_outside_session", 0),
        "after_fact_lessons": by_status.get("lesson_only_after_fact", 0),
        "city_repair_first": by_status.get("city_repair_first", 0),
        "by_session_status": dict(by_status),
        "by_region": dict(by_region),
        "by_session_phase": dict(by_phase),
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "top_session_watch": [
            {
                "icao": row.get("icao"),
                "region": row.get("region"),
                "local_time": row.get("local_time"),
                "phase": row.get("session_phase"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "price": row.get("price"),
                "status": row.get("session_status"),
                "score": row.get("session_score"),
                "next_action": row.get("next_action"),
                "blockers": row.get("blockers"),
            }
            for row in top
        ],
        "top_possible_misses": [
            {
                "icao": row.get("icao"),
                "region": row.get("region"),
                "phase": row.get("session_phase"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "status": row.get("session_status"),
                "next_action": row.get("next_action"),
            }
            for row in sorted(risky, key=lambda item: (-int(item.get("session_score") or 0), str(item.get("icao") or "")))[:15]
        ],
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_rows = rows(payload)
    if output_rows:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(output_rows[0].keys()))
            writer.writeheader()
            writer.writerows(output_rows)
    summary = payload.get("summary", {})
    lines = [
        "# Market Session Execution Watch",
        "",
        f"Generated: {payload.get('generated_at_utc')}",
        "",
        "Read-only: no live flags, no risk-limit changes, no orders.",
        "",
        "## Summary",
        "",
        f"- rows: {summary.get('rows')}",
        f"- active_session_rows: {summary.get('active_session_rows')}",
        f"- watchable_rows: {summary.get('watchable_rows')}",
        f"- watchable_outside_session: {summary.get('watchable_outside_session')}",
        f"- after_fact_lessons: {summary.get('after_fact_lessons')}",
        f"- city_repair_first: {summary.get('city_repair_first')}",
        f"- statuses: `{summary.get('by_session_status')}`",
        f"- regions: `{summary.get('by_region')}`",
        "",
        "## Top Session Watch",
        "",
    ]
    for row in summary.get("top_session_watch", []):
        lines.append(
            f"- `{row.get('icao')}` {row.get('region')} {row.get('strategy')} {row.get('side')} "
            f"{row.get('bucket')} price={row.get('price')} phase={row.get('phase')} "
            f"status={row.get('status')} score={row.get('score')}"
        )
    lines.extend(["", "## Top Possible Misses", ""])
    for row in summary.get("top_possible_misses", []):
        lines.append(
            f"- `{row.get('icao')}` {row.get('region')} {row.get('strategy')} {row.get('side')} "
            f"{row.get('bucket')} phase={row.get('phase')} status={row.get('status')}: {row.get('next_action')}"
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload["summary"]
    print(
        "market_session_execution_watch "
        f"rows={summary['rows']} active={summary['active_session_rows']} "
        f"watchable={summary['watchable_rows']} outside={summary['watchable_outside_session']} "
        f"after_fact={summary['after_fact_lessons']}"
    )


if __name__ == "__main__":
    main()
