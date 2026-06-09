#!/usr/bin/env python3
"""Control board for exploratory soft-supported weather-brain paper rows.

This board tracks the relaxed paper-only lane separately from the strict
money-lane. Its job is to answer one question:

Are soft-supported rows showing enough settled-truth quality to deserve a
future review for promotion back toward the strict lane?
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

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_soft_support_control_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_soft_support_control_board.csv"

SOFT_PERMISSION = "paper_sim_weather_supported_soft"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}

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


def source_hard_repair_icaos(payload: Mapping[str, Any]) -> set[str]:
    out = {
        str(item).strip().upper()
        for item in ((payload.get("summary") or {}).get("hard_source_repair_icaos") or [])
        if str(item).strip()
    }
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao and row.get("source_hard_repair_required"):
            out.add(icao)
    return out


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def stage_name(closed_rows: int) -> str:
    if closed_rows < VALIDATION_MIN_CLOSED:
        return "collecting_soft_support_closes"
    if closed_rows < EDGE_MIN_CLOSED:
        return "soft_validation_window"
    if closed_rows < PROMOTION_MIN_CLOSED:
        return "soft_edge_window"
    return "soft_promotion_window"


def threshold_unlocks(closed_rows: int) -> dict[str, int]:
    return {
        "rows_to_10": max(0, VALIDATION_MIN_CLOSED - closed_rows),
        "rows_to_25": max(0, EDGE_MIN_CLOSED - closed_rows),
        "rows_to_40": max(0, PROMOTION_MIN_CLOSED - closed_rows),
    }


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "read_only": True,
    }


def soft_class(row: Mapping[str, Any]) -> str:
    reason = str(row.get("paper_soft_reason") or "").strip()
    if reason:
        return reason
    gate = str(row.get("weather_brain_gate") or "").strip()
    strategy = str(row.get("strategy") or "").strip()
    timing = str(row.get("paper_timing_label") or "").strip()
    return "|".join(part for part in [gate, strategy, timing] if part) or "unknown_soft_class"


def soft_class_rows(soft_rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    class_names = sorted({soft_class(row) for row in soft_rows})
    out: list[dict[str, Any]] = []
    for class_name in class_names:
        class_all = [row for row in soft_rows if soft_class(row) == class_name]
        closed = [row for row in class_all if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
        wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
        losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
        pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
        win_rate = ratio(wins, len(closed))
        by_icao = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
        top_icao, top_icao_count, top_icao_share = counter_share(by_icao, len(closed))
        distinct_icaos = sorted(by_icao)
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
            and len(distinct_icaos) >= MIN_EDGE_DISTINCT_ICAOS
        )
        promotion_ok = (
            len(closed) >= PROMOTION_MIN_CLOSED
            and pnl > 0
            and (win_rate or 0.0) >= MIN_WIN_RATE
            and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
            and len(distinct_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
        )
        if len(closed) < VALIDATION_MIN_CLOSED:
            decision = "collect_more_before_class_judgment"
            next_action = "keep class soft-only until at least 10 closed rows"
        elif len(closed) < EDGE_MIN_CLOSED:
            decision = "class_validation_pass_observe_to_25" if validation_ok else "class_validation_fail_keep_soft_only"
            next_action = "keep class soft-only; collect toward 25 before strict-review discussion"
        elif len(closed) < PROMOTION_MIN_CLOSED:
            decision = "class_edge_pass_observe_to_40" if edge_ok else "class_edge_fail_keep_soft_only"
            next_action = "keep class soft-only; collect toward 40 before promotion review"
        else:
            decision = "strict_review_candidate_only" if promotion_ok else "class_promotion_fail_keep_soft_only"
            next_action = (
                "review this class for strict-review only; do not promote to TG/live"
                if promotion_ok
                else "keep this class soft-only; it failed promotion durability gates"
            )
        out.append(
            {
                "soft_class": class_name,
                "soft_rows": len(class_all),
                "closed_rows": len(closed),
                "wins": wins,
                "losses": losses,
                "win_rate": win_rate,
                "pnl_usd": pnl,
                "distinct_icaos": distinct_icaos,
                "top_icao": top_icao,
                "top_icao_count": top_icao_count,
                "top_icao_share": top_icao_share,
                **threshold_unlocks(len(closed)),
                "decision": decision,
                "promotion_target": "strict_review_only",
                "promotion_not_tg_live": True,
                "next_action": next_action,
                "read_only": True,
            }
        )
    return out


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_json)
    return build_payload_from_inputs(
        paper_payload=paper_payload,
        source_payload=read_json(source_drilldown_json),
        paper_json=paper_json,
        source_drilldown_json=source_drilldown_json,
        generated_at_utc=generated_at_utc,
    )


def build_payload_from_inputs(
    *,
    paper_payload: Mapping[str, Any],
    source_payload: Mapping[str, Any],
    paper_json: Path,
    source_drilldown_json: Path,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    raw_soft_rows = [row for row in rows(paper_payload) if str(row.get("paper_permission") or "") == SOFT_PERMISSION]
    hard_source_icaos = source_hard_repair_icaos(source_payload)
    quarantined_source_rows = [
        row for row in raw_soft_rows if str(row.get("icao") or "").strip().upper() in hard_source_icaos
    ]
    soft_rows = [
        row for row in raw_soft_rows if str(row.get("icao") or "").strip().upper() not in hard_source_icaos
    ]
    closed = [row for row in soft_rows if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
    pending = [row for row in soft_rows if str(row.get("paper_outcome") or "") == "paper_pending_truth"]

    wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    win_rate = ratio(wins, len(closed))

    by_icao = Counter(str(row.get("icao") or "").upper() for row in closed if str(row.get("icao") or "").strip())
    by_strategy_all = Counter(str(row.get("strategy") or "").strip() for row in soft_rows if str(row.get("strategy") or "").strip())
    by_strategy_closed = Counter(str(row.get("strategy") or "").strip() for row in closed if str(row.get("strategy") or "").strip())
    by_soft_class_all = Counter(soft_class(row) for row in soft_rows)
    by_soft_class_closed = Counter(soft_class(row) for row in closed)
    top_icao, top_icao_count, top_icao_share = counter_share(by_icao, len(closed))
    distinct_closed_icaos = sorted(by_icao)

    stage = stage_name(len(closed))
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
    )
    promotion_ok = (
        len(closed) >= PROMOTION_MIN_CLOSED
        and pnl > 0
        and (win_rate or 0.0) >= MIN_WIN_RATE
        and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
        and len(distinct_closed_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
    )

    if len(closed) < VALIDATION_MIN_CLOSED:
        verdict = "wait_more_soft_support_closes"
        next_action = "collect first validation sample of soft-supported closed paper trades"
    elif len(closed) < EDGE_MIN_CLOSED:
        verdict = "soft_lane_promising" if validation_ok else "soft_lane_weak"
        next_action = (
            "keep observing soft lane; do not merge into strict lane yet"
            if validation_ok
            else "soft lane is not yet convincing; keep it exploratory only"
        )
    elif len(closed) < PROMOTION_MIN_CLOSED:
        verdict = "soft_lane_edge_pass_so_far" if edge_ok else "soft_lane_edge_weak"
        next_action = (
            "hold soft lane steady and accumulate toward 40-row strict-review gate"
            if edge_ok
            else "keep soft lane separate; edge window is not durable enough"
        )
    else:
        verdict = "soft_lane_candidate_for_strict_review" if promotion_ok else "soft_lane_not_ready_for_strict_review"
        next_action = (
            "review which soft class can safely be promoted toward strict-review only"
            if promotion_ok
            else "keep soft lane separate; settled truth is not durable enough"
        )

    control_rows = [
        check_row(
            check="soft_supported_closed_rows",
            current=len(closed),
            threshold=f"validation={VALIDATION_MIN_CLOSED}, edge={EDGE_MIN_CLOSED}, promotion={PROMOTION_MIN_CLOSED}",
            status="pass" if len(closed) >= PROMOTION_MIN_CLOSED else "track" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="This lane is exploratory only; it measures whether relaxed paper candidates deserve future promotion review.",
        ),
        check_row(
            check="soft_supported_pnl_positive",
            current=pnl,
            threshold="> 0",
            status="pass" if pnl > 0 and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="Positive settled-truth PnL is the first sign that relaxed support might be useful.",
        ),
        check_row(
            check="soft_supported_win_rate",
            current=win_rate,
            threshold=f">= {MIN_WIN_RATE:.2f}",
            status="pass" if (win_rate or 0.0) >= MIN_WIN_RATE and len(closed) >= VALIDATION_MIN_CLOSED else "fail" if len(closed) >= VALIDATION_MIN_CLOSED else "wait",
            note="We want soft support to clear at least the same basic hit-rate bar before taking it seriously.",
        ),
        check_row(
            check="soft_top_icao_concentration",
            current={"icao": top_icao, "closed_rows": top_icao_count, "share": top_icao_share},
            threshold=f"validation<={MAX_VALIDATION_TOP_ICAO_SHARE:.2f}, edge<={MAX_EDGE_TOP_ICAO_SHARE:.2f}, promotion<={MAX_PROMOTION_TOP_ICAO_SHARE:.2f}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_PROMOTION_TOP_ICAO_SHARE
                else "pass"
                if len(closed) >= EDGE_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_EDGE_TOP_ICAO_SHARE
                else "pass"
                if len(closed) >= VALIDATION_MIN_CLOSED and (top_icao_share or 0.0) <= MAX_VALIDATION_TOP_ICAO_SHARE
                else "fail"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="If one city carries the whole result, the relaxed lane is still too fragile to trust.",
        ),
        check_row(
            check="soft_distinct_closed_icaos",
            current=len(distinct_closed_icaos),
            threshold=f"edge>={MIN_EDGE_DISTINCT_ICAOS}, promotion>={MIN_PROMOTION_DISTINCT_ICAOS}",
            status=(
                "pass"
                if len(closed) >= PROMOTION_MIN_CLOSED and len(distinct_closed_icaos) >= MIN_PROMOTION_DISTINCT_ICAOS
                else "pass"
                if len(closed) >= EDGE_MIN_CLOSED and len(distinct_closed_icaos) >= MIN_EDGE_DISTINCT_ICAOS
                else "track"
                if len(closed) >= VALIDATION_MIN_CLOSED
                else "wait"
            ),
            note="Soft support cannot move toward strict-review if one narrow city cluster explains the result.",
        ),
    ]
    class_rows = soft_class_rows(soft_rows)
    by_soft_class_decision = Counter(str(row.get("decision") or "") for row in class_rows if row.get("decision"))

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_soft_support_control_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "summary": {
            "stage": stage,
            "soft_support_verdict": verdict,
            "next_action": next_action,
            "soft_supported_rows_raw": len(raw_soft_rows),
            "soft_supported_rows": len(soft_rows),
            "source_quarantined_soft_rows": len(quarantined_source_rows),
            "source_quarantined_soft_icaos": sorted(
                {
                    str(row.get("icao") or "").strip().upper()
                    for row in quarantined_source_rows
                    if str(row.get("icao") or "").strip()
                }
            ),
            "soft_supported_closed_rows": len(closed),
            "soft_supported_pending_truth_rows": len(pending),
            "soft_supported_wins": wins,
            "soft_supported_losses": losses,
            "soft_supported_win_rate": win_rate,
            "soft_supported_pnl_usd": pnl,
            "soft_closed_rows": len(closed),
            "soft_pending_truth_rows": len(pending),
            "soft_wins": wins,
            "soft_losses": losses,
            "soft_win_rate": win_rate,
            "soft_pnl_usd": pnl,
            "soft_supported_by_strategy": dict(by_strategy_all),
            "soft_closed_by_strategy": dict(by_strategy_closed),
            "soft_supported_by_class": dict(by_soft_class_all),
            "soft_closed_by_class": dict(by_soft_class_closed),
            "by_soft_class_decision": dict(by_soft_class_decision),
            "soft_closed_icaos": sorted(by_icao),
            "distinct_closed_icaos": distinct_closed_icaos,
            "top_icao": top_icao,
            "top_icao_share": top_icao_share,
            **threshold_unlocks(len(closed)),
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
            "soft_class_next_unlocks": [
                {
                    "soft_class": str(row.get("soft_class") or ""),
                    "closed_rows": row.get("closed_rows"),
                    "rows_to_10": row.get("rows_to_10"),
                    "rows_to_25": row.get("rows_to_25"),
                    "rows_to_40": row.get("rows_to_40"),
                    "decision": row.get("decision"),
                    "promotion_target": row.get("promotion_target"),
                    "promotion_not_tg_live": row.get("promotion_not_tg_live"),
                }
                for row in class_rows
            ],
        },
        "rows": control_rows,
        "soft_classes": class_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "source_drilldown_json": str(source_drilldown_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Soft Support Control Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only exploratory control board**. This does not enable live or change strict money-lane policy.",
        "",
        f"- Stage: **{s.get('stage')}**",
        f"- Verdict: **{s.get('soft_support_verdict')}**",
        f"- Next action: **{s.get('next_action')}**",
        f"- Soft-supported rows raw/eligible: **{s.get('soft_supported_rows_raw')} / {s.get('soft_supported_rows')}**",
        f"- Source-quarantined soft rows: **{s.get('source_quarantined_soft_rows')}** `{s.get('source_quarantined_soft_icaos')}`",
        f"- Soft-supported rows: **{s.get('soft_supported_rows')}**",
        f"- Soft-supported closed rows: **{s.get('soft_supported_closed_rows')}**",
        f"- Soft-supported pending truth rows: **{s.get('soft_supported_pending_truth_rows')}**",
        f"- Soft-supported PnL: **{s.get('soft_supported_pnl_usd')}**",
        f"- Soft-supported win rate: **{s.get('soft_supported_win_rate')}**",
        f"- Rows to validation/edge/promotion: **{s.get('rows_to_10')} / {s.get('rows_to_25')} / {s.get('rows_to_40')}**",
        f"- By strategy: `{s.get('soft_supported_by_strategy')}`",
        f"- By soft class: `{s.get('soft_supported_by_class')}`",
        f"- Promotion target: **{s.get('promotion_target')}**",
        f"- Promotion not TG/live: **{s.get('promotion_not_tg_live')}**",
        "",
        "| Check | Current | Threshold | Status | Note |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {check} | `{current}` | `{threshold}` | `{status}` | {note} |".format(
                check=row.get("check"),
                current=row.get("current"),
                threshold=row.get("threshold"),
                status=row.get("status"),
                note=row.get("note"),
            )
        )
    lines.extend(
        [
            "",
            "## Soft Classes",
            "",
            "| Class | Rows | Closed | To 10 | To 25 | To 40 | Win Rate | PnL | Decision | Target |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in payload.get("soft_classes") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {klass} | {rows} | {closed} | {to10} | {to25} | {to40} | {win_rate} | {pnl} | {decision} | {target} |".format(
                klass=row.get("soft_class"),
                rows=row.get("soft_rows"),
                closed=row.get("closed_rows"),
                to10=row.get("rows_to_10"),
                to25=row.get("rows_to_25"),
                to40=row.get("rows_to_40"),
                win_rate=row.get("win_rate"),
                pnl=row.get("pnl_usd"),
                decision=row.get("decision"),
                target=row.get("promotion_target"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["check", "current", "threshold", "status", "note"]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_brain_soft_support_control_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_soft_support_control_board()
    summary = payload["summary"]
    print(
        "weather_brain_soft_support_control_board "
        f"stage={summary['stage']} verdict={summary['soft_support_verdict']} "
        f"closed={summary['soft_supported_closed_rows']} pnl={summary['soft_supported_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
