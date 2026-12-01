from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: targeted fix-next diagnostics for EGLC, RJTT, and ZSPD without changing global truth authority.
"""

import csv
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

FIX_NEXT_ICAOS = ("EGLC", "RJTT", "ZSPD")
CONFIRMED_ALERT_STATES = {"market_confirmed", "market_confirmed_max"}
PENDING_ALERT_STATES = {"pending_confirmation", "pending_settlement_confirmation"}


def _minutes_between(start: Optional[datetime], end: Optional[datetime]) -> Optional[float]:
    if start is None or end is None:
        return None
    return round((end - start).total_seconds() / 60.0, 1)


def _iso_or_blank(value: Optional[datetime]) -> str:
    if value is None:
        return ""
    return value.isoformat(timespec="seconds")


def _parse_utc(value: object) -> Optional[datetime]:
    from analysis.project_market_repricing import parse_utc

    return parse_utc(value)


def _earliest_defined(*values: Optional[datetime]) -> Optional[datetime]:
    defined = [value for value in values if value is not None]
    return min(defined) if defined else None


def _timeline_state(row: Dict[str, object]) -> Dict[str, object]:
    observed = row.get("observed") or {}
    signals = row.get("signals") or {}
    last_signal = signals.get("last_signal") or {}
    return {
        "timestamp": _parse_utc(row.get("timestamp_utc")),
        "truth_status": str(
            observed.get("temperature_truth_contract_status")
            or observed.get("temperature_truth_status")
            or last_signal.get("temperature_truth_contract_status")
            or last_signal.get("temperature_truth_status")
            or ""
        ),
        "decision_ladder": str(
            observed.get("temperature_decision_ladder")
            or last_signal.get("temperature_decision_ladder")
            or ""
        ),
        "alert_status": str(
            observed.get("temperature_alert_status")
            or last_signal.get("temperature_alert_status")
            or ""
        ),
        "pre_alert_state": str(
            signals.get("pre_alert_state")
            or last_signal.get("pre_alert_state")
            or "none"
        ),
        "hot_alert_state": str(
            signals.get("hot_alert_state")
            or last_signal.get("hot_alert_state")
            or "idle"
        ),
    }


def _find_first_truth_shift(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    if not states:
        return None
    initial_truth = str(states[0].get("truth_status") or "")
    initial_ladder = str(states[0].get("decision_ladder") or "")
    if initial_truth in {"pending_confirmation", "market_confirmed", "blocked_by_source_mismatch"}:
        ts = states[0].get("timestamp")
        return ts if isinstance(ts, datetime) else None
    for state in states[1:]:
        truth_status = str(state.get("truth_status") or "")
        ladder = str(state.get("decision_ladder") or "")
        if truth_status and truth_status != initial_truth and truth_status != "display_only":
            ts = state.get("timestamp")
            return ts if isinstance(ts, datetime) else None
        if ladder and ladder != initial_ladder and ladder not in {"candidate", ""}:
            ts = state.get("timestamp")
            return ts if isinstance(ts, datetime) else None
    if getattr(analysis, "fact_obvious_at", None) is not None:
        return analysis.fact_obvious_at
    ts = states[0].get("timestamp")
    return ts if isinstance(ts, datetime) else None


def _find_first_detection(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    candidates: List[datetime] = []
    if getattr(analysis, "first_signal_aligned_at", None) is not None:
        candidates.append(analysis.first_signal_aligned_at)
    for state in states:
        ladder = str(state.get("decision_ladder") or "")
        truth = str(state.get("truth_status") or "")
        if ladder in {"confirmed", "market_confirmed", "blocked_by_source_mismatch"} or truth in {
            "pending_confirmation",
            "market_confirmed",
            "blocked_by_source_mismatch",
        }:
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                candidates.append(ts)
                break
    return min(candidates) if candidates else None


def _find_first_pre_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if str(state.get("pre_alert_state") or "none") != "none":
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def _find_first_pending_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if (
            str(state.get("hot_alert_state") or "") == "pending_confirmation"
            or str(state.get("alert_status") or "") in PENDING_ALERT_STATES
            or str(state.get("decision_ladder") or "") == "confirmed"
        ):
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def _find_first_confirmed_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if (
            str(state.get("hot_alert_state") or "") in CONFIRMED_ALERT_STATES
            or str(state.get("alert_status") or "") == "market_confirmed_max"
            or str(state.get("decision_ladder") or "") == "market_confirmed"
        ):
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def build_fix_next_transition_diagnostic(city_row: Dict[str, object]) -> Dict[str, object]:
    truth_status = str(city_row.get("temperature_truth_contract_status") or "")
    alert_status = str(city_row.get("temperature_alert_status") or "")
    decision_ladder = str(city_row.get("temperature_decision_ladder") or "")
    settlement_state = str(city_row.get("settlement_verification_state") or "")
    divergence_status = str(city_row.get("temperature_source_divergence_status") or "")
    hot_alert_state = str(city_row.get("hot_alert_state") or "")
    pre_alert_state = str(city_row.get("pre_alert_state") or "none")
    watch_window_active = bool(city_row.get("hot_market_watch_window_active"))
    next_gap = city_row.get("pre_alert_next_gap_c")
    forecast_upside = city_row.get("pre_alert_forecast_upside_c")
    resolution_guard_blocked = bool(city_row.get("resolution_guard_blocked"))
    settlement_mismatch = bool(city_row.get("settlement_mismatch_detected"))

    state = "idle"
    loss_reason = ""
    expected_next = ""

    if hot_alert_state == "stale/blocked" or resolution_guard_blocked or settlement_mismatch:
        state = "blocked"
        if settlement_mismatch or divergence_status in {"proxy_above_settlement", "settlement_above_proxy"}:
            loss_reason = "blocked_by_source_mismatch"
        elif settlement_state == "verified_open_day":
            loss_reason = "blocked_until_settlement_finalizes"
        else:
            loss_reason = "resolution_guard_blocked"
        expected_next = "pending_confirmation" if settlement_state == "verified_open_day" else "none"
    elif hot_alert_state == "market_confirmed_max" or alert_status == "market_confirmed_max":
        state = "market_confirmed_max"
        expected_next = "none"
    elif hot_alert_state == "pending_confirmation" or alert_status == "pending_settlement_confirmation" or truth_status == "pending_confirmation" or decision_ladder == "confirmed":
        state = "pending_confirmation"
        loss_reason = "open_day_settlement_not_finalized"
        expected_next = "market_confirmed_max"
    elif pre_alert_state != "none":
        state = "pre-alert"
        if settlement_state == "needs_verification":
            loss_reason = "settlement_unverified_prealert_only"
        expected_next = "pending_confirmation" if settlement_state == "verified_open_day" else "market_confirmed_max"
    elif watch_window_active:
        state = "watch"
        if settlement_state == "needs_verification":
            loss_reason = "settlement_unverified_watch_only"
        else:
            loss_reason = "watch_window_waiting_for_trigger"
        expected_next = "pre-alert"
    elif truth_status == "display_only" or decision_ladder == "candidate":
        state = "candidate"
        if settlement_state == "needs_verification":
            if next_gap is not None and float(next_gap) <= 1.0 and forecast_upside is not None and float(forecast_upside) >= 1.0:
                loss_reason = "watch_window_not_entered_under_unverified_settlement"
            else:
                loss_reason = "settlement_unverified_no_transition"
        elif settlement_state == "mismatch_detected":
            loss_reason = "candidate_blocked_by_mismatch"
        else:
            loss_reason = "candidate_waiting_for_support"
        expected_next = "watch"

    return {
        "transition_trace_state": state,
        "transition_loss_reason": loss_reason,
        "transition_expected_next_state": expected_next,
        "pending_alert_expected": settlement_state == "verified_open_day",
        "confirmed_alert_expected": settlement_state == "verified_finalized" or truth_status == "market_confirmed",
        "transition_summary": (
            f"{state}: {loss_reason}" if loss_reason else state
        ),
    }


def build_fix_next_city_rows(repo_root: Path, trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    from analysis.project_market_repricing import analyze_local_day, load_backtest_rows

    city_rows = {
        str(row.get("icao") or ""): dict(row)
        for row in list(trade_feed_payload.get("cities") or [])
        if str(row.get("icao") or "") in FIX_NEXT_ICAOS
    }
    backtest_dir = repo_root / "data" / "backtest_snapshots"

    rows: List[Dict[str, object]] = []
    for icao in FIX_NEXT_ICAOS:
        city_row = city_rows.get(icao, {})
        grouped_backtest = load_backtest_rows(backtest_dir, icao)
        local_date = max(grouped_backtest.keys()) if grouped_backtest else ""
        latest_day_rows = grouped_backtest.get(local_date, [])
        states = [_timeline_state(row) for row in latest_day_rows]
        analysis, _ = analyze_local_day(icao, local_date, latest_day_rows) if latest_day_rows else (None, [])

        truth_shift_at = _find_first_truth_shift(states, analysis) if analysis is not None else None
        detection_at = _find_first_detection(states, analysis) if analysis is not None else None
        pre_alert_at = _find_first_pre_alert(states)
        pending_alert_at = _find_first_pending_alert(states)
        confirmed_alert_at = _find_first_confirmed_alert(states)
        earliest_signal_at = _earliest_defined(
            detection_at,
            pre_alert_at,
            pending_alert_at,
            confirmed_alert_at,
        )
        if earliest_signal_at is not None and (
            truth_shift_at is None or earliest_signal_at < truth_shift_at
        ):
            truth_shift_at = earliest_signal_at
        eligible_alert_at = min(
            [item for item in (pre_alert_at, pending_alert_at, confirmed_alert_at) if item is not None],
            default=None,
        )
        lag_to_detection = _minutes_between(truth_shift_at, detection_at)
        lag_to_eligible = _minutes_between(truth_shift_at, eligible_alert_at)
        lag_to_confirmed = _minutes_between(truth_shift_at, confirmed_alert_at)

        transition = build_fix_next_transition_diagnostic(city_row)
        pending_expected = bool(transition.get("pending_alert_expected"))
        confirmed_expected = bool(transition.get("confirmed_alert_expected"))

        if detection_at is None:
            lag_start_stage = "detection"
        elif eligible_alert_at is None:
            lag_start_stage = "eligible_alert"
        elif confirmed_expected and confirmed_alert_at is None:
            lag_start_stage = "confirmed_alert"
        else:
            lag_start_stage = "none"

        if icao == "EGLC":
            action_summary = "Оставить city в gate, но восстановить early watch/tracing и явно показывать settlement-row missing."
        elif icao == "RJTT":
            action_summary = "Развести pending_confirmation и confirmed, сохранить blocked path при mismatch и не путать open-day settlement с hard confirm."
        else:
            action_summary = "Оставить gate при row-missing, но восстановить eligible->pending->confirmed tracing и не терять path в snapshot stream."

        rows.append(
            {
                "icao": icao,
                "city": city_row.get("city") or city_row.get("name") or icao,
                "local_date": local_date,
                "first_truth_shift_utc": _iso_or_blank(truth_shift_at),
                "first_detected_state_utc": _iso_or_blank(detection_at),
                "first_pre_alert_utc": _iso_or_blank(pre_alert_at),
                "first_pending_alert_utc": _iso_or_blank(pending_alert_at),
                "first_confirmed_alert_utc": _iso_or_blank(confirmed_alert_at),
                "first_eligible_alert_utc": _iso_or_blank(eligible_alert_at),
                "lag_to_detection_min": lag_to_detection if lag_to_detection is not None else "",
                "lag_to_eligible_alert_min": lag_to_eligible if lag_to_eligible is not None else "",
                "lag_to_confirmed_alert_min": lag_to_confirmed if lag_to_confirmed is not None else "",
                "current_truth_status": city_row.get("temperature_truth_contract_status") or "",
                "current_alert_status": city_row.get("temperature_alert_status") or "",
                "current_hot_alert_state": city_row.get("hot_alert_state") or "",
                "settlement_verification_state": city_row.get("settlement_verification_state") or "",
                "settlement_truth_check": city_row.get("settlement_truth_check") or "",
                "divergence_status": city_row.get("temperature_source_divergence_status") or "",
                "transition_trace_state": transition.get("transition_trace_state"),
                "transition_loss_reason": transition.get("transition_loss_reason"),
                "transition_expected_next_state": transition.get("transition_expected_next_state"),
                "pending_alert_expected": pending_expected,
                "confirmed_alert_expected": confirmed_expected,
                "lag_start_stage": lag_start_stage,
                "support_noise_score": (
                    (2 if str(city_row.get("model_agreement") or "") == "notable_divergence" else 1 if str(city_row.get("model_agreement") or "") == "slight_divergence" else 0)
                    + (1 if str(city_row.get("range_state") or "") not in {"", "neutral"} else 0)
                    + (1 if str(city_row.get("odds_status") or "") in {"cached_context_only", "fetch_failed"} else 0)
                ),
                "action_recommendation": "fix next",
                "action_summary": action_summary,
            }
        )

    return rows


def render_fix_next_cities_evidence(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Fix-Next Cities Evidence",
        "",
        "- Scope: `EGLC`, `RJTT`, `ZSPD` only.",
        "- Goal: trace where transition or alert-path weakens without changing global truth authority.",
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"## {row['icao']} {row['city']}",
                f"- Current truth: `{row.get('current_truth_status')}` / alert `{row.get('current_alert_status')}` / hot `{row.get('current_hot_alert_state')}`",
                f"- Settlement: `{row.get('settlement_verification_state')}` / truth-check `{row.get('settlement_truth_check')}` / divergence `{row.get('divergence_status')}`",
                f"- Transition trace: `{row.get('transition_trace_state')}` -> `{row.get('transition_expected_next_state') or 'none'}`",
                f"- Loss reason: `{row.get('transition_loss_reason') or 'none'}`",
                f"- Action: {row.get('action_summary')}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_fix_next_city_transitions(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Fix-Next City Transitions",
        "",
        "| ICAO | Truth shift | Detection | Pre-alert | Pending | Confirmed | Lag start | Loss reason |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {truth} | {detect} | {pre} | {pending} | {confirmed} | {lag_stage} | {loss} |".format(
                icao=row.get("icao") or "—",
                truth=row.get("first_truth_shift_utc") or "—",
                detect=row.get("first_detected_state_utc") or "—",
                pre=row.get("first_pre_alert_utc") or "—",
                pending=row.get("first_pending_alert_utc") or "—",
                confirmed=row.get("first_confirmed_alert_utc") or "—",
                lag_stage=row.get("lag_start_stage") or "none",
                loss=row.get("transition_loss_reason") or "—",
            )
        )
    return "\n".join(lines) + "\n"


def render_fix_next_city_actions(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Fix-Next City Actions",
        "",
    ]
    for row in rows:
        lines.append(
            "- `{icao}` {city}: `{state}`; next `{next_state}`; recommendation `{rec}`. {summary}".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                state=row.get("transition_trace_state") or "idle",
                next_state=row.get("transition_expected_next_state") or "none",
                rec=row.get("action_recommendation") or "monitor",
                summary=row.get("action_summary") or "",
            )
        )
    return "\n".join(lines) + "\n"


def write_fix_next_city_latency_csv(path: Path, rows: Sequence[Dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "first_truth_shift_utc",
        "first_detected_state_utc",
        "first_pre_alert_utc",
        "first_pending_alert_utc",
        "first_confirmed_alert_utc",
        "first_eligible_alert_utc",
        "lag_to_detection_min",
        "lag_to_eligible_alert_min",
        "lag_to_confirmed_alert_min",
        "lag_start_stage",
        "current_truth_status",
        "current_alert_status",
        "current_hot_alert_state",
        "settlement_verification_state",
        "divergence_status",
        "transition_trace_state",
        "transition_loss_reason",
        "pending_alert_expected",
        "confirmed_alert_expected",
        "support_noise_score",
        "action_recommendation",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return path
