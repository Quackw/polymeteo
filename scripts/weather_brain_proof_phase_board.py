#!/usr/bin/env python3
"""Proof-phase summary for weather brain QA.

This board is read-only. It summarizes settled truth, intraday replay, paper
simulation, and Telegram resolve QA so promotion decisions do not rely on a
single partial board.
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

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
TG_RESOLVE_JSON = ANALYSIS_DIR / "telegram_signal_vs_resolve_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_proof_phase_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_proof_phase_board.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def date_rank(value: Any) -> str:
    return str(value or "").strip()


def missing_truth_profile(truth_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    missing = [row for row in truth_rows if not row.get("truth_source")]
    by_date = Counter(str(row.get("local_date") or "") for row in missing if row.get("local_date"))
    dominant_date = by_date.most_common(1)[0][0] if by_date else None
    dominant_rows = by_date.get(dominant_date, 0) if dominant_date else 0
    future = [
        row for row in missing
        if dominant_date and date_rank(row.get("local_date")) > date_rank(dominant_date)
    ]
    historical = [
        row for row in missing
        if not dominant_date or date_rank(row.get("local_date")) < date_rank(dominant_date)
    ]
    return {
        "missing_truth_rows": len(missing),
        "missing_truth_dominant_date": dominant_date,
        "missing_truth_dominant_date_rows": dominant_rows,
        "missing_truth_future_rows": len(future),
        "missing_truth_historical_rows": len(historical),
        "missing_truth_other_rows": len(missing) - dominant_rows,
        "missing_truth_by_date": dict(by_date.most_common(8)),
        "missing_truth_historical_by_date": dict(Counter(str(row.get("local_date") or "") for row in historical).most_common(8)),
        "missing_truth_future_by_date": dict(Counter(str(row.get("local_date") or "") for row in future).most_common(8)),
        "missing_truth_historical_by_icao": dict(Counter(str(row.get("icao") or "") for row in historical).most_common(8)),
        "missing_truth_future_by_icao": dict(Counter(str(row.get("icao") or "") for row in future).most_common(8)),
    }


def replay_p1_profile(replay_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    p1 = [row for row in replay_rows if str(row.get("replay_priority") or "") == "P1"]
    by_status = Counter(str(row.get("replay_status") or "") for row in p1)
    by_reason = Counter(str(row.get("late_detection_reason") or "unknown") for row in p1)
    by_expected_signal = Counter(str(row.get("expected_early_signal") or "unknown") for row in p1)
    grouped: dict[str, list[str]] = {}
    for status in ("after_fact_learning", "late_context_learning", "too_early_learning", "truth_repair_needed", "missing_primary_trace"):
        icaos = []
        seen = set()
        for row in p1:
            if row.get("replay_status") != status:
                continue
            icao = str(row.get("icao") or "").strip().upper()
            if not icao or icao in seen:
                continue
            seen.add(icao)
            icaos.append(icao)
        grouped[status] = icaos
    profile = {
        "replay_p1_rows": len(p1),
        "replay_p1_by_status": dict(by_status),
        "replay_p1_after_fact_icaos": grouped.get("after_fact_learning", []),
        "replay_p1_late_context_icaos": grouped.get("late_context_learning", []),
        "replay_p1_too_early_icaos": grouped.get("too_early_learning", []),
        "replay_p1_truth_repair_icaos": grouped.get("truth_repair_needed", []),
        "replay_p1_missing_primary_icaos": grouped.get("missing_primary_trace", []),
    }
    repair_lanes: dict[str, str] = {}
    if profile["replay_p1_after_fact_icaos"]:
        repair_lanes["after_fact_learning"] = "find_pre_move_precursor_or_keep_as_after_fact_lesson"
    if profile["replay_p1_late_context_icaos"]:
        repair_lanes["late_context_learning"] = "teach_earlier_weather_phase_before_market_move"
    if profile["replay_p1_too_early_icaos"]:
        repair_lanes["too_early_learning"] = "tighten_hold_gate_until_temperature_phase_confirms"
    if profile["replay_p1_truth_repair_icaos"]:
        repair_lanes["truth_repair_needed"] = "repair_truth_source_before_model_judgement"
    if profile["replay_p1_missing_primary_icaos"]:
        repair_lanes["missing_primary_trace"] = "restore_primary_bucket_trace_before_replay_scoring"
    profile["replay_p1_repair_lanes"] = repair_lanes
    profile["replay_p1_by_late_detection_reason"] = dict(by_reason.most_common(8))
    profile["replay_p1_by_expected_early_signal"] = dict(by_expected_signal.most_common(8))
    delayed = sorted(
        p1,
        key=lambda row: safe_float(row.get("focus_delay_minutes")) if safe_float(row.get("focus_delay_minutes")) is not None else -1,
        reverse=True,
    )
    profile["replay_p1_top_focus_delays"] = [
        {
            "icao": row.get("icao"),
            "local_date": row.get("local_date"),
            "replay_status": row.get("replay_status"),
            "focus_delay_minutes": row.get("focus_delay_minutes"),
            "first_primary_bucket": row.get("first_primary_bucket"),
            "latest_primary_bucket": row.get("latest_primary_bucket"),
            "truth_bucket": row.get("truth_bucket"),
            "expected_early_signal": row.get("expected_early_signal"),
            "late_detection_reason": row.get("late_detection_reason"),
        }
        for row in delayed[:8]
    ]
    return profile


def paper_pending_profile(paper_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    supported = [
        row for row in paper_rows
        if str(row.get("paper_permission") or "") in {"paper_sim_weather_supported", "paper_sim_weather_supported_soft"}
    ]
    pending = [row for row in supported if str(row.get("paper_outcome") or "") == "paper_pending_truth"]
    closed = [row for row in supported if str(row.get("paper_outcome") or "") in {"paper_win", "paper_loss"}]
    return {
        "paper_supported_pending_cases": [
            {
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "entry_price": row.get("entry_price"),
                "paper_permission": row.get("paper_permission"),
            }
            for row in pending[:24]
        ],
        "paper_supported_pending_by_icao": dict(Counter(str(row.get("icao") or "") for row in pending).most_common(12)),
        "paper_supported_pending_by_strategy": dict(Counter(str(row.get("strategy") or "") for row in pending).most_common(12)),
        "paper_supported_closed_by_outcome": dict(Counter(str(row.get("paper_outcome") or "") for row in closed).most_common(4)),
    }


def proof_status(
    *,
    truth: Mapping[str, Any],
    replay: Mapping[str, Any],
    paper: Mapping[str, Any],
    missing_truth: Mapping[str, Any],
) -> str:
    claimed = safe_int(truth.get("claimed_scored_snapshots"))
    closed_paper = safe_int(paper.get("paper_closed_rows_all"))
    replay_hits = safe_int(replay.get("by_replay_status", {}).get("truth_usable_hit") if isinstance(replay.get("by_replay_status"), Mapping) else 0)
    older_missing = safe_int(missing_truth.get("missing_truth_historical_rows"))
    if claimed <= 0:
        return "waiting_for_scored_truth"
    if closed_paper <= 0:
        return "truth_scored_waiting_for_paper_closeout"
    if older_missing > 0:
        return "proof_started_with_truth_backlog"
    if replay_hits <= 0:
        return "paper_started_replay_needs_truth_hits"
    return "proof_started"


def next_actions(
    *,
    truth: Mapping[str, Any],
    replay: Mapping[str, Any],
    paper: Mapping[str, Any],
    tg: Mapping[str, Any],
    missing_truth: Mapping[str, Any],
) -> list[str]:
    actions: list[str] = []
    if safe_int(missing_truth.get("missing_truth_dominant_date_rows")) > 0:
        actions.append("wait_dominant_open_day_truth_closeout")
    if safe_int(missing_truth.get("missing_truth_historical_rows")) > 0:
        actions.append("resolve_missing_truth_rows")
    if safe_int(missing_truth.get("missing_truth_future_rows")) > 0:
        actions.append("ignore_future_local_date_until_open")
    if safe_int(replay.get("active_p1")) > 0:
        actions.append("triage_replay_p1_clusters")
    if safe_int(paper.get("duplicate_rows_removed")) <= 0 and safe_int(paper.get("raw_rows_before_dedup")) > safe_int(paper.get("rows")):
        actions.append("dedupe_paper_cases")
    if safe_int(paper.get("paper_pending_truth_rows_all")) > 0:
        actions.append("wait_or_close_pending_paper_truth")
    tg_rate = safe_float(tg.get("card_match_rate_on_closed"))
    if tg_rate is not None and tg_rate < 0.55:
        actions.append("keep_tg_strict_and_review_mismatch_clusters")
    if not actions:
        actions.append("promotion_review_ready_for_next_gate")
    return actions


def build_payload(
    *,
    truth_json: Path = TRUTH_JSON,
    replay_json: Path = REPLAY_JSON,
    paper_json: Path = PAPER_JSON,
    tg_resolve_json: Path = TG_RESOLVE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_json)
    replay_payload = read_json(replay_json)
    paper_payload = read_json(paper_json)
    tg_payload = read_json(tg_resolve_json)

    truth_summary = summary(truth_payload)
    replay_summary = summary(replay_payload)
    paper_summary = summary(paper_payload)
    tg_summary = summary(tg_payload)
    missing_truth = missing_truth_profile(rows(truth_payload))
    replay_p1 = replay_p1_profile(rows(replay_payload))
    paper_pending = paper_pending_profile(rows(paper_payload))

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_proof_phase_board",
        "read_only": True,
        "orders_sent": 0,
        "telegram_sends": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "proof_status": proof_status(truth=truth_summary, replay=replay_summary, paper=paper_summary, missing_truth=missing_truth),
            "truth_quality": truth_summary.get("quality"),
            "truth_claimed_scored_snapshots": truth_summary.get("claimed_scored_snapshots"),
            "truth_usable_hit_rate": truth_summary.get("usable_hit_rate"),
            "truth_missing_rows": (truth_summary.get("by_truth_source") or {}).get("missing") if isinstance(truth_summary.get("by_truth_source"), Mapping) else None,
            "truth_missing_dominant_date": missing_truth.get("missing_truth_dominant_date"),
            "truth_missing_dominant_date_rows": missing_truth.get("missing_truth_dominant_date_rows"),
            "truth_missing_future_rows": missing_truth.get("missing_truth_future_rows"),
            "truth_missing_historical_rows": missing_truth.get("missing_truth_historical_rows"),
            "truth_missing_other_rows": missing_truth.get("missing_truth_other_rows"),
            "truth_missing_by_date": missing_truth.get("missing_truth_by_date"),
            "truth_missing_historical_by_date": missing_truth.get("missing_truth_historical_by_date"),
            "truth_missing_future_by_date": missing_truth.get("missing_truth_future_by_date"),
            "truth_missing_historical_by_icao": missing_truth.get("missing_truth_historical_by_icao"),
            "truth_missing_future_by_icao": missing_truth.get("missing_truth_future_by_icao"),
            "replay_rows": replay_summary.get("series"),
            "replay_active_p1": replay_summary.get("active_p1"),
            "replay_truth_usable_hit": (replay_summary.get("by_replay_status") or {}).get("truth_usable_hit") if isinstance(replay_summary.get("by_replay_status"), Mapping) else None,
            "replay_after_fact": (replay_summary.get("by_replay_status") or {}).get("after_fact_learning") if isinstance(replay_summary.get("by_replay_status"), Mapping) else None,
            "replay_late_context": (replay_summary.get("by_replay_status") or {}).get("late_context_learning") if isinstance(replay_summary.get("by_replay_status"), Mapping) else None,
            "replay_too_early": (replay_summary.get("by_replay_status") or {}).get("too_early_learning") if isinstance(replay_summary.get("by_replay_status"), Mapping) else None,
            "replay_p1_by_status": replay_p1.get("replay_p1_by_status"),
            "replay_p1_after_fact_icaos": replay_p1.get("replay_p1_after_fact_icaos"),
            "replay_p1_late_context_icaos": replay_p1.get("replay_p1_late_context_icaos"),
            "replay_p1_too_early_icaos": replay_p1.get("replay_p1_too_early_icaos"),
            "replay_p1_repair_lanes": replay_p1.get("replay_p1_repair_lanes"),
            "replay_p1_by_late_detection_reason": replay_p1.get("replay_p1_by_late_detection_reason"),
            "replay_p1_by_expected_early_signal": replay_p1.get("replay_p1_by_expected_early_signal"),
            "replay_p1_top_focus_delays": replay_p1.get("replay_p1_top_focus_delays"),
            "paper_rows": paper_summary.get("rows"),
            "paper_raw_rows_before_dedup": paper_summary.get("raw_rows_before_dedup"),
            "paper_duplicate_rows_removed": paper_summary.get("duplicate_rows_removed"),
            "paper_supported_rows": paper_summary.get("paper_supported_rows"),
            "paper_closed_rows": paper_summary.get("paper_closed_rows"),
            "paper_pending_truth_rows": paper_summary.get("paper_pending_truth_rows"),
            "paper_win_rate": paper_summary.get("paper_win_rate"),
            "paper_supported_pending_cases": paper_pending.get("paper_supported_pending_cases"),
            "paper_supported_pending_by_icao": paper_pending.get("paper_supported_pending_by_icao"),
            "paper_supported_pending_by_strategy": paper_pending.get("paper_supported_pending_by_strategy"),
            "paper_supported_closed_by_outcome": paper_pending.get("paper_supported_closed_by_outcome"),
            "tg_sent_cards": tg_summary.get("sent_cards"),
            "tg_closed_cards": tg_summary.get("closed_cards"),
            "tg_card_match_rate_on_closed": tg_summary.get("card_match_rate_on_closed"),
            "next_actions": next_actions(truth=truth_summary, replay=replay_summary, paper=paper_summary, tg=tg_summary, missing_truth=missing_truth),
        },
        "source_paths": {
            "truth_json": str(truth_json),
            "replay_json": str(replay_json),
            "paper_json": str(paper_json),
            "tg_resolve_json": str(tg_resolve_json),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "—" if parsed is None else f"{parsed * 100:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Proof Phase Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only proof summary**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Proof status: **{s.get('proof_status')}**",
        f"- Truth quality / usable hit rate: **{s.get('truth_quality')} / {pct(s.get('truth_usable_hit_rate'))}**",
        f"- Truth claimed scored / missing rows: **{s.get('truth_claimed_scored_snapshots')} / {s.get('truth_missing_rows')}**",
        f"- Truth missing dominant / historical / future: **{s.get('truth_missing_dominant_date')} = {s.get('truth_missing_dominant_date_rows')} / {s.get('truth_missing_historical_rows')} / {s.get('truth_missing_future_rows')}**",
        f"- Replay rows / active P1 / truth hits: **{s.get('replay_rows')} / {s.get('replay_active_p1')} / {s.get('replay_truth_usable_hit')}**",
        f"- Replay after-fact / late / too-early: **{s.get('replay_after_fact')} / {s.get('replay_late_context')} / {s.get('replay_too_early')}**",
        f"- Paper rows raw->dedup / removed: **{s.get('paper_raw_rows_before_dedup')} -> {s.get('paper_rows')} / {s.get('paper_duplicate_rows_removed')}**",
        f"- Paper supported / closed / pending: **{s.get('paper_supported_rows')} / {s.get('paper_closed_rows')} / {s.get('paper_pending_truth_rows')}**",
        f"- Telegram closed cards / match rate: **{s.get('tg_closed_cards')} / {pct(s.get('tg_card_match_rate_on_closed'))}**",
        "",
        "## Truth Backlog",
        "",
        f"- Historical by date: `{s.get('truth_missing_historical_by_date')}`",
        f"- Historical by ICAO: `{s.get('truth_missing_historical_by_icao')}`",
        f"- Future by date: `{s.get('truth_missing_future_by_date')}`",
        f"- Future by ICAO: `{s.get('truth_missing_future_by_icao')}`",
        "",
        "## Replay P1 Clusters",
        "",
        f"- After-fact: `{s.get('replay_p1_after_fact_icaos')}`",
        f"- Late context: `{s.get('replay_p1_late_context_icaos')}`",
        f"- Too early: `{s.get('replay_p1_too_early_icaos')}`",
        f"- Repair lanes: `{s.get('replay_p1_repair_lanes')}`",
        f"- Reasons: `{s.get('replay_p1_by_late_detection_reason')}`",
        f"- Expected early signals: `{s.get('replay_p1_by_expected_early_signal')}`",
        "",
        "### Top Focus Delays",
        "",
        "| ICAO | Date | Status | Delay min | First | Latest | Truth | Expected signal | Reason |",
        "|---:|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for row in s.get("replay_p1_top_focus_delays") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {date} | {status} | {delay} | {first} | {latest} | {truth} | {signal} | {reason} |".format(
                icao=row.get("icao"),
                date=row.get("local_date"),
                status=row.get("replay_status"),
                delay=row.get("focus_delay_minutes"),
                first=row.get("first_primary_bucket"),
                latest=row.get("latest_primary_bucket"),
                truth=row.get("truth_bucket"),
                signal=row.get("expected_early_signal"),
                reason=row.get("late_detection_reason"),
            )
        )
    lines.extend(
        [
            "",
            "## Paper Pending",
            "",
            f"- Pending by ICAO: `{s.get('paper_supported_pending_by_icao')}`",
            f"- Pending by strategy: `{s.get('paper_supported_pending_by_strategy')}`",
            f"- Closed by outcome: `{s.get('paper_supported_closed_by_outcome')}`",
            "",
            "| ICAO | Date | Strategy | Side | Bucket | Entry | Permission |",
            "|---:|---:|---|---:|---:|---:|---|",
        ]
    )
    for row in s.get("paper_supported_pending_cases") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {date} | {strategy} | {side} | {bucket} | {entry} | {permission} |".format(
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                entry=row.get("entry_price"),
                permission=row.get("paper_permission"),
            )
        )
    lines.extend(
        [
            "",
            "## Next Actions",
            "",
        ]
    )
    for action in s.get("next_actions") or []:
        lines.append(f"- `{action}`")
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")


def run_weather_brain_proof_phase_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_proof_phase_board()
    s = payload["summary"]
    print(
        "weather_brain_proof_phase_board "
        f"status={s['proof_status']} truth={s['truth_quality']} "
        f"paper_closed={s['paper_closed_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
