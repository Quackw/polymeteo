#!/usr/bin/env python3
"""Control board for the narrow early-entry weather-core lane.

This report intentionally ignores the broad mixed paper flow. It tracks only
the early-entry classes that matter for proving whether the weather head can
see cheap early entries before the market fully catches up:

- pre_peak_stall_upper_NO
- post_peak_upper_NO
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_core_helicopter_promotion_matrix import run_helicopter_promotion_matrix  # noqa: E402
from scripts.weather_core_watch_evidence_queue import run_weather_core_watch_evidence_queue  # noqa: E402
from scripts.weather_core_paper_first_simulator import run_weather_core_paper_first_simulator  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
WATCH_EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
WATCH_EVIDENCE_MD = ANALYSIS_DIR / "weather_core_watch_evidence_queue.md"
PROMOTION_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
PROMOTION_MD = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.md"
PAPER_FIRST_JSON = ANALYSIS_DIR / "weather_core_paper_first_simulator.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
TEMP_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
REGISTRY_JSON = ANALYSIS_DIR / "strategy_registry_status.json"

OUTPUT_JSON = ANALYSIS_DIR / "early_entry_control_board.json"
OUTPUT_MD = ANALYSIS_DIR / "early_entry_control_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "early_entry_control_board.csv"

EARLY_ENTRY_STRATEGIES = ("pre_peak_stall_upper_NO", "post_peak_upper_NO")
VALIDATION_MIN_CLOSED = 10
EDGE_MIN_CLOSED = 25
PROMOTION_MIN_CLOSED = 40
MIN_WIN_RATE = 0.50
MAX_VALIDATION_TOP_ICAO_SHARE = 0.70
MAX_EDGE_TOP_ICAO_SHARE = 0.60
MAX_PROMOTION_TOP_ICAO_SHARE = 0.50
MIN_EDGE_DISTINCT_ICAOS = 3
MIN_PROMOTION_DISTINCT_ICAOS = 4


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


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def stage_name(closed_rows: int) -> str:
    if closed_rows < VALIDATION_MIN_CLOSED:
        return "collecting_early_entry_closes"
    if closed_rows < EDGE_MIN_CLOSED:
        return "early_validation_window"
    if closed_rows < PROMOTION_MIN_CLOSED:
        return "early_edge_window"
    return "early_promotion_window"


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "money_allowed_by_this_report": False,
    }


def early_rows(payload: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    all_early = [
        row
        for row in rows(payload)
        if str(row.get("strategy") or "") in EARLY_ENTRY_STRATEGIES and bool(row.get("realistic_entry"))
    ]
    closed = [row for row in all_early if safe_float(row.get("paper_pnl_usd")) is not None]
    return all_early, closed


def registry_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        strategy = str(row.get("strategy") or "")
        if strategy:
            out[strategy] = row
    return out


def build_payload(
    *,
    paper_first_json: Path = PAPER_FIRST_JSON,
    gap_json: Path = GAP_JSON,
    temp_json: Path = TEMP_JSON,
    registry_json: Path = REGISTRY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_first_json)
    gap_payload = read_json(gap_json)
    temp_payload = read_json(temp_json)
    registry_payload = read_json(registry_json)

    early, closed = early_rows(paper_payload)
    wins = sum(1 for row in closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0)
    losses = len(closed) - wins
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    win_rate = ratio(wins, len(closed))

    by_icao: Counter[str] = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
    by_strategy: Counter[str] = Counter(str(row.get("strategy") or "") for row in closed if str(row.get("strategy") or ""))
    top_icao, _, top_icao_share = counter_share(by_icao, len(closed))
    top_strategy, _, top_strategy_share = counter_share(by_strategy, len(closed))

    strategy_totals: dict[str, dict[str, Any]] = {}
    for strategy in EARLY_ENTRY_STRATEGIES:
        strategy_rows = [row for row in early if str(row.get("strategy") or "") == strategy]
        strategy_closed = [row for row in closed if str(row.get("strategy") or "") == strategy]
        strategy_wins = sum(1 for row in strategy_closed if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0)
        strategy_losses = len(strategy_closed) - strategy_wins
        strategy_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in strategy_closed), 4)
        strategy_totals[strategy] = {
            "rows": len(strategy_rows),
            "closed_rows": len(strategy_closed),
            "wins": strategy_wins,
            "losses_or_flat": strategy_losses,
            "win_rate": ratio(strategy_wins, len(strategy_closed)),
            "paper_pnl_usd": strategy_pnl,
        }

    registry_rows = registry_by_strategy(registry_payload)
    strategy_statuses = {
        strategy: {
            "status": (registry_rows.get(strategy) or {}).get("status"),
            "reason": (registry_rows.get(strategy) or {}).get("reason"),
            "next_action": (registry_rows.get(strategy) or {}).get("next_action"),
        }
        for strategy in EARLY_ENTRY_STRATEGIES
    }

    active_p0 = list(summary(gap_payload).get("p0_icaos") or [])
    active_p1 = list(summary(gap_payload).get("p1_icaos") or [])
    source_blocked = list(summary(temp_payload).get("source_blocked_icaos") or [])
    quality_ok = not active_p0 and not active_p1 and not source_blocked

    distinct_closed_icaos = sorted(by_icao)
    stage = stage_name(len(closed))
    strategy_coverage_ok = all(strategy_totals[strategy]["closed_rows"] > 0 for strategy in EARLY_ENTRY_STRATEGIES)

    validation_ok = (
        len(closed) >= VALIDATION_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_VALIDATION_TOP_ICAO_SHARE
    )
    edge_ok = (
        len(closed) >= EDGE_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_EDGE_TOP_ICAO_SHARE
        and len(distinct_closed_icaos) >= MIN_EDGE_DISTINCT_ICAOS
        and strategy_coverage_ok
    )
    promotion_ok = (
        len(closed) >= PROMOTION_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
        and len(distinct_closed_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
        and strategy_coverage_ok
    )

    if not quality_ok:
        verdict = "hold_quality_repairs"
        next_action = "stabilize current quality layer before trusting early-entry edge"
    elif len(closed) < VALIDATION_MIN_CLOSED:
        verdict = "wait_more_early_entry_closes"
        next_action = "collect more closed early-entry paper cases"
    elif len(closed) < EDGE_MIN_CLOSED:
        verdict = "early_validation_pass_so_far" if validation_ok else "early_validation_fail_stop"
        next_action = (
            "hold policy steady and keep collecting early-entry closes"
            if validation_ok
            else "do not expand early-entry lane until validation sample turns positive"
        )
    elif len(closed) < PROMOTION_MIN_CLOSED:
        verdict = "early_edge_pass_so_far" if edge_ok else "early_edge_fail_stop"
        next_action = (
            "continue only this narrow early-entry lane and accumulate more closes"
            if edge_ok
            else "cut or redesign early-entry lane; edge is not durable enough"
        )
    else:
        verdict = "early_promotion_review_ready" if promotion_ok else "early_promotion_fail_stop"
        next_action = (
            "prepare promotion review only for this early-entry lane"
            if promotion_ok
            else "do not promote early-entry lane yet"
        )

    control_rows = [
        check_row(
            check="quality_repairs_clear",
            current={"active_p0": active_p0, "active_p1": active_p1, "source_blocked": source_blocked},
            threshold="no active P0/P1 or source blockers",
            status="pass" if quality_ok else "fail",
            note="We do not judge early-entry edge while the quality layer is in active repair churn.",
        ),
        check_row(
            check="early_closed_rows",
            current=len(closed),
            threshold=f"validation={VALIDATION_MIN_CLOSED}, edge={EDGE_MIN_CLOSED}, promotion={PROMOTION_MIN_CLOSED}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED
                else "track"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="Count only closed realistic entries for pre_peak_stall_upper_NO and post_peak_upper_NO.",
        ),
        check_row(
            check="early_pnl_positive",
            current=pnl,
            threshold="> 0",
            status="pass" if pnl > 0 and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="Ignore broad mixed paper; this measures only the narrow early-entry lane.",
        ),
        check_row(
            check="early_win_rate",
            current=win_rate,
            threshold=f">= {MIN_WIN_RATE:.2f}",
            status="pass" if (win_rate or 0.0) >= MIN_WIN_RATE and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="A good early-entry lane should still win more often than it loses once the sample is non-trivial.",
        ),
        check_row(
            check="top_icao_concentration",
            current=top_icao_share,
            threshold=f"validation<={MAX_VALIDATION_TOP_ICAO_SHARE:.2f}, edge<={MAX_EDGE_TOP_ICAO_SHARE:.2f}, promotion<={MAX_PROMOTION_TOP_ICAO_SHARE:.2f}",
            status="pass" if top_icao_share is None or (len(closed) < VALIDATION_MIN_CLOSED) or (top_icao_share <= MAX_VALIDATION_TOP_ICAO_SHARE) else "fail",
            note="We do not want the whole story to depend on one lucky city.",
        ),
        check_row(
            check="strategy_coverage",
            current={strategy: strategy_totals[strategy]["closed_rows"] for strategy in EARLY_ENTRY_STRATEGIES},
            threshold="both early-entry strategies should appear in closed rows before promotion review",
            status="pass" if strategy_coverage_ok else "track" if len(closed) < EDGE_MIN_CLOSED else "fail",
            note="If only one of pre_peak/post_peak works, we should say that explicitly instead of pretending the whole early lane is proven.",
        ),
    ]

    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "early_entry_control_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "stage": stage,
            "early_entry_verdict": verdict,
            "next_action": next_action,
            "active_p0_icaos": active_p0,
            "active_p1_icaos": active_p1,
            "source_blocked_icaos": source_blocked,
            "early_rows": len(early),
            "early_closed_rows": len(closed),
            "early_wins": wins,
            "early_losses_or_flat": losses,
            "early_win_rate": win_rate,
            "early_pnl_usd": pnl,
            "distinct_closed_icaos": len(distinct_closed_icaos),
            "closed_icaos": distinct_closed_icaos,
            "top_icao": top_icao,
            "top_icao_share": top_icao_share,
            "top_strategy": top_strategy,
            "top_strategy_share": top_strategy_share,
            "strategy_totals": strategy_totals,
            "strategy_statuses": strategy_statuses,
        },
        "rows": control_rows,
        "source_paths": {
            "paper_first_json": str(paper_first_json),
            "gap_json": str(gap_json),
            "temp_json": str(temp_json),
            "registry_json": str(registry_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    strategy_totals = s.get("strategy_totals") if isinstance(s.get("strategy_totals"), Mapping) else {}
    strategy_statuses = s.get("strategy_statuses") if isinstance(s.get("strategy_statuses"), Mapping) else {}
    lines = [
        "# Early Entry Control Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Tracks only the narrow early-entry weather-core lane:",
        f"- `{EARLY_ENTRY_STRATEGIES[0]}`",
        f"- `{EARLY_ENTRY_STRATEGIES[1]}`",
        "",
        "## Summary",
        "",
        f"- Stage: **{s.get('stage')}**",
        f"- Verdict: **{s.get('early_entry_verdict')}**",
        f"- Early closed rows: **{s.get('early_closed_rows')}**",
        f"- Early wins/loss-flat: **{s.get('early_wins')} / {s.get('early_losses_or_flat')}**",
        f"- Early win rate: **{s.get('early_win_rate')}**",
        f"- Early PnL: **{s.get('early_pnl_usd')}**",
        f"- Active quality blockers: **P0={len(s.get('active_p0_icaos') or [])}, P1={len(s.get('active_p1_icaos') or [])}, source={len(s.get('source_blocked_icaos') or [])}**",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "## Strategy Split",
        "",
        "| Strategy | Closed | Wins | Losses/flat | Win rate | PnL | Status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for strategy in EARLY_ENTRY_STRATEGIES:
        totals = strategy_totals.get(strategy) if isinstance(strategy_totals.get(strategy), Mapping) else {}
        status_row = strategy_statuses.get(strategy) if isinstance(strategy_statuses.get(strategy), Mapping) else {}
        lines.append(
            f"| `{strategy}` | {totals.get('closed_rows')} | {totals.get('wins')} | {totals.get('losses_or_flat')} | "
            f"{totals.get('win_rate')} | {totals.get('paper_pnl_usd')} | {status_row.get('status')} |"
        )
    lines.extend(
        [
            "",
            "## Checks",
            "",
            "| Check | Current | Threshold | Status | Note |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for row in rows(payload):
        lines.append(
            f"| {row.get('check')} | {row.get('current')} | {row.get('threshold')} | {row.get('status')} | {row.get('note')} |"
        )
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows_data: list[Mapping[str, Any]]) -> None:
    fieldnames = ["check", "current", "threshold", "status", "note", "money_allowed_by_this_report"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows_data:
            writer.writerow({name: row.get(name) for name in fieldnames})


def run_early_entry_control_board(
    *,
    watch_evidence_json: Path = WATCH_EVIDENCE_JSON,
    watch_evidence_md: Path = WATCH_EVIDENCE_MD,
    promotion_json: Path = PROMOTION_JSON,
    promotion_md: Path = PROMOTION_MD,
    paper_first_json: Path = PAPER_FIRST_JSON,
    gap_json: Path = GAP_JSON,
    temp_json: Path = TEMP_JSON,
    registry_json: Path = REGISTRY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    refresh_watch_evidence: bool = True,
    refresh_promotion_matrix: bool = True,
    refresh_paper_first: bool = True,
) -> dict[str, Any]:
    if refresh_watch_evidence:
        run_weather_core_watch_evidence_queue(output_json=watch_evidence_json, output_md=watch_evidence_md)
    if refresh_promotion_matrix:
        run_helicopter_promotion_matrix(evidence_json=watch_evidence_json, output_json=promotion_json, output_md=promotion_md)
    if refresh_paper_first:
        run_weather_core_paper_first_simulator(
            evidence_json=watch_evidence_json,
            promotion_json=promotion_json,
            output_json=paper_first_json,
        )
    payload = build_payload(
        paper_first_json=paper_first_json,
        gap_json=gap_json,
        temp_json=temp_json,
        registry_json=registry_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, rows(payload))
    return payload


def main() -> None:
    payload = run_early_entry_control_board()
    s = summary(payload)
    print(
        "early_entry_control_board "
        f"stage={s.get('stage')} verdict={s.get('early_entry_verdict')} "
        f"closed={s.get('early_closed_rows')} pnl={s.get('early_pnl_usd')}"
    )


if __name__ == "__main__":
    main()
