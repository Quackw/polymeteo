from __future__ import annotations

"""
ARCH_TAG: trading-future
ARCH_ROLE: shadow-only manual operator console; explains what the system would
watch and why, but never enables order entry or live execution.
"""

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence


PREVIEW_BLOCKERS_PATH = Path("reports/trading_readiness/01_preview_gate_blockers.csv")
TRADING_CONSOLE_MATRIX_PATH = Path("reports/analysis/trading_console_city_matrix.csv")
ACTIVE_TRADING_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
DATA_CONTINUITY_STATUS_PATH = Path("runtime/data_continuity_guard.json")
ALIGNMENT_METRICS_PATH = Path("data/alignment_metrics_hourly.jsonl")
TRADING_DECISIONS_PATH = Path("data/trading_decisions_log.jsonl")

MANUAL_CONSOLE_MD_PATH = Path("reports/trading_readiness/manual_operator_console.md")
MANUAL_CONSOLE_CSV_PATH = Path("reports/trading_readiness/manual_operator_console.csv")
MANUAL_CONSOLE_STATE_PATH = Path("runtime/manual_operator_console_state.json")
MANUAL_OPERATOR_LOG_PATH = Path("data/manual_trading_operator_log.jsonl")
OPERATOR_SHADOW_TRADES_PATH = Path("data/operator_shadow_trades.jsonl")

NO_EXECUTION_MODE = "NO_EXECUTION_SHADOW_MODE"
NO_EXECUTION_REASON = "manual_operator_console_shadow_only"

BUCKET_RANK = {
    "MANUAL_WATCH_OBSERVE_ONLY": 0,
    "DIAGNOSTIC_WATCH_ONLY": 1,
    "KEEP_BLOCKED": 2,
    "": 3,
}


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _utc_iso_seconds(value: Any = None) -> str:
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    text = _clean(value)
    if text:
        return text
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(str(key))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return rows


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")


def log_operator_shadow_trade(
    *,
    icao: str,
    bias: Optional[str] = None,
    action: str = "BUY",
    market_side: Optional[str] = "YES",
    market_kind: str = "tmax",
    entry_temp: Optional[float] = None,
    day_max_at_entry: Optional[float] = None,
    bot_target: Optional[float] = None,
    market_strike: Optional[float] = None,
    target_local_date: Optional[str] = None,
    source_quality_grade: Optional[str] = None,
    button_pressed_at_utc: Optional[Any] = None,
    button_pressed_at_local: Optional[str] = None,
    station_timezone: Optional[str] = None,
    station_utc_offset_hours: Optional[float] = None,
    market_price_at_press: Optional[float] = None,
    market_yes_price_at_press: Optional[float] = None,
    market_no_price_at_press: Optional[float] = None,
    market_contract_label_at_press: Optional[str] = None,
    odds_updated_at_utc: Optional[str] = None,
    operator_id: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Append one operator dry-run/shadow click to the audit ledger.

    This ledger is intentionally shadow-only: it records operator intent and
    context, but never authorizes or triggers live order execution.
    """
    root = Path(repo_root or Path.cwd())
    action_text = _clean(action).upper() or "BUY"
    side_text = _clean(market_side).upper() or None
    bias_text = _clean(bias)
    grade = _clean(source_quality_grade).upper() or None
    pressed_utc = _utc_iso_seconds(button_pressed_at_utc)
    payload: Dict[str, Any] = {
        "timestamp_utc": pressed_utc,
        "button_pressed_at_utc": pressed_utc,
        "button_pressed_at_local": _clean(button_pressed_at_local) or None,
        "station_timezone": _clean(station_timezone) or None,
        "station_utc_offset_hours": _safe_float(station_utc_offset_hours),
        "execution_mode": NO_EXECUTION_MODE,
        "execution_enabled": False,
        "hard_no_execution_reason": NO_EXECUTION_REASON,
        "operator_id": operator_id or "telegram_operator",
        "icao": _clean(icao).upper(),
        "action": action_text,
        "market_side": side_text,
        "market_kind": _clean(market_kind).lower() or "tmax",
        "bias": bias_text,
        "bot_bias": bias_text,
        "entry_temp": _safe_float(entry_temp),
        "day_max_at_entry": _safe_float(day_max_at_entry),
        "bot_target": _safe_float(bot_target),
        "market_strike": _safe_float(market_strike),
        "target_local_date": _clean(target_local_date) or None,
        "source_quality_grade": grade,
        "market_price_at_press": _safe_float(market_price_at_press),
        "market_yes_price_at_press": _safe_float(market_yes_price_at_press),
        "market_no_price_at_press": _safe_float(market_no_price_at_press),
        "market_contract_label_at_press": _clean(market_contract_label_at_press) or None,
        "odds_updated_at_utc": _clean(odds_updated_at_utc) or None,
    }
    if extra:
        payload["extra"] = dict(extra)
    _append_jsonl(root / OPERATOR_SHADOW_TRADES_PATH, payload)
    return payload


def _index_by_icao(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    indexed: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = _clean(row.get("icao")).upper()
        if icao:
            indexed[icao] = dict(row)
    return indexed


def _latest_by_station(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        station = _clean(row.get("station") or row.get("icao")).upper()
        if not station:
            continue
        latest[station] = dict(row)
    return latest


def _first_non_empty(*values: Any) -> str:
    for value in values:
        text = _clean(value)
        if text:
            return text
    return ""


def load_manual_console_evidence(repo_root: Path) -> Dict[str, Any]:
    return {
        "blockers": _index_by_icao(_read_csv_rows(repo_root / PREVIEW_BLOCKERS_PATH)),
        "console": _index_by_icao(_read_csv_rows(repo_root / TRADING_CONSOLE_MATRIX_PATH)),
        "active": _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_ALIGNMENT_PATH)),
        "continuity": _read_json(repo_root / DATA_CONTINUITY_STATUS_PATH),
        "alignment": _latest_by_station(_read_jsonl(repo_root / ALIGNMENT_METRICS_PATH)),
        "decisions": _latest_by_station(_read_jsonl(repo_root / TRADING_DECISIONS_PATH)),
    }


def _manual_bucket(blocker: Mapping[str, Any], console: Mapping[str, Any], active: Mapping[str, Any]) -> str:
    explicit = _clean(blocker.get("manual_watch_bucket")).upper()
    if explicit:
        return explicit
    if _lower(active.get("unblock_candidate")) == "true":
        return "MANUAL_WATCH_OBSERVE_ONLY"
    if _lower(console.get("trading_actionability")) == "watch_only":
        return "DIAGNOSTIC_WATCH_ONLY"
    return "KEEP_BLOCKED"


def _risk_level(
    bucket: str,
    active: Mapping[str, Any],
    console: Mapping[str, Any],
    alignment: Mapping[str, Any],
    continuity: Mapping[str, Any],
) -> str:
    if not continuity.get("manual_trading_data_ready", False):
        return "data_blocked"
    if bucket == "KEEP_BLOCKED":
        return "blocked"
    truth = _lower(_first_non_empty(active.get("current_truth_status"), console.get("truth_state")))
    settlement = _lower(_first_non_empty(active.get("settlement_verification_state"), console.get("settlement_risk")))
    timing = _lower(active.get("alert_timing_severity"))
    alignment_bucket = _lower(alignment.get("agreement_bucket"))
    if truth == "display_only" or settlement == "needs_verification" or "open-day" in settlement:
        return "high"
    if alignment_bucket == "high_divergence":
        return "high"
    if timing == "high":
        return "high"
    if bucket == "MANUAL_WATCH_OBSERVE_ONLY":
        return "medium"
    if bucket == "DIAGNOSTIC_WATCH_ONLY":
        return "high"
    return "blocked"


def _operator_action(bucket: str, blocker: Mapping[str, Any], active: Mapping[str, Any]) -> str:
    if bucket == "MANUAL_WATCH_OBSERVE_ONLY":
        return "observe_and_record_no_order_entry"
    if bucket == "DIAGNOSTIC_WATCH_ONLY":
        return _first_non_empty(active.get("operator_next_action"), blocker.get("recommended_action"), "diagnose_only")
    return _first_non_empty(blocker.get("recommended_action"), "keep_blocked")


def _reason_codes(
    bucket: str,
    blocker: Mapping[str, Any],
    console: Mapping[str, Any],
    active: Mapping[str, Any],
    decision: Mapping[str, Any],
    continuity: Mapping[str, Any],
) -> List[str]:
    reasons: List[str] = [NO_EXECUTION_REASON]
    if bucket:
        reasons.append(bucket.lower())
    for gate in _clean(blocker.get("blocking_gates")).replace(",", ";").split(";"):
        gate = gate.strip()
        if gate:
            reasons.append(gate)
    for field in ("classification", "pressure_class"):
        value = _clean(blocker.get(field))
        if value:
            reasons.append(value.lower())
    if not continuity.get("manual_trading_data_ready", False):
        reasons.append("data_continuity_not_ready")
    if _lower(active.get("alert_timing_severity")) == "high":
        reasons.append("alert_timing_high")
    if _lower(active.get("settlement_verification_state")) == "needs_verification":
        reasons.append("settlement_needs_verification")
    if _lower(active.get("current_truth_status")) == "display_only":
        reasons.append("truth_display_only")
    if _lower(console.get("support_noise")) in {"watch", "block"}:
        reasons.append(f"support_noise_{_lower(console.get('support_noise'))}")
    for code in decision.get("reason_codes", []) if isinstance(decision.get("reason_codes"), list) else []:
        text = _clean(code)
        if text:
            reasons.append(text)
    return sorted(dict.fromkeys(reasons))


def _what_system_would_do(bucket: str, decision: Mapping[str, Any], active: Mapping[str, Any]) -> str:
    state = _clean(decision.get("state"))
    if state:
        return f"shadow_decision_state:{state}"
    if bucket == "MANUAL_WATCH_OBSERVE_ONLY":
        return "manual_watch_observe_only"
    if bucket == "DIAGNOSTIC_WATCH_ONLY":
        return _first_non_empty(active.get("operator_next_action"), "diagnostic_watch_only")
    return "no_trade_keep_blocked"


def build_manual_operator_console_rows(repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = Path(repo_root or Path.cwd())
    evidence = load_manual_console_evidence(root)
    continuity = evidence["continuity"]
    rows: List[Dict[str, Any]] = []

    for icao in sorted(evidence["blockers"].keys()):
        blocker = evidence["blockers"].get(icao, {})
        console = evidence["console"].get(icao, {})
        active = evidence["active"].get(icao, {})
        alignment = evidence["alignment"].get(icao, {})
        decision = evidence["decisions"].get(icao, {})
        bucket = _manual_bucket(blocker, console, active)
        risk = _risk_level(bucket, active, console, alignment, continuity)
        reasons = _reason_codes(bucket, blocker, console, active, decision, continuity)

        metrics = decision.get("metrics") if isinstance(decision.get("metrics"), dict) else {}
        row = {
            "rank": 0,
            "icao": icao,
            "city": _first_non_empty(blocker.get("city"), console.get("city"), active.get("city"), icao),
            "manual_watch_bucket": bucket,
            "operator_action": _operator_action(bucket, blocker, active),
            "execution_mode": NO_EXECUTION_MODE,
            "execution_enabled": False,
            "manual_trade_review_eligible": False,
            "hard_no_execution_reason": NO_EXECUTION_REASON,
            "data_continuity_status": _first_non_empty(continuity.get("overall_status"), "UNKNOWN"),
            "live_data_safe": bool(continuity.get("live_data_safe", False)),
            "manual_trading_data_ready": bool(continuity.get("manual_trading_data_ready", False)),
            "consumer_migration_ready": bool(continuity.get("consumer_migration_ready", False)),
            "preview_status": _first_non_empty(blocker.get("preview_status"), active.get("preview_status"), console.get("preview_status")),
            "preview_requested_mode": _first_non_empty(blocker.get("requested_mode"), ""),
            "preview_allowed_mode": _first_non_empty(blocker.get("allowed_mode"), active.get("preview_allowed_mode")),
            "blocking_gates": _first_non_empty(blocker.get("blocking_gates"), active.get("preview_blocking_gates")),
            "blocker_classification": _first_non_empty(blocker.get("classification"), "unknown"),
            "pressure_class": _first_non_empty(blocker.get("pressure_class"), "unknown"),
            "trading_actionability": _first_non_empty(console.get("trading_actionability"), "unknown"),
            "console_bucket": _first_non_empty(console.get("console_bucket"), "unknown"),
            "truth_state": _first_non_empty(active.get("current_truth_status"), console.get("truth_state"), "unknown"),
            "settlement_state": _first_non_empty(active.get("settlement_verification_state"), "unknown"),
            "alert_timing": _first_non_empty(active.get("alert_timing_verdict"), console.get("last_alert_timing_quality"), "unknown"),
            "alert_timing_severity": _first_non_empty(active.get("alert_timing_severity"), "unknown"),
            "support_noise": _first_non_empty(active.get("support_noise_verdict"), console.get("support_noise"), "unknown"),
            "primary_forecast": _first_non_empty(alignment.get("primary_forecast"), metrics.get("primary_forecast")),
            "consensus_forecast": _first_non_empty(alignment.get("consensus_forecast"), metrics.get("consensus_forecast")),
            "forecast_delta_abs": _first_non_empty(alignment.get("forecast_delta_abs"), decision.get("forecast_delta_abs")),
            "primary_confidence": _first_non_empty(alignment.get("primary_confidence"), metrics.get("primary_confidence")),
            "consensus_confidence": _first_non_empty(alignment.get("consensus_confidence"), metrics.get("consensus_confidence")),
            "alignment_bucket": _first_non_empty(alignment.get("agreement_bucket"), metrics.get("agreement_bucket")),
            "alignment_rate_24h": _first_non_empty(alignment.get("alignment_rate_24h"), decision.get("alignment_rate_24h")),
            "decision_state": _first_non_empty(decision.get("state"), "NO_DECISION_ROW"),
            "forecast_source_candidate": _first_non_empty(decision.get("forecast_source_candidate"), "primary"),
            "rollout_gate_passed": bool(decision.get("rollout_gate_passed", False)),
            "risk_level": risk,
            "what_system_would_do": _what_system_would_do(bucket, decision, active),
            "operator_note": _first_non_empty(blocker.get("rationale"), active.get("operator_next_action_reason"), console.get("operator_recommendation")),
            "reason_codes": ",".join(reasons),
        }
        rows.append(row)

    rows.sort(
        key=lambda row: (
            BUCKET_RANK.get(str(row.get("manual_watch_bucket")), 9),
            str(row.get("risk_level")) == "blocked",
            -(_safe_float(row.get("alignment_rate_24h")) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    return rows


def render_manual_operator_console(rows: Sequence[Mapping[str, Any]], generated_at: Optional[datetime] = None) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    counts = Counter(str(row.get("manual_watch_bucket") or "unknown") for row in rows)
    watch_rows = [row for row in rows if row.get("manual_watch_bucket") == "MANUAL_WATCH_OBSERVE_ONLY"]
    diagnostic_rows = [row for row in rows if row.get("manual_watch_bucket") == "DIAGNOSTIC_WATCH_ONLY"]
    blocked_rows = [row for row in rows if row.get("manual_watch_bucket") == "KEEP_BLOCKED"]

    lines = [
        "# Manual Trading Operator Console",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        f"- Execution mode: **{NO_EXECUTION_MODE}**.",
        "- Execution enabled: **False** for every row.",
        "- Purpose: show what the system would watch and why; not order entry.",
        "",
        "## Counts",
        "",
        f"- Manual watch observe-only: `{counts.get('MANUAL_WATCH_OBSERVE_ONLY', 0)}`",
        f"- Diagnostic watch-only: `{counts.get('DIAGNOSTIC_WATCH_ONLY', 0)}`",
        f"- Keep blocked: `{counts.get('KEEP_BLOCKED', 0)}`",
        "",
        "## Observe Only",
        "",
    ]
    if watch_rows:
        for row in watch_rows:
            lines.append(
                "- `{icao}` {city}: {action}; risk `{risk}`; gate `{gates}`; note: {note}".format(
                    icao=row.get("icao"),
                    city=row.get("city"),
                    action=row.get("operator_action"),
                    risk=row.get("risk_level"),
                    gates=row.get("blocking_gates"),
                    note=row.get("operator_note"),
                )
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Diagnostic Watch", ""])
    if diagnostic_rows:
        for row in diagnostic_rows:
            lines.append(
                "- `{icao}` {city}: {action}; risk `{risk}`; timing `{timing}`; settlement `{settlement}`.".format(
                    icao=row.get("icao"),
                    city=row.get("city"),
                    action=row.get("operator_action"),
                    risk=row.get("risk_level"),
                    timing=row.get("alert_timing"),
                    settlement=row.get("settlement_state"),
                )
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Keep Blocked", ""])
    if blocked_rows:
        for row in blocked_rows[:12]:
            lines.append(
                "- `{icao}` {city}: {classification}; {gates}.".format(
                    icao=row.get("icao"),
                    city=row.get("city"),
                    classification=row.get("blocker_classification"),
                    gates=row.get("blocking_gates"),
                )
            )
    else:
        lines.append("- none")

    lines.extend(
        [
            "",
            "## Hard Rule",
            "",
            f"`{NO_EXECUTION_MODE}` means this surface must not place orders, modify live routing, change alerts, or override primary forecast decisions.",
            "",
        ]
    )
    return "\n".join(lines)


def _state_from_rows(rows: Sequence[Mapping[str, Any]], generated_at: datetime) -> Dict[str, Any]:
    return {
        "generated_at_utc": generated_at.isoformat(timespec="seconds"),
        "execution_mode": NO_EXECUTION_MODE,
        "execution_enabled": False,
        "row_count": len(rows),
        "bucket_counts": dict(Counter(str(row.get("manual_watch_bucket") or "unknown") for row in rows)),
        "manual_watch_icaos": [row.get("icao") for row in rows if row.get("manual_watch_bucket") == "MANUAL_WATCH_OBSERVE_ONLY"],
        "diagnostic_watch_icaos": [row.get("icao") for row in rows if row.get("manual_watch_bucket") == "DIAGNOSTIC_WATCH_ONLY"],
        "manual_trade_review_eligible": False,
        "shadow_mode": True,
    }


def build_manual_operator_console_outputs(repo_root: Optional[Path] = None, *, append_log: bool = True) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    rows = build_manual_operator_console_rows(root)
    state = _state_from_rows(rows, generated_at)

    md_path = root / MANUAL_CONSOLE_MD_PATH
    csv_path = root / MANUAL_CONSOLE_CSV_PATH
    state_path = root / MANUAL_CONSOLE_STATE_PATH
    log_path = root / MANUAL_OPERATOR_LOG_PATH

    _write_csv(csv_path, rows)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_manual_operator_console(rows, generated_at), encoding="utf-8")
    _write_json(state_path, state)
    if append_log:
        _append_jsonl(log_path, {"state": state, "rows": list(rows)})

    return {
        "markdown_path": str(md_path),
        "csv_path": str(csv_path),
        "state_path": str(state_path),
        "log_path": str(log_path),
        "rows": rows,
        "state": state,
    }


def main() -> int:
    outputs = build_manual_operator_console_outputs(Path.cwd())
    print(json.dumps({key: value for key, value in outputs.items() if key != "rows"}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


__all__ = [
    "NO_EXECUTION_MODE",
    "OPERATOR_SHADOW_TRADES_PATH",
    "build_manual_operator_console_outputs",
    "build_manual_operator_console_rows",
    "log_operator_shadow_trade",
    "render_manual_operator_console",
]


if __name__ == "__main__":
    raise SystemExit(main())
