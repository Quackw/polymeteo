#!/usr/bin/env python3
"""Keep the read-only Polymarket topology and hub cache fresh.

This loop refreshes discovery/cache reports and the read-only Bucket Flip paper
evidence chain:
polymarket_weather_topology_watchdog -> polymarket_connection_hub -> quote enrichment
-> bucket flip -> C/B group review.
It never places orders and never enables live trading flags.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymarket_connection_hub import run_polymarket_connection_hub  # noqa: E402
from scripts.polymarket_quote_history_recorder import run_polymarket_quote_history_recorder  # noqa: E402
from scripts.polymarket_connection_booster_audit import run_polymarket_connection_booster_audit  # noqa: E402
from scripts.polymarket_settlement_source_audit import run_polymarket_settlement_source_audit  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog  # noqa: E402
from scripts.thermal_core_bucket_flip_exit_monitor import run_thermal_core_bucket_flip_exit_monitor  # noqa: E402
from scripts.thermal_core_bucket_flip_missed_opportunity_audit import run_thermal_core_bucket_flip_missed_opportunity_audit  # noqa: E402
from scripts.thermal_core_bucket_flip_strategy_simulator import run_thermal_core_bucket_flip_strategy_simulator  # noqa: E402
from scripts.thermal_core_bucket_flip_v2_quote_path_audit import run_thermal_core_bucket_flip_v2_quote_path_audit  # noqa: E402
from scripts.thermal_core_bucket_flip_watch import run_thermal_core_bucket_flip_watch  # noqa: E402
from scripts.thermal_core_city_group_review import run_thermal_core_city_group_review  # noqa: E402
from scripts.thermal_core_missed_repricing_journal import run_thermal_core_missed_repricing_journal  # noqa: E402
from scripts.thermal_core_quote_enricher import run_thermal_core_quote_enricher  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_connection_refresh_loop.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_connection_refresh_loop.md"
LOG_PATH = BASE_DIR / "logs" / "polymarket_connection_refresh_loop.log"
LOCK_PATH = BASE_DIR / "runtime" / "polymarket_connection_refresh_loop.lock"

DEFAULT_INTERVAL_SEC = 120


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_log(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(message.rstrip() + "\n")


def render_markdown(payload: Mapping[str, Any]) -> str:
    health = payload.get("hub_health") if isinstance(payload.get("hub_health"), Mapping) else {}
    topology_summary = payload.get("topology_summary") if isinstance(payload.get("topology_summary"), Mapping) else {}
    lines = [
        "# Polymarket Connection Refresh Loop",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only topology -> hub -> quote enrichment -> bucket flip -> city review refresh**. No orders, no live flags.",
        "",
        "## Latest Cycle",
        "",
        f"- Status: **{payload.get('status')}**",
        f"- Topology status: **{payload.get('topology_status')}**",
        f"- Hub status: **{health.get('status')}**",
        f"- Hub issues: `{health.get('issues')}`",
        f"- Quote rows: **{health.get('quote_rows')}**",
        f"- Quote history status: **{payload.get('quote_history_status')}**",
        f"- Quote history rows appended: **{(payload.get('quote_history_summary') or {}).get('new_rows_appended') if isinstance(payload.get('quote_history_summary'), Mapping) else None}**",
        f"- Open child markets: **{health.get('open_child_markets')}**",
        f"- Topology age sec: **{health.get('topology_age_sec')}**",
        f"- Last-good cache used: **{health.get('last_good_cache_used', False)}**",
        f"- Quote Enricher status: **{payload.get('quote_enricher_status')}**",
        f"- Booster Audit status: **{payload.get('booster_audit_status')}**",
        f"- Settlement source audit status: **{payload.get('settlement_source_audit_status')}**",
        f"- Settlement source mismatches: **{(payload.get('settlement_source_audit_summary') or {}).get('mismatches') if isinstance(payload.get('settlement_source_audit_summary'), Mapping) else None}**",
        f"- Booster trust: **{(payload.get('booster_audit_summary') or {}).get('trust_level') if isinstance(payload.get('booster_audit_summary'), Mapping) else None}**",
        f"- Bucket Flip status: **{payload.get('bucket_flip_status')}**",
        f"- Bucket Flip v2 quote-path rows: **{(payload.get('bucket_flip_v2_summary') or {}).get('rows') if isinstance(payload.get('bucket_flip_v2_summary'), Mapping) else None}**",
        f"- Missed repricing rows: **{(payload.get('missed_repricing_summary') or {}).get('journal_rows') if isinstance(payload.get('missed_repricing_summary'), Mapping) else None}**",
        f"- Missed repricing paper triggers: **{(payload.get('missed_repricing_summary') or {}).get('paper_triggers_total') if isinstance(payload.get('missed_repricing_summary'), Mapping) else None}**",
        f"- City Group Review status: **{payload.get('city_group_review_status')}**",
        f"- Listing discovery failed: **{topology_summary.get('listing_discovery_failed')}**",
        f"- Visible page status: **{topology_summary.get('visible_page_status')}**",
    ]
    return "\n".join(lines).rstrip() + "\n"


def safe_summary(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, Mapping):
        return {}
    summary = payload.get("summary")
    return dict(summary) if isinstance(summary, Mapping) else {}


def settlement_audit_health(summary: Mapping[str, Any]) -> str:
    """Do not report a transport-successful but empty audit as green."""
    rows = int(summary.get("rows") or 0)
    coverage = str(summary.get("source_contract_coverage_status") or "")
    if coverage:
        if rows <= 0 or coverage == "NO_EVIDENCE":
            return "degraded_empty"
        if coverage != "PROVEN":
            return "degraded_incomplete"
        if int(summary.get("settlement_identity_mismatches") or 0):
            return "degraded_identity_mismatch"
        if int(summary.get("settlement_identity_unproven") or 0):
            return "degraded_identity_unproven"
        return "ok"
    missing = int(summary.get("event_missing") or 0)
    mismatches = int(summary.get("mismatches") or 0)
    review = int(summary.get("needs_manual_review") or 0)
    matches = int(summary.get("matches") or 0)
    if rows <= 0:
        return "degraded_empty"
    if missing >= rows:
        return "degraded_all_events_missing"
    if missing or mismatches or review or matches + missing + mismatches + review < rows:
        return "degraded_incomplete"
    return "ok"


def run_cycle(
    *,
    topology_runner: Callable[[], Mapping[str, Any]] = run_polymarket_weather_topology_watchdog,
    hub_runner: Callable[[], Mapping[str, Any]] = run_polymarket_connection_hub,
    quote_history_runner: Callable[[], Mapping[str, Any]] = run_polymarket_quote_history_recorder,
    booster_audit_runner: Callable[[], Mapping[str, Any]] = run_polymarket_connection_booster_audit,
    settlement_source_audit_runner: Callable[[], Mapping[str, Any]] = run_polymarket_settlement_source_audit,
    quote_enricher_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_quote_enricher,
    bucket_flip_watch_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_bucket_flip_watch,
    bucket_flip_v2_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_bucket_flip_v2_quote_path_audit,
    bucket_flip_simulator_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_bucket_flip_strategy_simulator,
    bucket_flip_exit_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_bucket_flip_exit_monitor,
    bucket_flip_missed_audit_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_bucket_flip_missed_opportunity_audit,
    missed_repricing_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_missed_repricing_journal,
    city_group_review_runner: Callable[[], Mapping[str, Any]] = run_thermal_core_city_group_review,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    log_path: Path = LOG_PATH,
    include_bucket_flip: bool = True,
) -> Dict[str, Any]:
    generated = now_utc()
    topology_payload: Mapping[str, Any] = {}
    topology_error: Optional[str] = None
    hub_payload: Mapping[str, Any] = {}
    hub_error: Optional[str] = None
    quote_history_status = "skipped"
    quote_history_error: Optional[str] = None
    quote_history_summary: Dict[str, Any] = {}
    quote_enricher_status = "skipped"
    booster_audit_status = "skipped"
    booster_audit_error: Optional[str] = None
    booster_audit_summary: Dict[str, Any] = {}
    settlement_source_audit_status = "skipped"
    settlement_source_audit_error: Optional[str] = None
    settlement_source_audit_summary: Dict[str, Any] = {}
    quote_enricher_error: Optional[str] = None
    quote_enricher_summary: Dict[str, Any] = {}
    bucket_flip_status = "skipped"
    bucket_flip_error: Optional[str] = None
    bucket_flip_watch_summary: Dict[str, Any] = {}
    bucket_flip_v2_summary: Dict[str, Any] = {}
    bucket_flip_simulator_summary: Dict[str, Any] = {}
    bucket_flip_exit_summary: Dict[str, Any] = {}
    bucket_flip_missed_audit_summary: Dict[str, Any] = {}
    missed_repricing_summary: Dict[str, Any] = {}
    city_group_review_status = "skipped"
    city_group_review_error: Optional[str] = None
    city_group_review_summary: Dict[str, Any] = {}

    try:
        topology_payload = topology_runner()
        topology_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        topology_status = "failed"
        topology_error = f"{type(exc).__name__}: {exc}"

    try:
        hub_payload = hub_runner()
        hub_health = hub_payload.get("health") if isinstance(hub_payload.get("health"), Mapping) else {}
        hub_status = str(hub_health.get("status") or "unknown")
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        hub_status = "failed"
        hub_error = f"{type(exc).__name__}: {exc}"
        hub_health = {}

    try:
        quote_history_payload = quote_history_runner()
        quote_history_summary = safe_summary(quote_history_payload)
        quote_history_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        quote_history_status = "failed"
        quote_history_error = f"{type(exc).__name__}: {exc}"

    try:
        quote_enricher_payload = quote_enricher_runner()
        quote_enricher_summary = safe_summary(quote_enricher_payload)
        quote_enricher_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        quote_enricher_status = "failed"
        quote_enricher_error = f"{type(exc).__name__}: {exc}"

    try:
        booster_payload = booster_audit_runner()
        booster_audit_summary = safe_summary(booster_payload)
        booster_audit_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        booster_audit_status = "failed"
        booster_audit_error = f"{type(exc).__name__}: {exc}"

    try:
        settlement_payload = settlement_source_audit_runner()
        settlement_source_audit_summary = safe_summary(settlement_payload)
        settlement_source_audit_status = settlement_audit_health(settlement_source_audit_summary)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        settlement_source_audit_status = "failed"
        settlement_source_audit_error = f"{type(exc).__name__}: {exc}"

    if include_bucket_flip:
        try:
            watch_payload = bucket_flip_watch_runner()
            v2_payload = bucket_flip_v2_runner()
            simulator_payload = bucket_flip_simulator_runner()
            missed_repricing_payload = missed_repricing_runner()
            exit_payload = bucket_flip_exit_runner()
            missed_audit_payload = bucket_flip_missed_audit_runner()
            bucket_flip_watch_summary = safe_summary(watch_payload)
            bucket_flip_v2_summary = safe_summary(v2_payload)
            bucket_flip_simulator_summary = safe_summary(simulator_payload)
            missed_repricing_summary = safe_summary(missed_repricing_payload)
            bucket_flip_exit_summary = safe_summary(exit_payload)
            bucket_flip_missed_audit_summary = safe_summary(missed_audit_payload)
            bucket_flip_status = "ok"
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            bucket_flip_status = "failed"
            bucket_flip_error = f"{type(exc).__name__}: {exc}"

    try:
        city_group_review_payload = city_group_review_runner()
        city_group_review_summary = safe_summary(city_group_review_payload)
        city_group_review_status = "ok"
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        city_group_review_status = "failed"
        city_group_review_error = f"{type(exc).__name__}: {exc}"

    status = (
        "ok"
        if topology_status == "ok"
        and hub_status == "ok"
        and quote_history_status == "ok"
        and quote_enricher_status == "ok"
        and booster_audit_status == "ok"
        and settlement_source_audit_status == "ok"
        and bucket_flip_status in {"ok", "skipped"}
        and city_group_review_status == "ok"
        else "degraded"
    )
    payload: Dict[str, Any] = {
        "generated_at_utc": generated,
        "mode": "polymarket_connection_refresh_loop",
        "read_only": True,
        "status": status,
        "topology_status": topology_status,
        "topology_error": topology_error,
        "topology_summary": safe_summary(topology_payload),
        "hub_status": hub_status,
        "hub_error": hub_error,
        "hub_health": dict(hub_health),
        "quote_history_status": quote_history_status,
        "quote_history_error": quote_history_error,
        "quote_history_summary": quote_history_summary,
        "quote_enricher_status": quote_enricher_status,
        "quote_enricher_error": quote_enricher_error,
        "quote_enricher_summary": quote_enricher_summary,
        "booster_audit_status": booster_audit_status,
        "booster_audit_error": booster_audit_error,
        "booster_audit_summary": booster_audit_summary,
        "settlement_source_audit_status": settlement_source_audit_status,
        "settlement_source_audit_error": settlement_source_audit_error,
        "settlement_source_audit_summary": settlement_source_audit_summary,
        "bucket_flip_status": bucket_flip_status,
        "bucket_flip_error": bucket_flip_error,
        "bucket_flip_watch_summary": bucket_flip_watch_summary,
        "bucket_flip_v2_summary": bucket_flip_v2_summary,
        "bucket_flip_simulator_summary": bucket_flip_simulator_summary,
        "missed_repricing_summary": missed_repricing_summary,
        "bucket_flip_exit_summary": bucket_flip_exit_summary,
        "bucket_flip_missed_audit_summary": bucket_flip_missed_audit_summary,
        "city_group_review_status": city_group_review_status,
        "city_group_review_error": city_group_review_error,
        "city_group_review_summary": city_group_review_summary,
    }
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    append_log(
        log_path,
        (
            f"{generated} status={status} topology={topology_status} hub={hub_status} "
            f"quotes={hub_health.get('quote_rows')} open_child={hub_health.get('open_child_markets')} "
            f"age_sec={hub_health.get('topology_age_sec')} quote_history={quote_history_status} "
            f"quote_history_appended={quote_history_summary.get('new_rows_appended')} "
            f"quote_enricher={quote_enricher_status} settlement_source={settlement_source_audit_status} "
            f"settlement_mismatches={settlement_source_audit_summary.get('mismatches')} bucket_flip={bucket_flip_status} "
            f"bucket_flip_actionable={bucket_flip_watch_summary.get('actionable_watch_rows')}"
        ),
    )
    return payload


def configure_read_only_env() -> None:
    os.environ["POLYMETEO_AUTO_BOT_ENABLED"] = "false"
    os.environ["POLYMETEO_LIVE_TRADING_ENABLED"] = "false"
    os.environ["POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM"] = "false"
    os.environ["POLYMETEO_PRINTED_BUCKET_EARLY_ALERTS_ENABLED"] = "false"
    os.environ["POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED"] = "false"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-sec", type=int, default=int(os.environ.get("POLYMETEO_CONNECTION_REFRESH_INTERVAL_SEC", DEFAULT_INTERVAL_SEC)))
    parser.add_argument("--once", action="store_true", help="Run one topology -> hub cycle and exit.")
    parser.add_argument("--max-cycles", type=int, default=0, help="Stop after N cycles. 0 means run forever.")
    parser.add_argument("--skip-bucket-flip", action="store_true", help="Only refresh topology and hub, without Bucket Flip paper evidence.")
    args = parser.parse_args()

    configure_read_only_env()
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_handle = LOCK_PATH.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("polymarket_connection_refresh_loop already_active")
        return 0

    cycle = 0
    while True:
        cycle += 1
        payload = run_cycle(include_bucket_flip=not args.skip_bucket_flip)
        health = payload.get("hub_health") if isinstance(payload.get("hub_health"), Mapping) else {}
        print(
            "polymarket_connection_refresh_loop "
            f"cycle={cycle} status={payload.get('status')} hub={health.get('status')} "
            f"quotes={health.get('quote_rows')} open_child={health.get('open_child_markets')} "
            f"age_sec={health.get('topology_age_sec')} quote_enricher={payload.get('quote_enricher_status')} "
            f"bucket_flip={payload.get('bucket_flip_status')} city_group={payload.get('city_group_review_status')}"
        )
        if args.once or (args.max_cycles and cycle >= args.max_cycles):
            return 0
        time.sleep(max(30, int(args.interval_sec)))


if __name__ == "__main__":
    raise SystemExit(main())
