#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PM_CANDIDATES = [
    Path("/Users/mac/Projects/polymeteo"),
    Path("/opt/polymeteo_executor"),
    ROOT.parent / "polymeteo",
]
PM = next((path for path in PM_CANDIDATES if path.exists()), PM_CANDIDATES[0])
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
DAY_STATE = PM / "data/day_state.json"
DAY_STATE_SHADOW = OUT / "weather_day_state_full_shadow.json"
DAY_STATE_GUARD = OUT / f"weather_day_state_guard_{RUN_DATE}.json"

BOARD_JSON = OUT / f"weather_system_control_board_{RUN_DATE}.json"
BOARD_MD = OUT / f"weather_system_control_board_{RUN_DATE}.md"


def configure_csv_field_limit() -> int:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return limit
        except OverflowError:
            limit //= 10


CSV_FIELD_LIMIT = configure_csv_field_limit()


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any, *, now: datetime) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((now - parsed).total_seconds() / 60.0, 1)


def file_age_minutes(path: Path, *, now: datetime) -> float | None:
    if not path.exists():
        return None
    return round((now.timestamp() - path.stat().st_mtime) / 60.0, 1)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def dated_or_latest(date_path: Path, pattern: str) -> Path:
    if date_path.exists():
        return date_path
    latest = latest_file(pattern)
    return latest if latest is not None else date_path


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def loop_state(path: Path, *, now: datetime) -> dict[str, Any]:
    payload = read_json(path)
    generated = payload.get("generated_at_utc", "")
    age = age_minutes(generated, now=now)
    return {
        "file": str(path),
        "status": payload.get("status", "missing"),
        "mode": payload.get("mode", ""),
        "generated_at_utc": generated,
        "age_minutes": age,
        "cycles_completed": payload.get("cycles_completed", ""),
        "hot_count": payload.get("hot_count", ""),
    }


def main() -> None:
    now = now_dt()
    live_loop_path = dated_or_latest(
        OUT / f"weather_live_preprint_loop_{RUN_DATE}.json",
        "weather_live_preprint_loop_*.json",
    )
    hot_loop_path = dated_or_latest(
        OUT / f"weather_hot_city_watch_loop_{RUN_DATE}.json",
        "weather_hot_city_watch_loop_*.json",
    )
    live_loop = loop_state(live_loop_path, now=now)
    hot_loop = loop_state(hot_loop_path, now=now)

    pult_payload = read_json(
        dated_or_latest(OUT / f"weather_live_preprint_pult_{RUN_DATE}.json", "weather_live_preprint_pult_*.json")
    )
    pult_rows = pult_payload.get("rows", [])
    if not isinstance(pult_rows, list):
        pult_rows = []
    pult_counts = Counter(str(row.get("preprint_status", "")) for row in pult_rows if isinstance(row, dict))

    journal_rows = read_csv(OUT / "weather_live_preprint_paper_journal.csv")
    journal_counts = Counter(row.get("outcome_status", "") for row in journal_rows)
    journal_fields = set(journal_rows[0].keys()) if journal_rows else set()
    required_journal_fields = {
        "weather_alignment",
        "audit_status",
        "weather_blockers",
        "observed_freshness_corrected",
        "trust_tier",
    }
    journal_ready = required_journal_fields.issubset(journal_fields)
    source_review_rows = read_csv(OUT / "weather_source_review_paper_candidates.csv")
    source_review_open = [
        row for row in source_review_rows if row.get("outcome_status") == "open_source_review"
    ]
    source_review_paper_candidates = [
        row
        for row in source_review_rows
        if row.get("paper_decision") == "paper_trade_candidate_after_review"
        and row.get("outcome_status") == "open_source_review"
    ]

    conflict_payload = read_json(
        dated_or_latest(OUT / f"weather_conflict_backtest_{RUN_DATE}.json", "weather_conflict_backtest_*.json")
    )
    conflict_meta = conflict_payload.get("meta", {}) if isinstance(conflict_payload.get("meta", {}), dict) else {}
    conflict_counts = conflict_meta.get("conflict_counts", {})
    bad_by_bucket = conflict_meta.get("bad_by_bucket", {})
    execution_todo_payload = read_json(
        dated_or_latest(OUT / f"weather_execution_proof_todo_{RUN_DATE}.json", "weather_execution_proof_todo_*.json")
    )
    execution_todo_summary = (
        execution_todo_payload.get("summary", {})
        if isinstance(execution_todo_payload.get("summary", {}), dict)
        else {}
    )
    execution_capture_payload = read_json(
        dated_or_latest(
            OUT / f"weather_execution_proof_capture_{RUN_DATE}.json",
            "weather_execution_proof_capture_*.json",
        )
    )
    execution_capture_summary = (
        execution_capture_payload.get("summary", {})
        if isinstance(execution_capture_payload.get("summary", {}), dict)
        else {}
    )
    execution_scorecard_payload = read_json(
        dated_or_latest(
            OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.json",
            "weather_execution_proof_scorecard_*.json",
        )
    )
    execution_scorecard_summary = (
        execution_scorecard_payload.get("summary", {})
        if isinstance(execution_scorecard_payload.get("summary", {}), dict)
        else {}
    )
    closeout_readiness_payload = read_json(
        dated_or_latest(
            OUT / f"weather_closeout_readiness_board_{RUN_DATE}.json",
            "weather_closeout_readiness_board_*.json",
        )
    )
    closeout_readiness_summary = (
        closeout_readiness_payload.get("summary", {})
        if isinstance(closeout_readiness_payload.get("summary", {}), dict)
        else {}
    )
    outcome_safety_payload = read_json(
        dated_or_latest(
            OUT / f"weather_outcome_safety_audit_{RUN_DATE}.json",
            "weather_outcome_safety_audit_*.json",
        )
    )
    outcome_safety_summary = (
        outcome_safety_payload.get("summary", {})
        if isinstance(outcome_safety_payload.get("summary", {}), dict)
        else {}
    )
    outcome_safety_age = age_minutes(
        outcome_safety_summary.get("generated_at_utc") or outcome_safety_payload.get("generated_at_utc"),
        now=now,
    )
    scorecard_generated = parse_dt(
        execution_scorecard_summary.get("generated_at_utc") or execution_scorecard_payload.get("generated_at_utc")
    )
    safety_generated = parse_dt(
        outcome_safety_summary.get("generated_at_utc") or outcome_safety_payload.get("generated_at_utc")
    )
    micro_live_payload = read_json(
        dated_or_latest(
            OUT / f"weather_micro_live_readiness_{RUN_DATE}.json",
            "weather_micro_live_readiness_*.json",
        )
    )
    micro_live_summary = (
        micro_live_payload.get("summary", {})
        if isinstance(micro_live_payload.get("summary", {}), dict)
        else {}
    )
    money_hunt_payload = read_json(
        dated_or_latest(
            OUT / f"weather_money_hunt_board_{RUN_DATE}.json",
            "weather_money_hunt_board_*.json",
        )
    )
    money_hunt_summary = (
        money_hunt_payload.get("summary", {})
        if isinstance(money_hunt_payload.get("summary", {}), dict)
        else {}
    )
    edge_acceleration_payload = read_json(
        dated_or_latest(
            OUT / f"weather_edge_acceleration_watch_{RUN_DATE}.json",
            "weather_edge_acceleration_watch_*.json",
        )
    )
    edge_acceleration_summary = (
        edge_acceleration_payload.get("summary", {})
        if isinstance(edge_acceleration_payload.get("summary", {}), dict)
        else {}
    )
    hot_weather_refresh_payload = read_json(
        dated_or_latest(
            OUT / f"weather_hot_weather_refresh_{RUN_DATE}.json",
            "weather_hot_weather_refresh_*.json",
        )
    )
    learning_payload = read_json(
        dated_or_latest(
            OUT / f"weather_learning_board_{RUN_DATE}.json",
            "weather_learning_board_*.json",
        )
    )
    canonical_day_state = read_json(DAY_STATE)
    shadow_day_state = read_json(DAY_STATE_SHADOW)
    day_state_guard = read_json(DAY_STATE_GUARD)
    canonical_count = len(canonical_day_state)
    shadow_count = len(shadow_day_state)
    trusted_weather_count = max(canonical_count, shadow_count)
    external_writer_isolated = canonical_count < 40 <= shadow_count
    weather_protection = {
        "canonical_count": canonical_count,
        "shadow_count": shadow_count,
        "trusted_count": trusted_weather_count,
        "external_writer_isolated": external_writer_isolated,
        "shadow_age_minutes": file_age_minutes(DAY_STATE_SHADOW, now=now),
        "guard_status": day_state_guard.get("status", "missing"),
        "guard_action": day_state_guard.get("action", ""),
        "guard_age_minutes": file_age_minutes(DAY_STATE_GUARD, now=now),
    }

    blockers: list[str] = []
    warnings: list[str] = []
    if trusted_weather_count < 40:
        blockers.append("protected weather snapshot too small")
    if weather_protection["shadow_age_minutes"] is None or weather_protection["shadow_age_minutes"] > 10:
        blockers.append("protected weather snapshot stale")
    if day_state_guard.get("status") not in {"ok", "running"}:
        blockers.append("day_state guard is not ok")
    if external_writer_isolated:
        warnings.append("old Polymeteo day_state writer isolated; protected shadow is used")
    for name, state in [("live pre-print loop", live_loop), ("hot city loop", hot_loop)]:
        if state["status"] == "degraded_weather_refresh" and name == "live pre-print loop":
            warnings.append(f"{name}: full weather refresh degraded; hot/scout refresh is covering hunt")
        elif state["status"] not in {"ok", "running"}:
            blockers.append(f"{name}: status {state['status']}")
        age = state.get("age_minutes")
        if age is None or age > 10:
            blockers.append(f"{name}: stale report")
    if not journal_ready:
        blockers.append("paper journal missing conflict fields")
    safety_status = outcome_safety_summary.get("status", "missing")
    if safety_status != "pass":
        blockers.append(
            f"outcome safety audit: status {safety_status}, critical {outcome_safety_summary.get('critical_count', 'missing')}"
        )
    if outcome_safety_age is None or outcome_safety_age > 5:
        blockers.append("outcome safety audit: missing/stale report")
    if scorecard_generated and safety_generated and safety_generated + timedelta(minutes=2) < scorecard_generated:
        blockers.append("outcome safety audit: older than execution scorecard")

    hot_count = int(hot_loop.get("hot_count") or 0)
    open_outcomes = int(journal_counts.get("open_pending_outcome", 0))
    decision = "paper/watch only"
    if blockers:
        decision = "repair first"
    elif hot_count > 0:
        decision = "hot watch active, still paper only"

    payload = {
        "schema_version": 1,
        "generated_at_utc": now.isoformat(),
        "decision": decision,
        "money_status": "off",
        "blockers": blockers,
        "warnings": warnings,
        "live_loop": live_loop,
        "hot_loop": hot_loop,
        "pult_status_counts": dict(pult_counts),
        "journal_total": len(journal_rows),
        "journal_outcomes": dict(journal_counts),
        "journal_conflict_fields_ready": journal_ready,
        "source_review_total": len(source_review_rows),
        "source_review_open": len(source_review_open),
        "source_review_paper_candidates": len(source_review_paper_candidates),
        "open_paper_outcomes": open_outcomes,
        "conflict_counts": conflict_counts,
        "conflict_bad_by_bucket": bad_by_bucket,
        "execution_proof_todo": execution_todo_summary,
        "execution_proof_capture": execution_capture_summary,
        "execution_proof_scorecard": execution_scorecard_summary,
        "closeout_readiness": closeout_readiness_summary,
        "outcome_safety": outcome_safety_summary,
        "outcome_safety_age_minutes": outcome_safety_age,
        "micro_live_readiness": micro_live_summary,
        "money_hunt": money_hunt_summary,
        "edge_acceleration": edge_acceleration_summary,
        "hot_weather_refresh": hot_weather_refresh_payload,
        "learning_board": learning_payload,
        "weather_protection": weather_protection,
    }
    write_json(BOARD_JSON, payload)

    lines = [
        f"# Weather System Control Board - {RUN_DATE}",
        "",
        "Одна страница контроля: живы ли сторожа, всё ли фиксируется, можно ли доверять картине.",
        "",
        f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- решение сейчас: `{decision}`",
        f"- деньги: `{payload['money_status']}`",
        f"- погодная база: trusted `{trusted_weather_count}` / raw `{canonical_count}` / protected `{shadow_count}`",
        f"- старый raw-файл изолирован: `{'yes' if external_writer_isolated else 'no'}`",
        "",
        "## Сторожа",
        "",
        "| Узел | Статус | Режим | Возраст отчёта | Циклы |",
        "|---|---|---|---:|---:|",
        f"| live pre-print | `{live_loop['status']}` |  | `{live_loop['age_minutes']}` мин | `{live_loop['cycles_completed']}` |",
        f"| hot city watch | `{hot_loop['status']}` | `{hot_loop['mode']}` | `{hot_loop['age_minutes']}` мин | `{hot_loop['cycles_completed']}` |",
        "",
        "## Фиксация",
        "",
        f"- paper-сигналов в журнале: `{len(journal_rows)}`",
        f"- открытых исходов: `{open_outcomes}`",
        f"- поля конфликта в журнале: `{'yes' if journal_ready else 'no'}`",
        f"- source-review открытых: `{len(source_review_open)}`",
        f"- source-review paper-кандидатов: `{len(source_review_paper_candidates)}`",
        f"- hot cities сейчас: `{hot_count}`",
        f"- hot weather refresh checked/scout: `{hot_weather_refresh_payload.get('checked_count', 'missing')}` / `{hot_weather_refresh_payload.get('scout_count', 'missing')}`",
        f"- задач по стакану/fill: `{execution_todo_summary.get('todo_rows', 0)}`",
        f"- срочных задач по стакану/fill: `{execution_todo_summary.get('priority_1', 0)}`",
        f"- автоматических снимков стакана: `{execution_capture_summary.get('captured_rows', 0)}`",
        f"- доказанных стаканом: `{execution_capture_summary.get('execution_proof_present', 0)}`",
        f"- execution-proof закрытых: `{execution_scorecard_summary.get('closed_execution_proof', 0)}`",
        f"- execution-proof PnL/$1: `{execution_scorecard_summary.get('realistic_pnl_per_1usd_closed_sum', 0)}`",
        f"- closeout ready: `{closeout_readiness_summary.get('ready_to_close', 'missing')}`",
        f"- closeout wait local close: `{closeout_readiness_summary.get('wait_local_close', 'missing')}`",
        f"- safety audit: `{outcome_safety_summary.get('status', 'missing')}` / critical `{outcome_safety_summary.get('critical_count', 'missing')}` / age `{outcome_safety_age}` мин",
        f"- micro-live readiness: `{micro_live_summary.get('decision', 'missing')}`",
        f"- следующий ход по деньгам: {micro_live_summary.get('next_action', 'нет свежей readiness-доски')}",
        f"- охота manual $1 review: `{money_hunt_summary.get('manual_review_count', 'missing')}`",
        f"- охота peak-lock ≤ review: `{money_hunt_summary.get('peak_lock_manual_review_count', 'missing')}`",
        f"- охота fast watch: `{money_hunt_summary.get('watch_fast_count', 'missing')}`",
        f"- охота no trade: `{money_hunt_summary.get('no_trade_count', 'missing')}`",
        f"- edge radar speed/sleep: `{edge_acceleration_summary.get('heating_speed_market_asleep', 'missing')}`",
        f"- edge radar almost/pair/source: `{edge_acceleration_summary.get('almost_bucket_cheap', 'missing')}` / `{edge_acceleration_summary.get('pair_switch_watch', 'missing')}` / `{edge_acceleration_summary.get('source_lag_scout', 'missing')}`",
        f"- учеба proof win/loss: `{learning_payload.get('proof_wins', 'missing')}/{learning_payload.get('proof_losses', 'missing')}`",
        f"- учеба source-lag losses: `{learning_payload.get('source_lag_losses', 'missing')}`",
        "",
        "## Конфликты",
        "",
    ]
    if conflict_counts:
        for key, value in conflict_counts.items():
            bad = bad_by_bucket.get(key, {}) if isinstance(bad_by_bucket, dict) else {}
            lines.append(
                f"- `{key}`: `{value}` сигналов, плохих `{bad.get('bad', '')}` из `{bad.get('total', '')}`"
            )
    else:
        lines.append("Нет свежего conflict backtest.")

    lines.extend(["", "## Инженерное Правило", ""])
    if blockers:
        for item in blockers:
            lines.append(f"- ремонт: {item}")
    else:
        lines.append("- система жива, но реальные деньги выключены до накопления доказательств.")
    if warnings:
        for item in warnings:
            lines.append(f"- предупреждение: {item}")
    lines.extend(
        [
            "- конфликт не даёт разрешение на деньги, но может попасть в source-review.",
            "- source-review нужен, чтобы не потерять задержку WU/live/market.",
            "- каждый новый paper-вход должен сохранять состояние погоды в момент входа.",
            "- каждый новый paper-вход с ценой должен иметь стакан/fill TODO.",
            "- peak_locked не является финальным исходом; финал только после конца локального дня или official/manual settlement.",
            "- закрытие исходов обязательно, иначе edge не считается доказанным.",
            "",
            "Файлы:",
            "",
            f"- `{BOARD_JSON}`",
            f"- `{BOARD_MD}`",
        ]
    )
    BOARD_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(BOARD_MD)
    print(BOARD_JSON)


if __name__ == "__main__":
    main()
