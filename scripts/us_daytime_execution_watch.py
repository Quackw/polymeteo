#!/usr/bin/env python3
"""US daytime execution watch.

This board keeps US weather markets visible during their local trading day.
It is intentionally read-only: no live flags, no risk limits, no orders.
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

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXECUTION_MONEY_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
FORWARD_CORE_JSON = ANALYSIS_DIR / "forward_core_evidence_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
BLOCKED_WINNERS_JSON = ANALYSIS_DIR / "blocked_winners_vs_allowed_losers_audit.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "us_daytime_execution_watch.json"
OUTPUT_MD = ANALYSIS_DIR / "us_daytime_execution_watch.md"
OUTPUT_CSV = ANALYSIS_DIR / "us_daytime_execution_watch.csv"

US_CITIES: dict[str, dict[str, str]] = {
    "KATL": {"city": "Atlanta / Hartsfield-Jackson", "tz": "America/New_York", "group": "US_EAST"},
    "KBKF": {"city": "Denver / Buckley", "tz": "America/Denver", "group": "US_MOUNTAIN"},
    "KDAL": {"city": "Dallas / Love Field", "tz": "America/Chicago", "group": "US_CENTRAL"},
    "KAUS": {"city": "Austin / Bergstrom", "tz": "America/Chicago", "group": "US_CENTRAL"},
    "KHOU": {"city": "Houston / Hobby", "tz": "America/Chicago", "group": "US_CENTRAL"},
    "KLAX": {"city": "Los Angeles / LAX", "tz": "America/Los_Angeles", "group": "US_PACIFIC"},
    "KLGA": {"city": "NYC / LaGuardia", "tz": "America/New_York", "group": "US_EAST"},
    "KMIA": {"city": "Miami / International", "tz": "America/New_York", "group": "US_EAST"},
    "KORD": {"city": "Chicago / O'Hare", "tz": "America/Chicago", "group": "US_CENTRAL"},
    "KSEA": {"city": "Seattle / Sea-Tac", "tz": "America/Los_Angeles", "group": "US_PACIFIC"},
    "KSFO": {"city": "San Francisco", "tz": "America/Los_Angeles", "group": "US_PACIFIC"},
}

WATCHABLE_MONEY_STATUS = {"manual_micro_ready", "manual_micro_review", "paper_rehearsal", "watch_only"}
ACTIVE_PHASES = {"morning_build", "midday_active", "afternoon_closeout"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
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


def latest_by_signal(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] in US_CITIES and key[1] and key[2]:
            out[key] = row
    return out


def latest_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] in US_CITIES and key[1] and key[2]:
            out[key] = row
    return out


def city_index(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao in US_CITIES:
            out[icao] = row
    return out


def match_row(
    row: Mapping[str, Any],
    exact: Mapping[tuple[str, str, str, float | None], Mapping[str, Any]],
    pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    return exact.get(signal_key(row)) or pair.get(pair_key(row))


def local_window_phase(icao: str, generated_at_utc: str) -> tuple[str, str, int | None]:
    meta = US_CITIES.get(icao, {})
    tz_name = meta.get("tz") or "UTC"
    utc_dt = parse_dt(generated_at_utc)
    if ZoneInfo is None:
        return "unknown", utc_dt.isoformat(), None
    local_dt = utc_dt.astimezone(ZoneInfo(tz_name))
    hour = local_dt.hour
    if hour < 7:
        phase = "pre_day"
    elif hour < 10:
        phase = "morning_build"
    elif hour < 15:
        phase = "midday_active"
    elif hour < 19:
        phase = "afternoon_closeout"
    else:
        phase = "post_day"
    return phase, local_dt.replace(microsecond=0).isoformat(), hour


def collect_keys(*payloads: Mapping[str, Any]) -> set[tuple[str, str, str, float | None]]:
    keys: set[tuple[str, str, str, float | None]] = set()
    for payload in payloads:
        for row in rows(payload):
            key = signal_key(row)
            if key[0] in US_CITIES and key[1] and key[2]:
                keys.add(key)
    return keys


def row_score(
    money_status: str,
    phase: str,
    forward_core: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    bwla: Mapping[str, Any] | None,
    blockers: Sequence[str],
) -> int:
    score = 0
    if phase in ACTIVE_PHASES:
        score += 20
    if money_status == "manual_micro_ready":
        score += 90
    elif money_status == "manual_micro_review":
        score += 70
    elif money_status == "paper_rehearsal":
        score += 45
    elif money_status == "watch_only":
        score += 25
    if str((forward_core or {}).get("outcome") or "") == "forward_core_clean":
        score += 60
    elif str((forward_core or {}).get("outcome") or "") == "forward_core_developing":
        score += 25
    if str((pre or {}).get("verdict") or "") == "pre_helicopter_rehearsal_candidate":
        score += 50
    if str((bwla or {}).get("audit_class") or "") == "allowed_winner":
        score += 20
    if any("after_fact" in blocker for blocker in blockers):
        score -= 45
    if any("missing_current_pre_helicopter_signal" in blocker for blocker in blockers):
        score -= 12
    if any("strategy_without_core" in blocker for blocker in blockers):
        score -= 10
    return score


def classify_us_watch(
    money_status: str,
    phase: str,
    forward_core: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    blockers: Sequence[str],
) -> tuple[str, str]:
    if any("after_fact" in blocker for blocker in blockers):
        return "blocked_after_fact", "US signal already moved; record as lesson only"
    if money_status == "manual_micro_ready":
        return "manual_review_only", "manual package review only; still no automatic order"
    if str((forward_core or {}).get("outcome") or "") == "forward_core_clean":
        return "forward_clean_review", "forward-clean evidence exists; inspect before any manual package"
    if str((pre or {}).get("verdict") or "") == "pre_helicopter_rehearsal_candidate":
        return "pre_signal_rehearsal", "current pre-helicopter signal; paper/simulation only"
    if money_status == "paper_rehearsal":
        return "paper_rehearsal", "US signal is in simulation; wait for current pre/forward proof"
    if money_status == "watch_only":
        return "watch_only", "US signal is watch-only; keep quote path collection"
    if phase not in ACTIVE_PHASES:
        return "outside_us_day_window", "wait for US local morning/midday window"
    return "blocked_or_repair", "do not trade; repair blockers first"


def build_row(
    key: tuple[str, str, str, float | None],
    *,
    generated_at_utc: str,
    money: Mapping[str, Any] | None,
    decision: Mapping[str, Any] | None,
    forward_core: Mapping[str, Any] | None,
    forward_monitor: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    bwla: Mapping[str, Any] | None,
    city: Mapping[str, Any] | None,
) -> dict[str, Any]:
    icao, strategy, side, bucket = key
    meta = US_CITIES[icao]
    phase, local_time, local_hour = local_window_phase(icao, generated_at_utc)
    money_status = str((money or {}).get("money_status") or (decision or {}).get("decision") or "missing")
    blockers = unique_list(
        listify((money or {}).get("blockers"))
        + listify((decision or {}).get("blockers"))
        + listify((forward_monitor or {}).get("blockers"))
        + listify((pre or {}).get("blockers"))
        + listify((bwla or {}).get("blockers")),
        limit=14,
    )
    status, next_action = classify_us_watch(money_status, phase, forward_core, pre, blockers)
    score = row_score(money_status, phase, forward_core, pre, bwla, blockers)
    price = (
        (money or {}).get("price")
        or (decision or {}).get("price")
        or (pre or {}).get("current_price")
        or (forward_core or {}).get("entry_price")
        or (bwla or {}).get("entry_price")
    )
    return {
        "us_watch_status": status,
        "us_watch_score": score,
        "next_action": next_action,
        "icao": icao,
        "city": (money or {}).get("city") or (decision or {}).get("city") or meta["city"],
        "us_group": meta["group"],
        "station_timezone": meta["tz"],
        "local_time": local_time,
        "local_hour": local_hour,
        "us_window_phase": phase,
        "strategy": strategy,
        "side": side,
        "bucket": bucket,
        "price": price,
        "money_status": money_status,
        "strategy_decision": (decision or {}).get("decision"),
        "core_alignment": (money or {}).get("core_alignment"),
        "forward_core_outcome": (forward_core or {}).get("outcome"),
        "forward_core_move": (forward_core or {}).get("move_from_entry_to_max"),
        "forward_core_entry": (forward_core or {}).get("entry_price"),
        "forward_monitor_status": (forward_monitor or {}).get("monitor_status"),
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_priority": (pre or {}).get("priority"),
        "simulation_audit_class": (bwla or {}).get("audit_class"),
        "simulation_outcome": (bwla or {}).get("outcome"),
        "simulation_move": (bwla or {}).get("move_from_entry_to_max"),
        "city_money_status": (city or {}).get("money_status") or (city or {}).get("status"),
        "blockers": blockers,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("us_watch_status")) for row in out_rows)
    by_phase = Counter(str(row.get("us_window_phase")) for row in out_rows)
    by_group = Counter(str(row.get("us_group")) for row in out_rows)
    by_icao = Counter(str(row.get("icao")) for row in out_rows)
    active_rows = [row for row in out_rows if row.get("us_window_phase") in ACTIVE_PHASES]
    watchable = [row for row in out_rows if row.get("money_status") in WATCHABLE_MONEY_STATUS]
    top = sorted(out_rows, key=lambda row: (-int(row.get("us_watch_score") or 0), str(row.get("icao") or "")))[:10]
    return {
        "rows": len(out_rows),
        "active_window_rows": len(active_rows),
        "watchable_rows": len(watchable),
        "by_us_watch_status": dict(by_status),
        "by_us_window_phase": dict(by_phase),
        "by_us_group": dict(by_group),
        "by_icao": dict(by_icao),
        "manual_micro_ready": by_status.get("manual_review_only", 0),
        "forward_clean_review": by_status.get("forward_clean_review", 0),
        "pre_signal_rehearsal": by_status.get("pre_signal_rehearsal", 0),
        "paper_rehearsal": by_status.get("paper_rehearsal", 0),
        "watch_only": by_status.get("watch_only", 0),
        "blocked_after_fact": by_status.get("blocked_after_fact", 0),
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "top_us_watch": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "price": row.get("price"),
                "status": row.get("us_watch_status"),
                "phase": row.get("us_window_phase"),
                "score": row.get("us_watch_score"),
                "next_action": row.get("next_action"),
                "blockers": row.get("blockers"),
            }
            for row in top
        ],
    }


def build_payload(
    *,
    execution_money_json: Path = EXECUTION_MONEY_JSON,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    forward_core_json: Path = FORWARD_CORE_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    blocked_winners_json: Path = BLOCKED_WINNERS_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    money_payload = read_json(execution_money_json)
    decision_payload = read_json(strategy_decision_json)
    forward_core_payload = read_json(forward_core_json)
    forward_monitor_payload = read_json(forward_monitor_json)
    pre_payload = read_json(pre_helicopter_json)
    bwla_payload = read_json(blocked_winners_json)
    city_payload = read_json(city_money_json)

    money_exact = latest_by_signal(money_payload)
    money_pair = latest_by_pair(money_payload)
    decision_exact = latest_by_signal(decision_payload)
    decision_pair = latest_by_pair(decision_payload)
    forward_core_exact = latest_by_signal(forward_core_payload)
    forward_core_pair = latest_by_pair(forward_core_payload)
    forward_monitor_exact = latest_by_signal(forward_monitor_payload)
    forward_monitor_pair = latest_by_pair(forward_monitor_payload)
    pre_exact = latest_by_signal(pre_payload)
    pre_pair = latest_by_pair(pre_payload)
    bwla_exact = latest_by_signal(bwla_payload)
    bwla_pair = latest_by_pair(bwla_payload)
    city_by_icao = city_index(city_payload)

    keys = collect_keys(
        money_payload,
        decision_payload,
        forward_core_payload,
        forward_monitor_payload,
        pre_payload,
        bwla_payload,
    )
    out_rows: list[dict[str, Any]] = []
    for key in sorted(keys, key=lambda item: (item[0], item[1], item[2], item[3] if item[3] is not None else -1.0)):
        probe = {"icao": key[0], "strategy": key[1], "side": key[2], "bucket": key[3]}
        out_rows.append(
            build_row(
                key,
                generated_at_utc=generated_at,
                money=match_row(probe, money_exact, money_pair),
                decision=match_row(probe, decision_exact, decision_pair),
                forward_core=match_row(probe, forward_core_exact, forward_core_pair),
                forward_monitor=match_row(probe, forward_monitor_exact, forward_monitor_pair),
                pre=match_row(probe, pre_exact, pre_pair),
                bwla=match_row(probe, bwla_exact, bwla_pair),
                city=city_by_icao.get(key[0]),
            )
        )

    out_rows.sort(key=lambda row: (-int(row.get("us_watch_score") or 0), str(row.get("icao") or "")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "mode": "read_only_us_daytime_execution_watch",
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "execution_money": str(execution_money_json),
            "strategy_decision": str(strategy_decision_json),
            "forward_core": str(forward_core_json),
            "forward_monitor": str(forward_monitor_json),
            "pre_helicopter": str(pre_helicopter_json),
            "blocked_winners": str(blocked_winners_json),
            "city_money": str(city_money_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    out_rows = rows(payload)
    if out_rows:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(out_rows[0].keys()))
            writer.writeheader()
            writer.writerows(out_rows)
    summary = payload.get("summary", {})
    lines = [
        "# US Daytime Execution Watch",
        "",
        f"Generated: {payload.get('generated_at_utc')}",
        "",
        "Read-only: no live flags, no risk-limit changes, no orders.",
        "",
        "## Summary",
        "",
        f"- rows: {summary.get('rows')}",
        f"- active_window_rows: {summary.get('active_window_rows')}",
        f"- watchable_rows: {summary.get('watchable_rows')}",
        f"- statuses: `{summary.get('by_us_watch_status')}`",
        f"- phases: `{summary.get('by_us_window_phase')}`",
        "",
        "## Top US Watch",
        "",
    ]
    for item in summary.get("top_us_watch", []):
        lines.append(
            f"- `{item.get('icao')}` {item.get('strategy')} {item.get('side')} "
            f"{item.get('bucket')} price={item.get('price')} status={item.get('status')} "
            f"phase={item.get('phase')} score={item.get('score')} blockers={item.get('blockers')}"
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload["summary"]
    print(
        "us_daytime_execution_watch "
        f"rows={summary['rows']} active={summary['active_window_rows']} "
        f"watchable={summary['watchable_rows']} statuses={summary['by_us_watch_status']}"
    )


if __name__ == "__main__":
    main()
