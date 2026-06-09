#!/usr/bin/env python3
"""City-level timing board for warmup, entry windows, and late blocks.

This board is read-only. It does not send Telegram messages, place orders,
change live flags, or change risk limits. It explains whether each known city
is currently preheat-only, inside the local entry/watch window, or too late for
Telegram/watch signals.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import (  # noqa: E402
    ICAO_TIMEZONES,
    SNIPER_WINDOWS,
    TRADING_WINDOW_CLOSE_HOUR,
    TRADING_WINDOW_OPEN_HOUR,
    TimeOracle,
)
from project_paths import BASE_DIR  # noqa: E402
from scripts.board_io import read_json, write_outputs as write_board_outputs  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.csv"

STRICT_PERMISSION = "paper_sim_weather_supported"
SOFT_PERMISSION = "paper_sim_weather_supported_soft"
MORNING_PREHEAT_START_HOUR = 6.0

LOCAL_TIMEZONE_FALLBACKS = {
    "LLBG": "Asia/Jerusalem",
    "LTFM": "Europe/Istanbul",
    "UUWW": "Europe/Moscow",
    "LTAC": "Europe/Istanbul",
    "EGLC": "Europe/London",
    "ZSPD": "Asia/Shanghai",
    "ZSQD": "Asia/Shanghai",
    "RJTT": "Asia/Tokyo",
    "EDDM": "Europe/Berlin",
    "LFPG": "Europe/Paris",
    "LFPB": "Europe/Paris",
    "EPWA": "Europe/Warsaw",
    "EHAM": "Europe/Amsterdam",
    "LEMD": "Europe/Madrid",
    "EFHK": "Europe/Helsinki",
    "NZWN": "Pacific/Auckland",
    "HKO": "Asia/Hong_Kong",
    "VHHH": "Asia/Hong_Kong",
    "KLGA": "America/New_York",
    "KLAX": "America/Los_Angeles",
    "KSEA": "America/Los_Angeles",
    "KAUS": "America/Chicago",
    "KDAL": "America/Chicago",
    "KATL": "America/New_York",
    "KHOU": "America/Chicago",
    "KORD": "America/Chicago",
    "KMIA": "America/New_York",
    "LIMC": "Europe/Rome",
    "RKSI": "Asia/Seoul",
    "RKPK": "Asia/Seoul",
    "RCSS": "Asia/Taipei",
    "ZGSZ": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
    "WSSS": "Asia/Singapore",
    "KDEN": "America/Denver",
    "KBKF": "America/Denver",
    "MMMX": "America/Mexico_City",
    "ZBAA": "Asia/Shanghai",
    "SAEZ": "America/Argentina/Buenos_Aires",
    "WMKK": "Asia/Kuala_Lumpur",
    "RPLL": "Asia/Manila",
    "OEJN": "Asia/Riyadh",
    "VILK": "Asia/Kolkata",
    "ZHHH": "Asia/Shanghai",
    "KSFO": "America/Los_Angeles",
    "ZUCK": "Asia/Shanghai",
    "SBGR": "America/Sao_Paulo",
    "FACT": "Africa/Johannesburg",
    "OPKC": "Asia/Karachi",
    "CYYZ": "America/Toronto",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: str) -> datetime:
    raw = str(value or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def icao_of(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("source_icao") or "").strip().upper()


def first_by_icao(items: list[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in items:
        icao = icao_of(row)
        if icao and icao not in out:
            out[icao] = row
    return out


def timezone_for(icao: str) -> str:
    code = str(icao or "").upper()
    return LOCAL_TIMEZONE_FALLBACKS.get(code) or ICAO_TIMEZONES.get(code) or ""


def city_for(icao: str, *maps: Mapping[str, Mapping[str, Any]]) -> str | None:
    for mapping in maps:
        row = mapping.get(icao)
        if row and row.get("city"):
            return str(row.get("city"))
    return None


def paper_counts(items: list[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for row in items:
        icao = icao_of(row)
        if not icao:
            continue
        bucket = out.setdefault(
            icao,
            {
                "strict_supported_rows": 0,
                "soft_supported_rows": 0,
                "strict_pending_rows": 0,
                "soft_pending_rows": 0,
            },
        )
        permission = str(row.get("paper_permission") or "")
        outcome = str(row.get("paper_outcome") or "")
        if permission == STRICT_PERMISSION:
            bucket["strict_supported_rows"] += 1
            if outcome == "paper_pending_truth":
                bucket["strict_pending_rows"] += 1
        elif permission == SOFT_PERMISSION:
            bucket["soft_supported_rows"] += 1
            if outcome == "paper_pending_truth":
                bucket["soft_pending_rows"] += 1
    return out


def action_for(phase: str, timing_state: str, minutes_until_open: int, minutes_until_close: int) -> str:
    if phase == "PRE_MARKET":
        return "wait_preheat" if minutes_until_open else "wait_local_entry_window"
    if phase == "POST_CLOSE":
        return "block_late_local_time"
    if timing_state == "entry_window":
        return "entry_window_open_if_core_ready"
    if timing_state == "too_early_preheat":
        return "paper_watch_only_preheat"
    if timing_state in {"late_hold", "too_late_entry", "too_late_context"}:
        return "late_watch_only_no_tg"
    if minutes_until_close <= 0:
        return "block_late_local_time"
    return "local_window_open_need_core_confirmation"


def timing_status(phase: str, timing_state: str) -> str:
    if phase == "PRE_MARKET":
        return "preheat_wait"
    if phase == "POST_CLOSE":
        return "post_close_block"
    if timing_state == "entry_window":
        return "entry_window"
    if timing_state == "too_early_preheat":
        return "preheat_watch_only"
    if timing_state in {"late_hold", "too_late_entry", "too_late_context"}:
        return "late_watch_only"
    return "sniper_window_watch"


def city_row(
    icao: str,
    *,
    generated_dt: datetime,
    preflip: Mapping[str, Any],
    decision: Mapping[str, Any],
    counts: Mapping[str, int],
    city: str | None,
) -> dict[str, Any]:
    tz_name = timezone_for(icao)
    gate = TimeOracle.temporal_gate(icao, now_utc=generated_dt, timezone_name=tz_name or None)
    phase = str(gate.get("phase") or "")
    timing_state = str(preflip.get("entry_timing_state") or "")
    minutes_until_open = int(gate.get("minutes_until_open") or 0)
    minutes_until_close = int(gate.get("minutes_until_close") or 0)
    status = timing_status(phase, timing_state)
    action = action_for(phase, timing_state, minutes_until_open, minutes_until_close)
    local_time = gate.get("local_time")
    return {
        "icao": icao,
        "city": city,
        "timezone": tz_name,
        "local_time": local_time.isoformat() if hasattr(local_time, "isoformat") else str(local_time or ""),
        "local_hour": gate.get("local_hour"),
        "morning_preheat_start_hour": MORNING_PREHEAT_START_HOUR,
        "entry_open_hour": gate.get("open_hour"),
        "entry_close_hour": gate.get("close_hour"),
        "minutes_until_entry_open": minutes_until_open,
        "minutes_until_entry_close": minutes_until_close,
        "temporal_phase": phase,
        "timing_status": status,
        "recommended_action": action,
        "tg_timing_allowed": action == "entry_window_open_if_core_ready",
        "paper_watch_allowed": phase in {"PRE_MARKET", "SNIPER_WINDOW"},
        "sniper_configured": bool(gate.get("sniper_configured")),
        "watch_phase_end": gate.get("watch_phase_end"),
        "temporal_gate_close": gate.get("temporal_gate_close"),
        "entry_timing_state": timing_state or None,
        "temperature_phase": preflip.get("temperature_phase"),
        "heating_path": preflip.get("heating_path") or decision.get("heating_path"),
        "strategy_core_gate": preflip.get("strategy_core_gate"),
        "alert_status": preflip.get("alert_status"),
        "brain_verdict": decision.get("brain_verdict"),
        "strict_supported_rows": int(counts.get("strict_supported_rows") or 0),
        "soft_supported_rows": int(counts.get("soft_supported_rows") or 0),
        "strict_pending_rows": int(counts.get("strict_pending_rows") or 0),
        "soft_pending_rows": int(counts.get("soft_pending_rows") or 0),
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    preflip_json: Path = PREFLIP_JSON,
    decision_json: Path = DECISION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_dt(generated)
    paper_items = rows(read_json(paper_json))
    preflip_items = rows(read_json(preflip_json))
    decision_items = rows(read_json(decision_json))
    preflip_map = first_by_icao(preflip_items)
    decision_map = first_by_icao(decision_items)
    counts_map = paper_counts(paper_items)
    known_icaos = sorted(
        set(LOCAL_TIMEZONE_FALLBACKS)
        | set(ICAO_TIMEZONES)
        | set(SNIPER_WINDOWS)
        | set(preflip_map)
        | set(decision_map)
        | set(counts_map)
    )
    out_rows = [
        city_row(
            icao,
            generated_dt=generated_dt,
            preflip=preflip_map.get(icao, {}),
            decision=decision_map.get(icao, {}),
            counts=counts_map.get(icao, {}),
            city=city_for(icao, preflip_map, decision_map),
        )
        for icao in known_icaos
    ]
    by_status = Counter(str(row.get("timing_status") or "unknown") for row in out_rows)
    by_action = Counter(str(row.get("recommended_action") or "unknown") for row in out_rows)
    currently_tg_timing_allowed = [row["icao"] for row in out_rows if row.get("tg_timing_allowed")]
    post_close = [row["icao"] for row in out_rows if row.get("timing_status") == "post_close_block"]
    preheat_wait = [row["icao"] for row in out_rows if row.get("timing_status") == "preheat_wait"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_city_entry_timing_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_timing_status": dict(by_status),
            "by_recommended_action": dict(by_action),
            "currently_tg_timing_allowed_icaos": currently_tg_timing_allowed,
            "post_close_block_icaos": post_close,
            "preheat_wait_icaos": preheat_wait,
            "default_morning_preheat_start_hour": MORNING_PREHEAT_START_HOUR,
            "default_entry_open_hour": TRADING_WINDOW_OPEN_HOUR,
            "default_entry_close_hour": TRADING_WINDOW_CLOSE_HOUR,
            "next_action": "use this board to separate local timing from model/source/price gates",
        },
        "rows": out_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "preflip_json": str(preflip_json),
            "decision_json": str(decision_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain City Entry Timing Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only local timing control. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Timing status: `{summary.get('by_timing_status')}`",
        f"- Recommended action: `{summary.get('by_recommended_action')}`",
        f"- TG timing allowed ICAOs: `{summary.get('currently_tg_timing_allowed_icaos')}`",
        f"- Post-close blocked ICAOs: `{summary.get('post_close_block_icaos')}`",
        "",
        "| ICAO | City | Local time | Open | Close | Status | Action | Preflip timing | Strict | Soft |",
        "|---:|---|---|---:|---:|---|---|---|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if not (
            row.get("strict_pending_rows")
            or row.get("soft_pending_rows")
            or row.get("entry_timing_state")
            or row.get("brain_verdict")
            or row.get("timing_status") in {"entry_window", "post_close_block"}
        ):
            continue
        lines.append(
            "| `{icao}` | {city} | `{local_time}` | {open_hour} | {close_hour} | {status} | {action} | {entry} | {strict} | {soft} |".format(
                icao=row.get("icao"),
                city=row.get("city") or "",
                local_time=str(row.get("local_time") or "")[:19],
                open_hour=row.get("entry_open_hour"),
                close_hour=row.get("entry_close_hour"),
                status=row.get("timing_status"),
                action=row.get("recommended_action"),
                entry=row.get("entry_timing_state") or "",
                strict=row.get("strict_pending_rows"),
                soft=row.get("soft_pending_rows"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "timezone",
    "local_time",
    "local_hour",
    "morning_preheat_start_hour",
    "entry_open_hour",
    "entry_close_hour",
    "minutes_until_entry_open",
    "minutes_until_entry_close",
    "temporal_phase",
    "timing_status",
    "recommended_action",
    "tg_timing_allowed",
    "paper_watch_allowed",
    "sniper_configured",
    "watch_phase_end",
    "temporal_gate_close",
    "entry_timing_state",
    "temperature_phase",
    "heating_path",
    "strategy_core_gate",
    "alert_status",
    "brain_verdict",
    "strict_supported_rows",
    "soft_supported_rows",
    "strict_pending_rows",
    "soft_pending_rows",
    "read_only",
    "real_orders_sent",
    "live_flags_changed",
    "risk_limits_changed",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_board_outputs(
        payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        render_markdown=render_markdown,
        csv_fieldnames=CSV_FIELDS,
    )


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
