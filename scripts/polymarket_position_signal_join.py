#!/usr/bin/env python3
"""Join Polymarket account positions back to Polymeteo signals.

This is the account-learning bridge: every real account position becomes an
operator lesson with attribution, matched signal context, mark-to-market PnL,
closeout/replay state, and a next action.  It is read-only and never submits
or cancels orders.
"""

from __future__ import annotations

import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from project_paths import data_file


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ACCOUNT_IMPORT_JSON = ANALYSIS_DIR / "polymarket_account_positions_import.json"
LIVE_AUTOPSY_JSON = ANALYSIS_DIR / "live_trade_autopsy.json"
UNKNOWN_ATTRIBUTION_AUDIT_JSON = ANALYSIS_DIR / "polymarket_unknown_position_attribution_audit.json"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
AUTO_BOT_ORDERS_JSONL = data_file("auto_bot_orders.jsonl")
MICRO_LIVE_ENTRIES_JSONL = data_file("micro_live_entries.jsonl")
LESSON_LEDGER_JSONL = data_file("operator_position_lessons.jsonl")
LESSON_STATE_JSON = data_file("operator_position_lessons_state.json")
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_position_signal_join.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_position_signal_join.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> List[Mapping[str, Any]]:
    if not path.exists():
        return []
    rows: List[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            rows.append(row)
    return rows


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def contract_bucket(label: Any) -> Optional[float]:
    text = str(label or "").strip().lower()
    match = re.search(r"(-?\d+(?:\.\d+)?)", text)
    if not match:
        return None
    return safe_float(match.group(1))


def bucket_token(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return ""
    if abs(parsed - round(parsed)) < 1e-9:
        return str(int(round(parsed)))
    return f"{parsed:g}"


def local_date_from_slug(value: Any) -> str:
    slug = str(value or "")
    match = re.search(r"on-([a-z]+)-(\d{1,2})-(\d{4})", slug)
    if not match:
        return ""
    month_name, day, year = match.groups()
    months = {
        "january": 1,
        "february": 2,
        "march": 3,
        "april": 4,
        "may": 5,
        "june": 6,
        "july": 7,
        "august": 8,
        "september": 9,
        "october": 10,
        "november": 11,
        "december": 12,
    }
    month = months.get(month_name.lower())
    if not month:
        return ""
    return f"{int(year):04d}-{month:02d}-{int(day):02d}"


def signal_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("side") or "").upper(),
        bucket_token(row.get("bucket_c") if row.get("bucket_c") is not None else contract_bucket(row.get("contract_label"))),
        str(row.get("local_date") or local_date_from_slug(row.get("event_slug")) or ""),
    )


def position_key(position: Mapping[str, Any]) -> str:
    token_id = str(position.get("token_id") or "").strip()
    if token_id:
        return f"token:{token_id}"
    icao, side, bucket, local_date = signal_key(position)
    event_slug = str(position.get("event_slug") or "")
    return "|".join([icao, side, bucket, local_date or event_slug])


def unknown_audit_key(row: Mapping[str, Any]) -> str:
    token_id = str(row.get("token_id") or "").strip()
    if token_id:
        return f"token:{token_id}"
    icao, side, bucket, local_date = signal_key(row)
    event_slug = str(row.get("event_slug") or "")
    return "|".join([icao, side, bucket, local_date or event_slug])


def first_text(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def build_signal_indexes(rows: Sequence[Mapping[str, Any]]) -> Tuple[Dict[Tuple[str, str, str, str], Mapping[str, Any]], Dict[str, Mapping[str, Any]]]:
    by_signal: Dict[Tuple[str, str, str, str], Mapping[str, Any]] = {}
    by_token: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = signal_key(row)
        if all(key[:3]):
            by_signal.setdefault(key, row)
        for token_key in ("token_id", "yes_token_id", "no_token_id"):
            token = str(row.get(token_key) or "")
            if token:
                by_token.setdefault(token, row)
        execution = row.get("execution")
        if isinstance(execution, Mapping):
            request = execution.get("request")
            if isinstance(request, Mapping):
                token = str(request.get("token_id") or "")
                if token:
                    by_token.setdefault(token, row)
            for token_key in ("token_id", "yes_token_id", "no_token_id"):
                token = str(execution.get(token_key) or "")
                if token:
                    by_token.setdefault(token, row)
    return by_signal, by_token


def find_signal_match(
    position: Mapping[str, Any],
    *,
    signal_index: Mapping[Tuple[str, str, str, str], Mapping[str, Any]],
    token_index: Mapping[str, Mapping[str, Any]],
) -> Tuple[str, Optional[Mapping[str, Any]]]:
    token_id = str(position.get("token_id") or "")
    if token_id and token_id in token_index:
        return "token_id", token_index[token_id]
    key = signal_key(position)
    if key in signal_index:
        return "icao_side_bucket_date", signal_index[key]
    fuzzy = [row for row_key, row in signal_index.items() if row_key[:3] == key[:3]]
    if fuzzy:
        return "icao_side_bucket", fuzzy[-1]
    return "none", None


def replay_index(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str, str, str], Mapping[str, Any]]:
    output: Dict[Tuple[str, str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = signal_key(row)
        if all(key[:3]):
            output[key] = row
    return output


def unknown_audit_index(payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    rows = payload.get("classifications") if isinstance(payload.get("classifications"), list) else []
    output: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        key = unknown_audit_key(row)
        if key:
            output.setdefault(key, row)
    return output


def classify_lesson(
    position: Mapping[str, Any],
    *,
    signal: Optional[Mapping[str, Any]],
    replay: Optional[Mapping[str, Any]],
    unknown_audit: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, str]:
    attribution = str(position.get("attribution") or "")
    pnl = safe_float(position.get("unrealized_pnl_usd"), 0.0) or 0.0
    outcome = str((replay or {}).get("micro_outcome") or "")
    rule_match = str((signal or {}).get("rule_match") or (replay or {}).get("rule_match") or "")
    city_status = str((signal or {}).get("city_status") or (replay or {}).get("city_status") or "")

    unknown_class = str((unknown_audit or {}).get("classification") or "")
    if attribution == "account_position_not_in_local_ledger" and unknown_class == "derived_negative_risk_leg_from_external_no_fill":
        return (
            "derived_negative_risk_accounting_leg",
            "Quarantine from independent signal learning; attribute to the parent external NO exposure.",
        )
    if attribution == "account_position_not_in_local_ledger" and unknown_class == "external_direct_fill_not_in_bot_ledger":
        return (
            "external_direct_fill_not_in_bot_ledger",
            "Keep out of bot PnL until operator/manual attribution is confirmed.",
        )
    if attribution == "account_position_not_in_local_ledger":
        return "unknown_position_needs_attribution", "Map to bot ledger, add manual override, or quarantine from model learning."
    if attribution == "manual_operator_entered":
        return "manual_position_needs_operator_rationale", "Keep separated from bot performance; require manual thesis before training promotion."
    if outcome in {"NO_lose", "YES_lose"}:
        return "closed_real_loss", "Add no-go/cooldown evidence for this city-side-bucket class."
    if outcome in {"NO_win", "NO_win_real", "YES_win"}:
        return "closed_real_win", "Candidate evidence for promotion only if signal class repeats with enough closed wins."
    if rule_match == "dry_run_micro_probe" or city_status in {"micro_probe", "wait", "all_city_no_probe"}:
        return "live_micro_probe_needs_closeout", "Keep this class small or shadow-only until closeout proves repeatability."
    if pnl < 0:
        return "open_mark_to_market_drawdown", "Watch closeout; do not expand this class while unrealized drawdown persists."
    return "open_position_monitor", "Monitor mark-to-market and wait for settlement before promotion."


def build_lesson(
    position: Mapping[str, Any],
    *,
    signal_match_type: str,
    signal: Optional[Mapping[str, Any]],
    replay: Optional[Mapping[str, Any]],
    unknown_audit: Optional[Mapping[str, Any]],
    generated_at_utc: str,
) -> Dict[str, Any]:
    lesson_type, next_action = classify_lesson(position, signal=signal, replay=replay, unknown_audit=unknown_audit)
    return {
        "lesson_key": position_key(position),
        "generated_at_utc": generated_at_utc,
        "lesson_type": lesson_type,
        "next_action": next_action,
        "attribution": position.get("attribution"),
        "match_type": signal_match_type,
        "city": position.get("city"),
        "icao": position.get("icao"),
        "local_date": first_text(
            position.get("local_date"),
            local_date_from_slug(position.get("event_slug")),
            (signal or {}).get("local_date"),
            (replay or {}).get("local_date"),
        ),
        "side": position.get("side"),
        "contract_label": position.get("contract_label"),
        "bucket_c": contract_bucket(position.get("contract_label")),
        "shares": position.get("shares"),
        "entry_price": position.get("entry_price"),
        "mark_price": position.get("mark_price"),
        "cost_basis_usd": position.get("cost_basis_usd"),
        "current_value_usd": position.get("current_value_usd"),
        "unrealized_pnl_usd": position.get("unrealized_pnl_usd"),
        "unknown_attribution_audit": {
            "classification": (unknown_audit or {}).get("classification"),
            "confidence": (unknown_audit or {}).get("confidence"),
            "learning_action": (unknown_audit or {}).get("learning_action"),
            "parent_fill": (unknown_audit or {}).get("parent_fill"),
        },
        "signal": {
            "source": (signal or {}).get("source"),
            "mode": (signal or {}).get("mode"),
            "timestamp_utc": (signal or {}).get("timestamp_utc") or (signal or {}).get("ledger_timestamp_utc"),
            "rule_match": (signal or {}).get("rule_match"),
            "operator_action": (signal or {}).get("operator_action"),
            "city_status": (signal or {}).get("city_status"),
            "priority": (signal or {}).get("priority"),
            "confidence": (signal or {}).get("confidence"),
            "trust_level": (signal or {}).get("trust_level"),
            "edge_pct": (signal or {}).get("edge_pct"),
            "good_trade_detector": (signal or {}).get("good_trade_detector"),
            "execution_status": (signal or {}).get("execution_status"),
            "real_polymarket_order_sent": (signal or {}).get("real_polymarket_order_sent"),
        },
        "replay": {
            "micro_outcome": (replay or {}).get("micro_outcome"),
            "pnl_usd": (replay or {}).get("pnl_usd"),
            "settlement_yes": (replay or {}).get("settlement_yes"),
            "weather_fact_bucket_c": (replay or {}).get("weather_fact_bucket_c"),
            "weather_fact_max_c": (replay or {}).get("weather_fact_max_c"),
            "closeout_available": (replay or {}).get("closeout_available"),
        },
    }


def lesson_state_key(lesson: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(lesson.get("lesson_key") or ""),
            str(lesson.get("lesson_type") or ""),
            str(lesson.get("attribution") or ""),
            str((lesson.get("replay") or {}).get("micro_outcome") if isinstance(lesson.get("replay"), Mapping) else ""),
            str(lesson.get("unrealized_pnl_usd") or ""),
        ]
    )


def write_new_lessons(lessons: Sequence[Mapping[str, Any]], *, ledger_jsonl: Path, state_json: Path) -> int:
    state = read_json(state_json, {})
    seen = set(state.get("seen") if isinstance(state.get("seen"), list) else [])
    appended = 0
    for lesson in lessons:
        key = lesson_state_key(lesson)
        if key in seen:
            continue
        append_jsonl(ledger_jsonl, lesson)
        seen.add(key)
        appended += 1
    write_json(state_json, {"updated_at_utc": now_utc(), "seen": sorted(seen)})
    return appended


def build_payload(
    *,
    account_payload: Mapping[str, Any],
    bot_rows: Sequence[Mapping[str, Any]],
    replay_payload: Mapping[str, Any],
    autopsy_payload: Mapping[str, Any],
    unknown_audit_payload: Optional[Mapping[str, Any]] = None,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    positions = account_payload.get("positions") if isinstance(account_payload.get("positions"), list) else []
    replay_rows = replay_payload.get("rows") if isinstance(replay_payload.get("rows"), list) else []
    signal_index, token_index = build_signal_indexes(bot_rows)
    replay_by_key = replay_index([row for row in replay_rows if isinstance(row, Mapping)])
    audit_by_key = unknown_audit_index(unknown_audit_payload or {})

    lessons: List[Dict[str, Any]] = []
    for position in positions:
        if not isinstance(position, Mapping):
            continue
        match_type, signal = find_signal_match(position, signal_index=signal_index, token_index=token_index)
        key = signal_key(position)
        replay = replay_by_key.get(key)
        if replay is None and signal is not None:
            replay = replay_by_key.get(signal_key(signal))
        unknown_audit = audit_by_key.get(position_key(position))
        lessons.append(
            build_lesson(
                position,
                signal_match_type=match_type,
                signal=signal,
                replay=replay,
                unknown_audit=unknown_audit,
                generated_at_utc=generated,
            )
        )

    by_type: Dict[str, int] = {}
    by_attribution: Dict[str, int] = {}
    by_unknown_class: Dict[str, int] = {}
    for lesson in lessons:
        by_type[str(lesson.get("lesson_type") or "unknown")] = by_type.get(str(lesson.get("lesson_type") or "unknown"), 0) + 1
        by_attribution[str(lesson.get("attribution") or "unknown")] = (
            by_attribution.get(str(lesson.get("attribution") or "unknown"), 0) + 1
        )
        audit = lesson.get("unknown_attribution_audit")
        if isinstance(audit, Mapping) and audit.get("classification"):
            key = str(audit.get("classification"))
            by_unknown_class[key] = by_unknown_class.get(key, 0) + 1

    summary = {
        "positions": len(lessons),
        "matched_to_signal": sum(1 for lesson in lessons if lesson.get("match_type") != "none"),
        "unmatched": sum(1 for lesson in lessons if lesson.get("match_type") == "none"),
        "bot_live_positions": by_attribution.get("bot_live_order", 0),
        "manual_positions": by_attribution.get("manual_operator_entered", 0),
        "unknown_positions": by_attribution.get("account_position_not_in_local_ledger", 0),
        "unknown_refined_positions": sum(by_unknown_class.values()),
        "total_unrealized_pnl_usd": round(sum(safe_float(row.get("unrealized_pnl_usd"), 0.0) or 0.0 for row in lessons), 6),
        "by_lesson_type": by_type,
        "by_attribution": by_attribution,
        "by_unknown_attribution_classification": by_unknown_class,
        "account_import_status": account_payload.get("status"),
        "autopsy_account_positions": (
            (autopsy_payload.get("summary") or {}).get("account_positions")
            if isinstance(autopsy_payload.get("summary"), Mapping)
            else None
        ),
    }
    return {
        "generated_at_utc": generated,
        "mode": "polymarket_position_signal_join",
        "schema_version": 1,
        "summary": summary,
        "source_paths": {
            "account_import": str(ACCOUNT_IMPORT_JSON),
            "auto_bot_ledger": str(AUTO_BOT_ORDERS_JSONL),
            "micro_live_entries": str(MICRO_LIVE_ENTRIES_JSONL),
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
            "live_autopsy": str(LIVE_AUTOPSY_JSON),
            "unknown_attribution_audit": str(UNKNOWN_ATTRIBUTION_AUDIT_JSON),
            "lesson_ledger": str(LESSON_LEDGER_JSONL),
        },
        "lessons": lessons,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymarket Position Signal Join",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Positions: **{summary.get('positions', 0)}**",
        f"- Matched to signal: **{summary.get('matched_to_signal', 0)}**",
        f"- Unmatched: **{summary.get('unmatched', 0)}**",
        f"- Unrealized PnL: **${safe_float(summary.get('total_unrealized_pnl_usd'), 0.0):.2f}**",
        f"- Bot live: **{summary.get('bot_live_positions', 0)}**, manual: **{summary.get('manual_positions', 0)}**, unknown: **{summary.get('unknown_positions', 0)}**",
        "",
        "## Lesson Types",
    ]
    by_type = summary.get("by_lesson_type") if isinstance(summary.get("by_lesson_type"), Mapping) else {}
    if by_type:
        for name, count in sorted(by_type.items()):
            lines.append(f"- `{name}`: {count}")
    else:
        lines.append("- No lessons.")
    lessons = payload.get("lessons") if isinstance(payload.get("lessons"), list) else []
    lines.extend(
        [
            "",
            "## Position Lessons",
            "",
            "| City | Side | Contract | Attr | Match | PnL | Lesson | Next action |",
            "|---|---|---:|---|---|---:|---|---|",
        ]
    )
    for row in lessons:
        city = f"{row.get('city')} / {row.get('icao')}" if row.get("icao") else str(row.get("city") or "?")
        lines.append(
            "| {city} | {side} | {contract} | `{attr}` | `{match}` | ${pnl:.2f} | `{lesson}` | {action} |".format(
                city=city,
                side=row.get("side") or "?",
                contract=row.get("contract_label") or "?",
                attr=row.get("attribution") or "unknown",
                match=row.get("match_type") or "none",
                pnl=safe_float(row.get("unrealized_pnl_usd"), 0.0) or 0.0,
                lesson=row.get("lesson_type") or "unknown",
                action=row.get("next_action") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def run_position_signal_join(
    *,
    account_import_json: Path = ACCOUNT_IMPORT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    unknown_audit_json: Path = UNKNOWN_ATTRIBUTION_AUDIT_JSON,
    unknown_audit_md: Path = ANALYSIS_DIR / "polymarket_unknown_position_attribution_audit.md",
    lesson_ledger_jsonl: Path = LESSON_LEDGER_JSONL,
    lesson_state_json: Path = LESSON_STATE_JSON,
) -> Dict[str, Any]:
    from scripts.polymarket_unknown_position_attribution_audit import run_unknown_position_attribution_audit

    account_payload = read_json(account_import_json, {})
    unknown_audit_payload = run_unknown_position_attribution_audit(
        account_import_json=account_import_json,
        output_json=unknown_audit_json,
        output_md=unknown_audit_md,
    )
    bot_rows = read_jsonl(AUTO_BOT_ORDERS_JSONL) + read_jsonl(MICRO_LIVE_ENTRIES_JSONL)
    replay_payload = read_json(MICRO_LIVE_REPLAY_JSON, {})
    autopsy_payload = read_json(LIVE_AUTOPSY_JSON, {})
    payload = build_payload(
        account_payload=account_payload if isinstance(account_payload, Mapping) else {},
        bot_rows=bot_rows,
        replay_payload=replay_payload if isinstance(replay_payload, Mapping) else {},
        autopsy_payload=autopsy_payload if isinstance(autopsy_payload, Mapping) else {},
        unknown_audit_payload=unknown_audit_payload,
    )
    appended = write_new_lessons(payload["lessons"], ledger_jsonl=lesson_ledger_jsonl, state_json=lesson_state_json)
    payload["summary"]["new_lessons_appended"] = appended
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_position_signal_join()
    summary = payload.get("summary", {})
    print(
        "position_signal_join "
        f"positions={summary.get('positions', 0)} "
        f"matched={summary.get('matched_to_signal', 0)} "
        f"new_lessons={summary.get('new_lessons_appended', 0)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
