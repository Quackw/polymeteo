"""Shadow verification scoreboard and manual watch journal.

ARCH_TAG: shadow-trading
ARCH_ROLE: operator evidence layer for manual watch preparation; never places
orders, changes live routing, retunes forecast logic, or overrides primary.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from monitoring.project_manual_trading_operator_console import (
    NO_EXECUTION_MODE,
    OPERATOR_SHADOW_TRADES_PATH,
    build_manual_operator_console_rows,
)


SHADOW_VERIFICATION_PATH = Path("data/consensus_shadow_verification.jsonl")
SOURCE_VERIFICATION_PATH = Path("data/source_verification.jsonl")
MANUAL_WATCH_JOURNAL_LOG_PATH = Path("data/manual_watch_journal.jsonl")
OPERATOR_SHADOW_TRADE_LOG_PATH = OPERATOR_SHADOW_TRADES_PATH
DRY_RUN_LEDGER_PATH = Path("data/dry_run_ledger.jsonl")

SCOREBOARD_ROWS_CSV_PATH = Path("reports/trading_readiness/shadow_verification_scoreboard.csv")
SCOREBOARD_SUMMARY_CSV_PATH = Path("reports/trading_readiness/shadow_verification_summary.csv")
SCOREBOARD_MD_PATH = Path("reports/trading_readiness/shadow_verification_scoreboard.md")
SCOREBOARD_STATE_PATH = Path("runtime/shadow_verification_scoreboard_state.json")
LEARNING_JOURNAL_CSV_PATH = Path("reports/trading_readiness/shadow_learning_journal.csv")
LEARNING_JOURNAL_MD_PATH = Path("reports/trading_readiness/shadow_learning_journal.md")
LEARNING_JOURNAL_STATE_PATH = Path("runtime/shadow_learning_journal_state.json")

MANUAL_WATCH_JOURNAL_CSV_PATH = Path("reports/trading_readiness/manual_watch_journal.csv")
MANUAL_WATCH_JOURNAL_MD_PATH = Path("reports/trading_readiness/manual_watch_journal.md")
MANUAL_WATCH_JOURNAL_STATE_PATH = Path("runtime/manual_watch_journal_state.json")

MANUAL_WATCH_BUCKET = "MANUAL_WATCH_OBSERVE_ONLY"
SHADOW_ONLY_REASON = "manual_watch_journal_shadow_only_no_execution"


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Any, digits: int = 3) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    return round(number, digits)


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


def load_operator_shadow_trades(repo_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = Path(repo_root or Path.cwd())
    return _read_jsonl(root / OPERATOR_SHADOW_TRADE_LOG_PATH)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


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


def _append_jsonl_dedup(path: Path, rows: Sequence[Mapping[str, Any]], *, keep_tail: int = 4000) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_ids = {
        _clean(row.get("row_id"))
        for row in _read_jsonl(path)[-keep_tail:]
        if _clean(row.get("row_id"))
    }
    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            row_id = _clean(row.get("row_id"))
            if row_id and row_id in existing_ids:
                continue
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
            if row_id:
                existing_ids.add(row_id)
            written += 1
    return written


def _parse_time(value: Any) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _local_date_from_timestamp(value: Any) -> str:
    parsed = _parse_time(value)
    if parsed is None:
        return _clean(value)[:10]
    return parsed.date().isoformat()


def _latest_key(row: Mapping[str, Any]) -> Tuple[int, str]:
    row_id = _clean(row.get("row_id"))
    priority = 1 if row_id.startswith("live:") else 0
    timestamp = _clean(row.get("issued_at_utc") or row.get("timestamp_utc"))
    return priority, timestamp


def _index_latest_truth(rows: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in rows:
        icao = _clean(row.get("icao") or row.get("station")).upper()
        date_local = _clean(row.get("date_local") or row.get("local_date"))
        if not icao or not date_local:
            continue
        key = (icao, date_local)
        current = latest.get(key)
        if current is None or _latest_key(row) >= _latest_key(current):
            latest[key] = dict(row)
    return latest


def _index_latest_station(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        station = _clean(row.get("station") or row.get("icao")).upper()
        if not station:
            continue
        current = latest.get(station)
        if current is None or _latest_key(row) >= _latest_key(current):
            latest[station] = dict(row)
    return latest


def _metric_value(row: Mapping[str, Any], key: str) -> Any:
    metrics = row.get("metrics")
    if isinstance(metrics, Mapping) and key in metrics:
        return metrics.get(key)
    return row.get(key)


def _winner(primary_error: Optional[float], consensus_error: Optional[float]) -> str:
    if primary_error is None or consensus_error is None:
        return "pending_truth"
    if abs(primary_error - consensus_error) <= 0.05:
        return "tie"
    return "consensus" if consensus_error < primary_error else "primary"


def _dry_run_learning_rows(
    dry_run_rows: Sequence[Mapping[str, Any]],
    truth_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    learning_rows: List[Dict[str, Any]] = []
    for trade in dry_run_rows:
        station = _clean(trade.get("city") or trade.get("icao")).upper()
        local_date = _clean(trade.get("local_date")) or _local_date_from_timestamp(trade.get("timestamp"))
        truth = dict(truth_by_key.get((station, local_date), {}))
        actual = _safe_float(truth.get("actual_daymax"))
        strike = _safe_float(trade.get("strike"))
        position = _clean(trade.get("position")).upper()
        implied = _safe_float(trade.get("implied_prob"))
        bot_prob = _safe_float(trade.get("bot_prob"))
        if not station or not local_date:
            continue
        yes_resolved = actual is not None and strike is not None and actual >= strike
        if actual is None or strike is None or position not in {"YES", "NO"}:
            outcome = "pending_truth"
            bot_right = None
        else:
            bot_right = (position == "YES" and yes_resolved) or (position == "NO" and not yes_resolved)
            outcome = "bot_right" if bot_right else "bot_wrong"

        market_favored_position = implied is not None and implied >= 0.5
        market_right = None
        if bot_right is not None and implied is not None:
            market_right = bool(bot_right) if market_favored_position else not bool(bot_right)

        conflict_flags = list(truth.get("conflict_flags_at_issue") or truth.get("source_conflict_flags_at_issue") or [])
        source_qc = truth.get("source_qc_snapshot") if isinstance(truth.get("source_qc_snapshot"), Mapping) else {}
        physics_helped = bool(
            truth.get("nowcast_hit_flag")
            or truth.get("false_upside_after_closeout_flag")
            or "forecast_above_daymax_after_peak" in conflict_flags
            or "taf_conflict" in conflict_flags
            or "nowcast_conflict" in conflict_flags
        )
        anchor_error = _safe_float(truth.get("taf_tx_abs_error"))
        if anchor_error is None:
            issued_forecast = _safe_float(truth.get("issued_forecast_max") or truth.get("issued_display_tmax"))
            anchor_error = None if issued_forecast is None or actual is None else abs(issued_forecast - actual)
        lesson_candidate = bool(bot_right is False and (anchor_error or 0.0) >= 1.5)
        if bot_right is False and physics_helped:
            lesson_candidate = True

        learning_rows.append(
            {
                "station": station,
                "local_date": local_date,
                "strike": _round(strike),
                "position": position,
                "actual_daymax": _round(actual),
                "bot_prob": _round(bot_prob),
                "market_price": _round(implied),
                "outcome": outcome,
                "bot_true_prob_was_right": bot_right,
                "market_was_right": market_right,
                "gamma_anchor_abs_error_proxy_c": _round(anchor_error),
                "physics_filter_helped": physics_helped,
                "operator_lesson_candidate": lesson_candidate,
                "learning_note": _learning_note(
                    bot_right=bot_right,
                    market_right=market_right,
                    anchor_error=anchor_error,
                    physics_helped=physics_helped,
                    source_grade=truth.get("verification_quality_grade") or source_qc.get("source_quality_grade"),
                ),
                "truth_quality_grade": truth.get("verification_quality_grade") or source_qc.get("source_quality_grade"),
                "truth_row_id": truth.get("row_id"),
            }
        )
    learning_rows.sort(key=lambda row: (_clean(row.get("local_date")), _clean(row.get("station")), _clean(row.get("strike"))))
    return learning_rows


def _learning_note(
    *,
    bot_right: Optional[bool],
    market_right: Optional[bool],
    anchor_error: Optional[float],
    physics_helped: bool,
    source_grade: Any,
) -> str:
    if bot_right is None:
        return "ждём финального WU/истинного daymax"
    if bot_right and market_right is False:
        return "бот видел edge лучше рынка"
    if bot_right and market_right:
        return "бот и рынок были согласны"
    if not bot_right and market_right:
        return "рынок был прав, модель переоценила edge"
    if anchor_error is not None and anchor_error >= 1.5:
        return "ошибка якоря/прогноза требует разбора"
    if physics_helped:
        return "физический фильтр подсветил риск, но сигнал всё равно проиграл"
    if str(source_grade or "").upper() in {"C", "D"}:
        return "проверить качество источников"
    return "проигрыш без явного объяснения, нужен Operator Lesson"


def _learning_state_payload(rows: Sequence[Mapping[str, Any]], generated_at: datetime) -> Dict[str, Any]:
    settled = [row for row in rows if row.get("bot_true_prob_was_right") is not None]
    bot_right = [row for row in settled if row.get("bot_true_prob_was_right") is True]
    market_right = [row for row in settled if row.get("market_was_right") is True]
    anchor_failures = [
        row for row in rows if (_safe_float(row.get("gamma_anchor_abs_error_proxy_c")) or 0.0) >= 1.5
    ]
    physics_helped = [row for row in rows if row.get("physics_filter_helped") is True]
    lessons = [row for row in rows if row.get("operator_lesson_candidate") is True]
    return {
        "generated_at_utc": generated_at.isoformat(timespec="seconds"),
        "rows": len(rows),
        "settled_rows": len(settled),
        "bot_right": len(bot_right),
        "market_right": len(market_right),
        "anchor_failures": len(anchor_failures),
        "physics_filter_helped": len(physics_helped),
        "operator_lesson_candidates": len(lessons),
        "bot_match_rate": None if not settled else round(len(bot_right) / len(settled), 3),
        "shadow_mode": True,
        "execution_enabled": False,
    }


def render_learning_journal_markdown(
    rows: Sequence[Mapping[str, Any]],
    *,
    generated_at: Optional[datetime] = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    state = _learning_state_payload(rows, generated)
    lines = [
        "# Shadow Learning Journal",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "- Role: daily judge for learning, not a trading model.",
        "- Execution: **disabled**.",
        f"- Settled dry-run rows: `{state['settled_rows']}`; bot match rate: `{state['bot_match_rate']}`.",
        f"- Anchor failures: `{state['anchor_failures']}`; physics filter helped: `{state['physics_filter_helped']}`; Operator Lesson candidates: `{state['operator_lesson_candidates']}`.",
        "",
        "## Latest Learning Rows",
        "",
    ]
    for row in list(rows)[-12:]:
        lines.append(
            "- `{station}` {date} {pos} {strike}: actual `{actual}`, bot `{bot}`, market `{market}`, outcome `{outcome}` — {note}.".format(
                station=row.get("station"),
                date=row.get("local_date"),
                pos=row.get("position"),
                strike=row.get("strike"),
                actual=row.get("actual_daymax"),
                bot=row.get("bot_prob"),
                market=row.get("market_price"),
                outcome=row.get("outcome"),
                note=row.get("learning_note"),
            )
        )
    if not rows:
        lines.append("- no dry-run rows yet")
    lines.extend(["", "## Hard Rule", "", "This journal can propose lessons, but cannot approve live execution.", ""])
    return "\n".join(lines)


def _mean(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [value for value in values if value is not None]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 3)


def _latest_source_truth_for_station(
    station: str,
    truth_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> Dict[str, Any]:
    station_rows = [
        dict(row)
        for (icao, _date), row in truth_by_key.items()
        if icao == station
    ]
    if not station_rows:
        return {}
    return max(station_rows, key=_latest_key)


def _build_scoreboard_detail_rows(
    console_rows: Sequence[Mapping[str, Any]],
    shadow_rows: Sequence[Mapping[str, Any]],
    truth_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    console_by_icao = {_clean(row.get("icao")).upper(): dict(row) for row in console_rows}
    detail_rows: List[Dict[str, Any]] = []
    seen_shadow_rows = set()

    for row in shadow_rows:
        station = _clean(row.get("station") or row.get("icao")).upper()
        if station not in console_by_icao:
            continue
        local_date = _clean(row.get("local_date"))
        shadow_key = _clean(row.get("row_id")) or f"{station}:{local_date}:{_clean(row.get('timestamp_utc'))}"
        if shadow_key in seen_shadow_rows:
            continue
        seen_shadow_rows.add(shadow_key)
        truth = dict(truth_by_key.get((station, local_date), {}))
        actual = _safe_float(truth.get("actual_daymax"))
        primary = _safe_float(_metric_value(row, "primary_forecast"))
        consensus = _safe_float(_metric_value(row, "consensus_forecast"))
        primary_error = None if primary is None or actual is None else abs(primary - actual)
        consensus_error = None if consensus is None or actual is None else abs(consensus - actual)
        console = console_by_icao[station]

        detail_rows.append(
            {
                "station": station,
                "city": console.get("city") or station,
                "local_date": local_date,
                "timestamp_utc": row.get("timestamp_utc"),
                "manual_watch_bucket": console.get("manual_watch_bucket"),
                "blocker_classification": console.get("blocker_classification"),
                "risk_level": console.get("risk_level"),
                "decision_state": row.get("state"),
                "agreement_bucket": _metric_value(row, "agreement_bucket"),
                "forecast_delta_abs": _round(row.get("forecast_delta_abs")),
                "primary_forecast": _round(primary),
                "consensus_forecast": _round(consensus),
                "actual_daymax": _round(actual),
                "primary_abs_error": _round(primary_error),
                "consensus_abs_error": _round(consensus_error),
                "primary_bias": None if primary is None or actual is None else round(primary - actual, 3),
                "consensus_bias": None if consensus is None or actual is None else round(consensus - actual, 3),
                "winner": _winner(primary_error, consensus_error),
                "truth_row_id": truth.get("row_id"),
                "truth_quality_grade": truth.get("verification_quality_grade"),
                "false_upside_after_closeout": bool(truth.get("false_upside_after_closeout_flag", False)),
                "primary_regime": _metric_value(row, "primary_regime"),
                "consensus_regime": _metric_value(row, "consensus_regime"),
                "regime_mismatch": bool(row.get("regime_mismatch")),
                "shadow_mode": bool(row.get("shadow_mode", True)),
                "rollout_gate_passed": bool(row.get("rollout_gate_passed", False)),
            }
        )

    detail_rows.sort(key=lambda item: (_clean(item.get("station")), _clean(item.get("local_date")), _clean(item.get("timestamp_utc"))))
    return detail_rows


def _scoreboard_recommendation(summary: Mapping[str, Any]) -> str:
    bucket = _clean(summary.get("manual_watch_bucket"))
    risk = _clean(summary.get("risk_level"))
    verified_cases = int(summary.get("verified_cases") or 0)
    consensus_win_rate = _safe_float(summary.get("consensus_win_rate"))
    primary_mae = _safe_float(summary.get("primary_mae"))
    consensus_mae = _safe_float(summary.get("consensus_mae"))
    has_consensus_edge = (
        consensus_win_rate is not None
        and consensus_win_rate >= 0.6
        and primary_mae is not None
        and consensus_mae is not None
        and consensus_mae + 0.2 < primary_mae
    )
    if bucket == MANUAL_WATCH_BUCKET:
        if risk == "high":
            return "observe_only_high_risk"
        return "observe_only_record_evidence"
    if verified_cases == 0:
        return "collect_truth_first"
    if bucket == "DIAGNOSTIC_WATCH_ONLY":
        if has_consensus_edge:
            return "diagnostic_edge_watch_fix_blockers_first"
        return "diagnostic_only_fix_blockers_first"
    if has_consensus_edge:
        return "edge_signal_seen_but_keep_blocked"
    return "keep_shadow_monitoring"


def _build_scoreboard_summary_rows(
    console_rows: Sequence[Mapping[str, Any]],
    detail_rows: Sequence[Mapping[str, Any]],
    truth_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    details_by_station: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in detail_rows:
        details_by_station[_clean(row.get("station")).upper()].append(dict(row))

    latest_shadow_by_station = _index_latest_station(detail_rows)
    summary_rows: List[Dict[str, Any]] = []

    for console in console_rows:
        station = _clean(console.get("icao")).upper()
        rows = details_by_station.get(station, [])
        verified = [row for row in rows if row.get("winner") != "pending_truth"]
        latest_shadow = latest_shadow_by_station.get(station, {})
        latest_truth = _latest_source_truth_for_station(station, truth_by_key)
        winners = Counter(row.get("winner") for row in verified)
        verified_count = len(verified)
        consensus_win_rate = None if verified_count == 0 else round(winners.get("consensus", 0) / verified_count, 3)
        primary_win_rate = None if verified_count == 0 else round(winners.get("primary", 0) / verified_count, 3)
        tie_rate = None if verified_count == 0 else round(winners.get("tie", 0) / verified_count, 3)

        summary = {
            "station": station,
            "city": console.get("city") or station,
            "manual_watch_bucket": console.get("manual_watch_bucket"),
            "blocker_classification": console.get("blocker_classification"),
            "risk_level": console.get("risk_level"),
            "operator_action": console.get("operator_action"),
            "execution_mode": NO_EXECUTION_MODE,
            "execution_enabled": False,
            "manual_trade_review_eligible": False,
            "shadow_rows": len(rows),
            "verified_cases": verified_count,
            "primary_mae": _mean(_safe_float(row.get("primary_abs_error")) for row in verified),
            "consensus_mae": _mean(_safe_float(row.get("consensus_abs_error")) for row in verified),
            "primary_bias": _mean(_safe_float(row.get("primary_bias")) for row in verified),
            "consensus_bias": _mean(_safe_float(row.get("consensus_bias")) for row in verified),
            "primary_win_rate": primary_win_rate,
            "consensus_win_rate": consensus_win_rate,
            "tie_rate": tie_rate,
            "latest_shadow_date": latest_shadow.get("local_date"),
            "latest_decision_state": latest_shadow.get("decision_state"),
            "latest_agreement_bucket": latest_shadow.get("agreement_bucket"),
            "latest_forecast_delta_abs": latest_shadow.get("forecast_delta_abs"),
            "latest_truth_date": latest_truth.get("date_local"),
            "latest_actual_daymax": _round(latest_truth.get("actual_daymax")),
            "latest_truth_quality_grade": latest_truth.get("verification_quality_grade"),
            "latest_false_upside_after_closeout": bool(latest_truth.get("false_upside_after_closeout_flag", False)),
        }
        summary["recommendation"] = _scoreboard_recommendation(summary)
        summary_rows.append(summary)

    summary_rows.sort(
        key=lambda row: (
            0 if row.get("manual_watch_bucket") == MANUAL_WATCH_BUCKET else 1,
            str(row.get("manual_watch_bucket") or ""),
            str(row.get("station") or ""),
        )
    )
    return summary_rows


def build_shadow_verification_scoreboard(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    console_rows = build_manual_operator_console_rows(root)
    shadow_rows = _read_jsonl(root / SHADOW_VERIFICATION_PATH)
    truth_by_key = _index_latest_truth(_read_jsonl(root / SOURCE_VERIFICATION_PATH))
    detail_rows = _build_scoreboard_detail_rows(console_rows, shadow_rows, truth_by_key)
    summary_rows = _build_scoreboard_summary_rows(console_rows, detail_rows, truth_by_key)
    return {
        "console_rows": console_rows,
        "detail_rows": detail_rows,
        "summary_rows": summary_rows,
        "truth_by_key": truth_by_key,
    }


def _manual_watch_verdict(row: Mapping[str, Any]) -> str:
    if row.get("manual_watch_bucket") != MANUAL_WATCH_BUCKET:
        return "not_in_manual_watch"
    if row.get("risk_level") == "data_blocked":
        return "data_not_ready"
    if row.get("risk_level") == "high":
        return "observe_only_high_risk_no_trade"
    return "observe_only_record_evidence_no_trade"


def build_manual_watch_journal_rows(
    summary_rows: Sequence[Mapping[str, Any]],
    *,
    generated_at: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    generated = generated_at or datetime.now(timezone.utc)
    hour_key = generated.strftime("%Y-%m-%dT%H")
    journal_rows: List[Dict[str, Any]] = []
    for row in summary_rows:
        if row.get("manual_watch_bucket") != MANUAL_WATCH_BUCKET:
            continue
        station = _clean(row.get("station")).upper()
        journal_rows.append(
            {
                "row_id": f"{station}:{hour_key}",
                "journal_timestamp_utc": generated.isoformat(timespec="seconds"),
                "station": station,
                "city": row.get("city"),
                "manual_watch_bucket": row.get("manual_watch_bucket"),
                "blocker_classification": row.get("blocker_classification"),
                "risk_level": row.get("risk_level"),
                "operator_action": row.get("operator_action"),
                "watch_verdict": _manual_watch_verdict(row),
                "execution_mode": NO_EXECUTION_MODE,
                "execution_enabled": False,
                "manual_trade_review_eligible": False,
                "shadow_only_reason": SHADOW_ONLY_REASON,
                "latest_shadow_date": row.get("latest_shadow_date"),
                "latest_decision_state": row.get("latest_decision_state"),
                "latest_agreement_bucket": row.get("latest_agreement_bucket"),
                "latest_forecast_delta_abs": row.get("latest_forecast_delta_abs"),
                "latest_truth_date": row.get("latest_truth_date"),
                "latest_actual_daymax": row.get("latest_actual_daymax"),
                "primary_mae": row.get("primary_mae"),
                "consensus_mae": row.get("consensus_mae"),
                "primary_bias": row.get("primary_bias"),
                "consensus_bias": row.get("consensus_bias"),
                "consensus_win_rate": row.get("consensus_win_rate"),
                "verified_cases": row.get("verified_cases"),
                "recommendation": row.get("recommendation"),
            }
        )
    journal_rows.sort(key=lambda item: _clean(item.get("station")))
    return journal_rows


def render_scoreboard_markdown(
    summary_rows: Sequence[Mapping[str, Any]],
    detail_rows: Sequence[Mapping[str, Any]],
    generated_at: Optional[datetime] = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    counts = Counter(row.get("manual_watch_bucket") for row in summary_rows)
    watch_rows = [row for row in summary_rows if row.get("manual_watch_bucket") == MANUAL_WATCH_BUCKET]
    verified_total = sum(int(row.get("verified_cases") or 0) for row in summary_rows)
    lines = [
        "# Shadow Verification Scoreboard",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "- Scope: all preview-gate stations from the operator console.",
        "- Execution: **disabled**; this is evidence collection only.",
        f"- Detail rows: `{len(detail_rows)}`; verified cases linked to truth: `{verified_total}`.",
        "",
        "## Bucket Counts",
        "",
    ]
    for bucket in sorted(counts):
        lines.append(f"- `{bucket}`: `{counts[bucket]}`")

    lines.extend(["", "## Manual Watch Observe-Only", ""])
    if watch_rows:
        for row in watch_rows:
            lines.append(
                "- `{station}` {city}: risk `{risk}`, verified `{verified}`, primary MAE `{pmae}`, consensus MAE `{cmae}`, recommendation `{rec}`.".format(
                    station=row.get("station"),
                    city=row.get("city"),
                    risk=row.get("risk_level"),
                    verified=row.get("verified_cases"),
                    pmae=row.get("primary_mae"),
                    cmae=row.get("consensus_mae"),
                    rec=row.get("recommendation"),
                )
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Top Shadow Rows With Truth", ""])
    truth_rows = [row for row in detail_rows if row.get("winner") != "pending_truth"]
    for row in truth_rows[-12:]:
        lines.append(
            "- `{station}` {date}: actual `{actual}`, primary err `{perr}`, consensus err `{cerr}`, winner `{winner}`.".format(
                station=row.get("station"),
                date=row.get("local_date"),
                actual=row.get("actual_daymax"),
                perr=row.get("primary_abs_error"),
                cerr=row.get("consensus_abs_error"),
                winner=row.get("winner"),
            )
        )
    if not truth_rows:
        lines.append("- pending first truth-linked shadow rows")

    lines.extend(
        [
            "",
            "## Hard Rule",
            "",
            f"`{NO_EXECUTION_MODE}` remains enforced. This scoreboard cannot approve order entry or switch forecast source.",
            "",
        ]
    )
    return "\n".join(lines)


def render_manual_watch_journal(
    journal_rows: Sequence[Mapping[str, Any]],
    generated_at: Optional[datetime] = None,
) -> str:
    generated = generated_at or datetime.now(timezone.utc)
    lines = [
        "# Manual Watch Journal",
        "",
        f"_Generated at {generated.isoformat(timespec='seconds')} UTC_",
        "",
        "- Scope: `MANUAL_WATCH_OBSERVE_ONLY` stations only.",
        "- Execution enabled: **False**.",
        "",
    ]
    if journal_rows:
        for row in journal_rows:
            lines.append(
                "- `{station}` {city}: `{verdict}`, risk `{risk}`, latest decision `{decision}`, verified cases `{verified}`.".format(
                    station=row.get("station"),
                    city=row.get("city"),
                    verdict=row.get("watch_verdict"),
                    risk=row.get("risk_level"),
                    decision=row.get("latest_decision_state"),
                    verified=row.get("verified_cases"),
                )
            )
    else:
        lines.append("- no manual watch rows")
    lines.extend(["", f"Reason: `{SHADOW_ONLY_REASON}`.", ""])
    return "\n".join(lines)


def _state_payload(
    summary_rows: Sequence[Mapping[str, Any]],
    journal_rows: Sequence[Mapping[str, Any]],
    generated_at: datetime,
) -> Dict[str, Any]:
    return {
        "generated_at_utc": generated_at.isoformat(timespec="seconds"),
        "execution_mode": NO_EXECUTION_MODE,
        "execution_enabled": False,
        "manual_trade_review_eligible": False,
        "station_count": len(summary_rows),
        "manual_watch_count": len(journal_rows),
        "manual_watch_stations": [row.get("station") for row in journal_rows],
        "bucket_counts": dict(Counter(row.get("manual_watch_bucket") for row in summary_rows)),
        "verified_cases_total": sum(int(row.get("verified_cases") or 0) for row in summary_rows),
        "shadow_mode": True,
    }


def build_shadow_watch_outputs(repo_root: Optional[Path] = None, *, append_journal: bool = True) -> Dict[str, Any]:
    root = Path(repo_root or Path.cwd())
    generated_at = datetime.now(timezone.utc)
    scoreboard = build_shadow_verification_scoreboard(root)
    detail_rows = scoreboard["detail_rows"]
    summary_rows = scoreboard["summary_rows"]
    journal_rows = build_manual_watch_journal_rows(summary_rows, generated_at=generated_at)
    dry_run_rows = _read_jsonl(root / DRY_RUN_LEDGER_PATH)
    learning_rows = _dry_run_learning_rows(dry_run_rows, scoreboard["truth_by_key"])
    state = _state_payload(summary_rows, journal_rows, generated_at)
    learning_state = _learning_state_payload(learning_rows, generated_at)

    _write_csv(root / SCOREBOARD_ROWS_CSV_PATH, detail_rows)
    _write_csv(root / SCOREBOARD_SUMMARY_CSV_PATH, summary_rows)
    _write_csv(root / MANUAL_WATCH_JOURNAL_CSV_PATH, journal_rows)
    _write_csv(root / LEARNING_JOURNAL_CSV_PATH, learning_rows)
    (root / SCOREBOARD_MD_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / SCOREBOARD_MD_PATH).write_text(render_scoreboard_markdown(summary_rows, detail_rows, generated_at), encoding="utf-8")
    (root / MANUAL_WATCH_JOURNAL_MD_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / MANUAL_WATCH_JOURNAL_MD_PATH).write_text(render_manual_watch_journal(journal_rows, generated_at), encoding="utf-8")
    (root / LEARNING_JOURNAL_MD_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / LEARNING_JOURNAL_MD_PATH).write_text(render_learning_journal_markdown(learning_rows, generated_at=generated_at), encoding="utf-8")
    _write_json(root / SCOREBOARD_STATE_PATH, state)
    _write_json(root / MANUAL_WATCH_JOURNAL_STATE_PATH, state)
    _write_json(root / LEARNING_JOURNAL_STATE_PATH, learning_state)
    journal_written = _append_jsonl_dedup(root / MANUAL_WATCH_JOURNAL_LOG_PATH, journal_rows) if append_journal else 0

    return {
        "scoreboard_rows_csv_path": str(root / SCOREBOARD_ROWS_CSV_PATH),
        "scoreboard_summary_csv_path": str(root / SCOREBOARD_SUMMARY_CSV_PATH),
        "scoreboard_markdown_path": str(root / SCOREBOARD_MD_PATH),
        "scoreboard_state_path": str(root / SCOREBOARD_STATE_PATH),
        "manual_watch_journal_csv_path": str(root / MANUAL_WATCH_JOURNAL_CSV_PATH),
        "manual_watch_journal_markdown_path": str(root / MANUAL_WATCH_JOURNAL_MD_PATH),
        "manual_watch_journal_state_path": str(root / MANUAL_WATCH_JOURNAL_STATE_PATH),
        "manual_watch_journal_log_path": str(root / MANUAL_WATCH_JOURNAL_LOG_PATH),
        "learning_journal_csv_path": str(root / LEARNING_JOURNAL_CSV_PATH),
        "learning_journal_markdown_path": str(root / LEARNING_JOURNAL_MD_PATH),
        "learning_journal_state_path": str(root / LEARNING_JOURNAL_STATE_PATH),
        "journal_rows_written": journal_written,
        "summary_rows": summary_rows,
        "detail_rows": detail_rows,
        "journal_rows": journal_rows,
        "learning_rows": learning_rows,
        "state": state,
        "learning_state": learning_state,
    }


def main() -> int:
    outputs = build_shadow_watch_outputs(Path.cwd())
    print(
        json.dumps(
            {
                key: value
                for key, value in outputs.items()
                if key not in {"summary_rows", "detail_rows", "journal_rows", "learning_rows"}
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


__all__ = [
    "MANUAL_WATCH_BUCKET",
    "SHADOW_ONLY_REASON",
    "build_manual_watch_journal_rows",
    "build_shadow_verification_scoreboard",
    "build_shadow_watch_outputs",
    "render_learning_journal_markdown",
    "render_manual_watch_journal",
    "render_scoreboard_markdown",
]


if __name__ == "__main__":
    raise SystemExit(main())
