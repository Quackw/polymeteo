#!/usr/bin/env python3
"""Release-31 readiness audit for the controlled Polymeteo trading contour.

Read-only. This report does not place orders, enable live flags, or change
risk limits. It turns the main server reports into one operator verdict:
what is healthy, what blocks real money, and what to fix next.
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
OUTPUT_JSON = ANALYSIS_DIR / "release_31_readiness_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "release_31_readiness_audit.md"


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed


def add_blocker(blockers: list[dict[str, Any]], code: str, detail: str, action: str, severity: str = "warning") -> None:
    blockers.append({"code": code, "severity": severity, "detail": detail, "next_action": action})


def build_payload(*, analysis_dir: Path = ANALYSIS_DIR, generated_at_utc: str | None = None) -> dict[str, Any]:
    hub = read_json(analysis_dir / "polymarket_connection_hub.json")
    settlement = read_json(analysis_dir / "polymarket_settlement_source_audit.json")
    source = read_json(analysis_dir / "source_response_integrity_audit.json")
    passport = read_json(analysis_dir / "city_passport_matrix.json")
    live_pool = read_json(analysis_dir / "live_pool_builder.json")
    auto_bot = read_json(analysis_dir / "polymeteo_2_0_auto_bot.json")
    upper = read_json(analysis_dir / "thermal_core_upper_no_micro_live_corridor.json")
    bucket_v2 = read_json(analysis_dir / "thermal_core_bucket_flip_v2_quote_path_audit.json")
    bucket_score = read_json(analysis_dir / "thermal_core_bucket_flip_strategy_scoreboard.json")
    registry = read_json(analysis_dir / "strategy_registry_status.json")
    blocker_audit = read_json(analysis_dir / "thermal_core_trade_blocker_action_audit.json")
    puzzle = read_json(analysis_dir / "polymeteo_system_puzzle_audit.json")
    hard_source = read_json(analysis_dir / "thermal_core_hard_source_drilldown.json")

    hub_health = hub.get("health") if isinstance(hub.get("health"), Mapping) else {}
    settlement_summary = summary(settlement)
    source_summary = summary(source)
    passport_summary = summary(passport)
    live_pool_summary = summary(live_pool)
    auto_summary = summary(auto_bot)
    upper_summary = summary(upper)
    bucket_summary = summary(bucket_v2)
    bucket_score_summary = summary(bucket_score)
    registry_summary = summary(registry)
    blocker_summary = summary(blocker_audit)
    puzzle_summary = summary(puzzle)
    hard_source_summary = summary(hard_source)

    blockers: list[dict[str, Any]] = []
    if hub_health.get("status") != "ok":
        add_blocker(blockers, "hub_not_ok", "Polymarket hub is not ok.", "Refresh/repair topology and quote hub.", "critical")
    if safe_float(hub_health.get("topology_age_sec"), 9999) > 180:
        add_blocker(blockers, "hub_stale", "Polymarket topology is stale.", "Restart hub loop before trusting prices.", "critical")
    settlement_rows = int(settlement_summary.get("rows") or 0)
    settlement_missing = int(settlement_summary.get("event_missing") or settlement_summary.get("missing") or 0)
    if (
        settlement_rows <= 0
        or settlement_missing
        or int(settlement_summary.get("mismatches") or 0)
        or int(settlement_summary.get("needs_manual_review") or 0)
    ):
        add_blocker(blockers, "settlement_not_clean", "Settlement/source audit is not clean.", "Block affected cities until rule source matches station.", "critical")
    if int(source_summary.get("actual_bucket_not_scanned") or 0):
        add_blocker(blockers, "actual_bucket_scan_gap", "Some active cities miss actual-bucket scans.", "Repair actual bucket scanner before promotion.", "high")
    status_counts = source_summary.get("status_counts") if isinstance(source_summary.get("status_counts"), Mapping) else {}
    if int(status_counts.get("critical") or 0) and hard_source_summary.get("blocks_other_cities") is False:
        add_blocker(
            blockers,
            "source_critical_isolated",
            "Some cities are source-critical, but hard-source drilldown says they do not block other cities.",
            "Keep those cities shadow-only; do not block the whole controlled-live contour.",
        )
    elif int(status_counts.get("critical") or 0):
        add_blocker(blockers, "source_critical", "Source audit has critical rows.", "Keep affected cities watch-only.", "critical")
    if int(live_pool_summary.get("auto_live_allowed") or 0) == 0:
        add_blocker(
            blockers,
            "no_auto_live_allowed",
            "No current city+strategy row is allowed for auto-live.",
            "Keep runner active; fix technical blockers and wait for a clean Upper NO window.",
        )
    if str(upper.get("status") or "") != "ready_live":
        add_blocker(
            blockers,
            "upper_no_not_ready_live",
            f"Upper NO corridor status is {upper.get('status') or 'missing'}.",
            "Do not force trade; inspect price/source/time/model blockers.",
        )
    if int(registry_summary.get("live_ready") or 0) == 0:
        rehearsal_lanes = int(registry_summary.get("paper_live_rehearsal") or 0)
        rehearsal_pairs = int(registry_summary.get("paper_live_rehearsal_pairs") or 0)
        if rehearsal_lanes or rehearsal_pairs:
            add_blocker(
                blockers,
                "no_live_ready_strategy_yet",
                (
                    "Strategy registry has zero live-ready strategies, but "
                    f"{rehearsal_lanes} lane(s) / {rehearsal_pairs} pair(s) are in paper-live rehearsal."
                ),
                "Keep rehearsal running and collect forward closeout before money promotion.",
                "info",
            )
        else:
            add_blocker(
                blockers,
                "no_live_ready_strategy_registry",
                "Strategy registry has zero live-ready strategies.",
                "Promote only after closeout evidence and live gates agree.",
            )

    by_issue = blocker_summary.get("by_issue") if isinstance(blocker_summary.get("by_issue"), Mapping) else {}
    by_action_lane = blocker_summary.get("by_action_lane") if isinstance(blocker_summary.get("by_action_lane"), Mapping) else {}
    upper_rows = [row for row in rows(upper) if str(row.get("corridor_gate") or "") == "blocked"]
    upper_blockers = Counter()
    for row in upper_rows:
        for item in row.get("blockers") or row.get("blocker_reasons") or []:
            upper_blockers[str(item).split(":", 1)[0]] += 1

    readiness = "controlled_live_blocked"
    if not blockers:
        readiness = "controlled_live_ready"
    elif all(item["severity"] in {"info", "warning"} for item in blockers) and int(live_pool_summary.get("shadow_only") or 0) > 0:
        readiness = "server_ready_waiting_for_clean_trade"

    next_actions = [
        "Keep server runner and Polymarket hub active.",
        "Do not broaden live/risk until a row reaches ready_live through gates.",
        "Fix fix_technical blockers first: token/quote/source freshness.",
        "Keep collecting Bucket Flip v2 shadow/paper evidence before real money.",
    ]
    if int(bucket_summary.get("rows") or 0):
        next_actions.append("Review Bucket Flip v2 shadow candidates, but keep them out of real-money until exit proof improves.")
    if int(upper_summary.get("allowed_rows") or 0) == 0:
        next_actions.append("For Upper NO, wait for price <= cap plus clean source/time/model/bucket-shape gate.")

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "release_31_readiness_audit",
        "read_only": True,
        "readiness": readiness,
        "summary": {
            "readiness": readiness,
            "blockers": len(blockers),
            "critical_blockers": sum(1 for item in blockers if item["severity"] == "critical"),
            "hub_status": hub_health.get("status"),
            "hub_quote_city_count": hub_health.get("quote_city_count"),
            "hub_quote_rows": hub_health.get("quote_rows"),
            "hub_topology_age_sec": hub_health.get("topology_age_sec"),
            "settlement_mismatches": settlement_summary.get("mismatches"),
            "active_market_cities": passport_summary.get("active_market_cities"),
            "city_ratings": passport_summary.get("by_rating"),
            "auto_live_allowed": live_pool_summary.get("auto_live_allowed"),
            "shadow_only": live_pool_summary.get("shadow_only"),
            "watch_only": live_pool_summary.get("watch_only"),
            "auto_bot_live_orders": auto_summary.get("live_orders"),
            "auto_bot_selected": auto_summary.get("selected"),
            "upper_no_status": upper.get("status"),
            "upper_no_allowed_rows": upper_summary.get("allowed_rows"),
            "upper_no_blocked_rows": upper_summary.get("blocked_rows"),
            "bucket_flip_v2_rows": bucket_summary.get("rows"),
            "bucket_flip_v2_shadow": bucket_summary.get("shadow_candidates"),
            "bucket_flip_v2_soft_pre": bucket_summary.get("soft_pre_signals"),
            "bucket_flip_scoreboard_pnl": bucket_score_summary.get("paper_pnl_usd"),
            "strategy_registry_live_ready": registry_summary.get("live_ready"),
            "strategy_registry_paper_live_rehearsal": registry_summary.get("paper_live_rehearsal"),
            "strategy_registry_paper_live_rehearsal_pairs": registry_summary.get("paper_live_rehearsal_pairs"),
            "trade_blocker_by_issue": dict(by_issue),
            "trade_blocker_by_action_lane": dict(by_action_lane),
            "puzzle_highest_severity": puzzle_summary.get("highest_severity"),
            "hard_source_city_count": hard_source_summary.get("hard_source_city_count"),
            "hard_source_blocks_other_cities": hard_source_summary.get("blocks_other_cities"),
        },
        "blockers": blockers,
        "upper_no_blocker_counts": dict(upper_blockers),
        "next_actions": next_actions,
        "source_paths": {
            "polymarket_connection_hub": str(analysis_dir / "polymarket_connection_hub.json"),
            "live_pool_builder": str(analysis_dir / "live_pool_builder.json"),
            "upper_no_corridor": str(analysis_dir / "thermal_core_upper_no_micro_live_corridor.json"),
            "bucket_flip_v2": str(analysis_dir / "thermal_core_bucket_flip_v2_quote_path_audit.json"),
            "trade_blocker_action_audit": str(analysis_dir / "thermal_core_trade_blocker_action_audit.json"),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Release 31 Readiness Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Verdict",
        "",
        f"- Readiness: **{payload.get('readiness')}**",
        f"- Blockers: **{s.get('blockers')}** / critical **{s.get('critical_blockers')}**",
        f"- Hub: **{s.get('hub_status')}**, cities **{s.get('hub_quote_city_count')}**, quote rows **{s.get('hub_quote_rows')}**, age **{s.get('hub_topology_age_sec')}s**",
        f"- Settlement mismatches: **{s.get('settlement_mismatches')}**",
        f"- Active cities: **{s.get('active_market_cities')}**, ratings `{s.get('city_ratings')}`",
        f"- Live pool: auto **{s.get('auto_live_allowed')}**, shadow **{s.get('shadow_only')}**, watch **{s.get('watch_only')}**",
        f"- Upper NO: **{s.get('upper_no_status')}**, allowed **{s.get('upper_no_allowed_rows')}**, blocked **{s.get('upper_no_blocked_rows')}**",
        f"- Bucket Flip v2: rows **{s.get('bucket_flip_v2_rows')}**, shadow `{s.get('bucket_flip_v2_shadow')}`, soft `{s.get('bucket_flip_v2_soft_pre')}`",
        "",
        "## Blockers",
        "",
        "| Severity | Code | Detail | Next action |",
        "|---|---|---|---|",
    ]
    for item in payload.get("blockers") or []:
        lines.append(f"| {item.get('severity')} | `{item.get('code')}` | {item.get('detail')} | {item.get('next_action')} |")
    lines.extend(["", "## Next Actions", ""])
    for item in payload.get("next_actions") or []:
        lines.append(f"- {item}")
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_release_31_readiness_audit(
    *,
    analysis_dir: Path = ANALYSIS_DIR,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(analysis_dir=analysis_dir)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_release_31_readiness_audit()
    s = payload.get("summary") or {}
    print(
        "release_31_readiness_audit "
        f"readiness={payload.get('readiness')} "
        f"blockers={s.get('blockers')} "
        f"auto_live={s.get('auto_live_allowed')} "
        f"upper_no={s.get('upper_no_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
