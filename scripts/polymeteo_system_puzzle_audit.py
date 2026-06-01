#!/usr/bin/env python3
"""Audit cross-report Polymeteo gaps that can make the system look smarter than it is.

Read-only. This report does not place orders, change live flags, or modify risk
limits. It checks whether the main puzzle pieces agree before the operator trusts
dispatcher output.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymeteo_system_puzzle_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "polymeteo_system_puzzle_audit.md"
LEGACY_ICAOS = {"KDEN", "EDDB", "LIRF", "OMDB", "VTBS"}
KEY_REPORTS = {
    "hub": "polymarket_connection_hub.json",
    "settlement": "polymarket_settlement_source_audit.json",
    "source": "source_response_integrity_audit.json",
    "passport": "city_passport_matrix.json",
    "upgrade": "city_upgrade_path.json",
    "live_pool": "live_pool_builder.json",
    "corridor": "thermal_core_upper_no_micro_live_corridor.json",
    "auto_bot": "polymeteo_2_0_auto_bot.json",
    "strategy_registry": "strategy_registry_status.json",
    "hard_source": "thermal_core_hard_source_drilldown.json",
}
SEVERITY_ORDER = {"info": 0, "warning": 1, "high": 2, "critical": 3}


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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed


def add_issue(
    issues: list[Dict[str, Any]],
    *,
    code: str,
    severity: str,
    detail: str,
    next_action: str,
    evidence: Optional[Mapping[str, Any]] = None,
) -> None:
    issues.append(
        {
            "code": code,
            "severity": severity,
            "detail": detail,
            "next_action": next_action,
            "evidence": dict(evidence or {}),
        }
    )


def legacy_hits(path: Path) -> list[str]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="ignore")
    return sorted(icao for icao in LEGACY_ICAOS if icao in text)


def backup_candidates(root: Path) -> list[str]:
    patterns = ("*.bak*", "._*", "*~")
    found: list[str] = []
    for pattern in patterns:
        for path in root.glob(pattern):
            if path.is_file():
                found.append(str(path.relative_to(root)))
        for path in (root / "scripts").glob(pattern):
            if path.is_file():
                found.append(str(path.relative_to(root)))
        for path in (root / "reports" / "analysis").glob(pattern):
            if path.is_file():
                found.append(str(path.relative_to(root)))
    return sorted(dict.fromkeys(found))


def active_city_counts(reports: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    hub_health = reports["hub"].get("health") if isinstance(reports["hub"].get("health"), Mapping) else {}
    return {
        "hub_quote_city_count": hub_health.get("quote_city_count"),
        "source_active_polymarket_cities": summary(reports["source"]).get("active_polymarket_cities"),
        "passport_active_market_cities": summary(reports["passport"]).get("active_market_cities"),
        "passport_cities": summary(reports["passport"]).get("cities"),
        "live_pool_active_market_cities": summary(reports["live_pool"]).get("active_market_cities"),
        "live_pool_cities": summary(reports["live_pool"]).get("cities"),
    }


def build_payload(
    *,
    analysis_dir: Path = ANALYSIS_DIR,
    repo_root: Path = BASE_DIR,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    reports = {key: read_json(analysis_dir / filename) for key, filename in KEY_REPORTS.items()}
    issues: list[Dict[str, Any]] = []

    missing_reports = [key for key, filename in KEY_REPORTS.items() if not (analysis_dir / filename).exists()]
    if missing_reports:
        add_issue(
            issues,
            code="missing_key_reports",
            severity="critical",
            detail=f"Missing reports: {', '.join(missing_reports)}",
            next_action="Run the full thermal runner chain before trusting dispatcher state.",
            evidence={"missing_reports": missing_reports},
        )

    counts = active_city_counts(reports)
    count_values = [int(value) for value in counts.values() if isinstance(value, int)]
    if count_values and len(set(count_values)) > 1:
        add_issue(
            issues,
            code="active_city_count_mismatch",
            severity="high",
            detail="Active-city counts disagree across hub/source/passport/live-pool reports.",
            next_action="Rebuild source_passport_backfill -> city_passport_matrix -> city_upgrade_path -> live_pool_builder.",
            evidence=counts,
        )

    for key, filename in KEY_REPORTS.items():
        hits = legacy_hits(analysis_dir / filename)
        if hits:
            add_issue(
                issues,
                code=f"legacy_city_leak:{key}",
                severity="high",
                detail=f"Legacy/inactive city codes found in {filename}: {', '.join(hits)}",
                next_action="Filter this report to active Polymarket source_backfill rows before downstream consumers read it.",
                evidence={"report": filename, "legacy_hits": hits},
            )

    hub = reports["hub"]
    hub_health = hub.get("health") if isinstance(hub.get("health"), Mapping) else {}
    if hub_health.get("status") != "ok":
        add_issue(
            issues,
            code="polymarket_hub_not_ok",
            severity="critical",
            detail=f"Polymarket hub status is {hub_health.get('status') or 'missing'}.",
            next_action="Refresh topology and quote hub before allowing any live/paper decision.",
            evidence=dict(hub_health),
        )
    topology_age = safe_float(hub_health.get("topology_age_sec"))
    if topology_age is not None and topology_age > 180:
        add_issue(
            issues,
            code="polymarket_topology_stale",
            severity="high",
            detail=f"Topology age is {topology_age:.1f}s.",
            next_action="Restart/repair polymarket_connection_refresh_loop.",
            evidence={"topology_age_sec": topology_age},
        )

    settlement = summary(reports["settlement"])
    if int(settlement.get("mismatches") or 0) or int(settlement.get("missing") or 0):
        add_issue(
            issues,
            code="settlement_source_not_clean",
            severity="critical",
            detail="Settlement source audit has mismatches or missing rows.",
            next_action="Block affected cities until Polymarket rule source and station mapping agree.",
            evidence=dict(settlement),
        )

    source = summary(reports["source"])
    runtime_age = safe_float(source.get("runtime_age_min"))
    if runtime_age is not None and runtime_age > 10:
        add_issue(
            issues,
            code="runtime_snapshot_stale",
            severity="critical",
            detail=f"Runtime snapshot age is {runtime_age:.1f} minutes.",
            next_action="Restart runner or repair runtime snapshot writer before trusting model state.",
            evidence=dict(source),
        )
    if int(source.get("actual_bucket_not_scanned") or 0):
        add_issue(
            issues,
            code="actual_bucket_scan_gap",
            severity="high",
            detail="Some active cities do not have actual bucket scanned.",
            next_action="Repair current actual-bucket scanner before promoting any candidate from those cities.",
            evidence=dict(source),
        )
    status_counts = source.get("status_counts") if isinstance(source.get("status_counts"), Mapping) else {}
    if int(status_counts.get("critical") or 0):
        hard_source = summary(reports["hard_source"])
        if hard_source.get("blocks_other_cities") is False:
            add_issue(
                issues,
                code="source_critical_rows_isolated",
                severity="warning",
                detail="Source response audit has critical rows, but hard-source drilldown isolates them.",
                next_action="Keep affected cities shadow-only; do not block clean cities because of isolated source repairs.",
                evidence={"source": dict(source), "hard_source": dict(hard_source)},
            )
        else:
            add_issue(
                issues,
                code="source_critical_rows",
                severity="critical",
                detail="Source response audit reports critical rows.",
                next_action="Treat all affected rows as watch-only until source audit returns warning/ok.",
                evidence=dict(source),
            )

    live_pool = summary(reports["live_pool"])
    corridor_status = str(reports["corridor"].get("status") or "")
    auto_live_allowed = int(live_pool.get("auto_live_allowed") or 0)
    if auto_live_allowed and corridor_status != "ready_live":
        add_issue(
            issues,
            code="live_pool_corridor_state_mismatch",
            severity="high",
            detail=f"Live pool has {auto_live_allowed} auto-live row(s), but corridor status is {corridor_status or 'missing'}.",
            next_action="Keep auto-bot blocked; align corridor readiness wording and allowed_rows before trading.",
            evidence={"live_pool": dict(live_pool), "corridor_status": corridor_status},
        )

    strategy = summary(reports["strategy_registry"])
    if int(strategy.get("live_ready") or 0) == 0:
        rehearsal_count = int(strategy.get("paper_live_rehearsal") or 0)
        rehearsal_pairs = int(strategy.get("paper_live_rehearsal_pairs") or 0)
        if rehearsal_count or rehearsal_pairs:
            add_issue(
                issues,
                code="no_live_ready_strategy_yet",
                severity="info",
                detail=(
                    "Strategy registry has zero live_ready strategies, but "
                    f"{rehearsal_count} strategy lane(s) / {rehearsal_pairs} pair(s) are in paper_live_rehearsal."
                ),
                next_action="Keep collecting forward closeout; do not promote rehearsal lanes to money automatically.",
                evidence=dict(strategy),
            )
        else:
            add_issue(
                issues,
                code="no_live_ready_strategy",
                severity="warning",
                detail="Strategy registry has zero live_ready strategies.",
                next_action="Promote only after closeout evidence, source truth, bucket-shape guard, and quote bridge are clean.",
                evidence=dict(strategy),
            )

    auto_bot = summary(reports["auto_bot"])
    inactive_filtered = int(auto_bot.get("inactive_market_rows_filtered") or 0)
    if inactive_filtered:
        add_issue(
            issues,
            code="inactive_rows_filtered_before_auto_bot",
            severity="info",
            detail=f"Auto-bot filtered {inactive_filtered} inactive/legacy rows before selection.",
            next_action="Monitor; this is healthy if legacy_hits stay zero in the report body.",
            evidence=dict(auto_bot),
        )

    backups = backup_candidates(repo_root)
    if backups:
        add_issue(
            issues,
            code="backup_cleanup_candidates",
            severity="warning",
            detail=f"Found {len(backups)} backup/sidecar files that can confuse tree audits.",
            next_action="Archive after operator confirmation; do not delete .env backups blindly.",
            evidence={"sample": backups[:20], "count": len(backups)},
        )

    issues.sort(key=lambda row: (-SEVERITY_ORDER.get(str(row.get("severity")), 0), str(row.get("code"))))
    counts_by_severity = Counter(str(row.get("severity")) for row in issues)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "polymeteo_system_puzzle_audit",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "summary": {
            "issues": len(issues),
            "by_severity": dict(counts_by_severity),
            "highest_severity": issues[0]["severity"] if issues else "ok",
            "active_city_counts": counts,
        },
        "issues": issues,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo System Puzzle Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Issues: **{summary.get('issues')}**",
        f"- By severity: `{summary.get('by_severity')}`",
        f"- Highest severity: **{summary.get('highest_severity')}**",
        f"- Active city counts: `{summary.get('active_city_counts')}`",
        "",
        "| Severity | Code | Detail | Next action |",
        "| --- | --- | --- | --- |",
    ]
    for row in payload.get("issues") or []:
        lines.append(
            f"| {row.get('severity')} | `{row.get('code')}` | "
            f"{row.get('detail')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_audit(*, output_json: Path = OUTPUT_JSON, output_md: Path = OUTPUT_MD) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_audit()
    summary_value = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    print(
        "polymeteo_system_puzzle_audit "
        f"issues={summary_value.get('issues')} "
        f"severity={summary_value.get('highest_severity')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
