from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: London archive-refresh + settlement-evidence autorun.

Safe London-only runner. It can refresh the EGLC archive, rebuild the local
dual Tmax/Tmin archive, then collect WU/Polymarket evidence. It does not change
live truth, Telegram routing, alerts, thresholds, settlement contracts, or
auto-trading.
"""

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict
from zoneinfo import ZoneInfo

from scripts import build_london_archive_readiness as archive_builder
from project_paths import BASE_DIR

from analysis import project_london_dual_temperature_ensemble as dual
from analysis import project_london_settlement_evidence_factory as evidence


REPO_ROOT = BASE_DIR
LONDON_TZ = ZoneInfo("Europe/London")
DEFAULT_START_DATE = date(2023, 1, 1)
STATUS_MD_PATH = REPO_ROOT / "reports/settlement/london/london_evidence_autorun_status.md"
STATUS_JSON_PATH = REPO_ROOT / "reports/analysis/london/london_evidence_autorun_status.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run London archive refresh and evidence collection.")
    parser.add_argument("--date", default=london_today(), help="London local market date, YYYY-MM-DD.")
    parser.add_argument("--snapshot-phase", default="manual_run", help="market_start/pre_peak/post_peak/pre_morning_low/evening_low_watch/closeout/manual_run.")
    parser.add_argument("--fetch-live", action="store_true", help="Fetch live WU and Polymarket snapshots.")
    parser.add_argument("--update-archive", action="store_true", help="Refresh London EGLC archive before evidence collection.")
    parser.add_argument("--force-download", action="store_true", help="Force archive source re-download when updating archive.")
    parser.add_argument("--skip-download", action="store_true", help="Rebuild archive outputs from local raw files only.")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE.isoformat())
    parser.add_argument("--archive-end-date", default="", help="Archive end date; defaults to --date.")
    args = parser.parse_args()

    status = run_autorun(
        target_date=args.date,
        snapshot_phase=args.snapshot_phase,
        fetch_live=args.fetch_live,
        update_archive=args.update_archive,
        force_download=args.force_download,
        skip_download=args.skip_download,
        start_date=date.fromisoformat(args.start_date),
        archive_end_date=date.fromisoformat(args.archive_end_date or args.date),
    )
    write_status(status)
    print(json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True))


def run_autorun(
    *,
    target_date: str,
    snapshot_phase: str,
    fetch_live: bool,
    update_archive: bool,
    force_download: bool,
    skip_download: bool,
    start_date: date,
    archive_end_date: date,
) -> Dict[str, Any]:
    status: Dict[str, Any] = {
        "run_started_at": utc_now(),
        "target_date": target_date,
        "snapshot_phase": snapshot_phase,
        "fetch_live": fetch_live,
        "update_archive": update_archive,
        "archive_end_date": archive_end_date.isoformat(),
        "guardrail": "analysis_only_no_live_truth_no_alerts_no_trading",
    }
    if update_archive:
        try:
            status["archive_refresh"] = refresh_archive(start_date, archive_end_date, force_download, skip_download)
        except Exception as exc:
            status["archive_refresh"] = error_status("archive_refresh_failed", exc)
    else:
        status["archive_refresh"] = {"status": "skipped"}

    try:
        status["dual_archive_refresh"] = rebuild_dual_archive()
    except Exception as exc:
        status["dual_archive_refresh"] = error_status("dual_archive_refresh_failed", exc)

    try:
        status["evidence"] = evidence.build_evidence_outputs(
            target_date=target_date,
            snapshot_phase=snapshot_phase,
            fetch_live=fetch_live,
        )
    except Exception as exc:
        status["evidence"] = {
            **error_status("evidence_run_failed", exc),
            "trading_status": "not_trading",
            "last_live_run": {
                "mode": "failed",
                "target_date": target_date,
                "fetched_at_utc": utc_now(),
                "wu_status": "not_recorded",
                "market_statuses": {},
                "reconciliation_rows_written": 0,
            },
            "next_step": "Fix the failed evidence run, then rerun with the same date and snapshot phase.",
        }
    status["overall_status"] = overall_status(status)
    status["run_finished_at"] = utc_now()
    return status


def refresh_archive(start_date: date, end_date: date, force_download: bool, skip_download: bool) -> Dict[str, Any]:
    outputs = archive_builder.build_outputs(
        REPO_ROOT,
        start_date=start_date,
        end_date=end_date,
        force_download=force_download,
        skip_download=skip_download,
    )
    return {
        "status": "ok",
        "rows": outputs.get("rows"),
        "readiness": outputs.get("readiness"),
        "hourly_coverage": outputs.get("hourly_coverage"),
        "available_hourly_coverage": outputs.get("available_hourly_coverage"),
        "daily_good_rate": outputs.get("daily_good_rate"),
        "available_daily_good_rate": outputs.get("available_daily_good_rate"),
        "paths": outputs.get("paths", []),
    }


def rebuild_dual_archive() -> Dict[str, Any]:
    hourly = dual.load_london_hourly_archive(dual.ARCHIVE_PATH)
    daily = dual.build_dual_daily_archive(hourly)
    dual.write_csv(dual.DUAL_ARCHIVE_PATH, daily, dual.dual_archive_fields())
    dual.write_csv(dual.TMIN_DAILY_PATH, dual.tmin_rows_from_dual(daily), dual.tmin_fields())
    quality = dual.archive_quality(daily, hourly)
    settlement = dual.summarize_tmax_settlement(dual.TMAX_CROSSCHECK_PATH)
    dual.write_text(dual.QUALITY_PATH, dual.render_quality(quality))
    dual.write_text(dual.SETTLEMENT_STATUS_PATH, dual.render_settlement_status(settlement))
    dual.write_text(dual.GUARDRAILS_PATH, dual.render_guardrails())
    return {
        "status": "ok",
        "hourly_rows": len(hourly),
        "daily_rows": len(daily),
        "date_start": quality.get("date_start"),
        "date_end": quality.get("date_end"),
        "quality_status": quality.get("status"),
    }


def write_status(status: Dict[str, Any]) -> None:
    STATUS_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_JSON_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    STATUS_MD_PATH.write_text(render_status(status), encoding="utf-8")


def render_status(status: Dict[str, Any]) -> str:
    archive = status.get("archive_refresh") if isinstance(status.get("archive_refresh"), dict) else {}
    dual_status = status.get("dual_archive_refresh") if isinstance(status.get("dual_archive_refresh"), dict) else {}
    evidence_status = status.get("evidence") if isinstance(status.get("evidence"), dict) else {}
    last_live = evidence_status.get("last_live_run") if isinstance(evidence_status.get("last_live_run"), dict) else {}
    lines = [
        "# London Evidence Autorun Status",
        "",
        f"- Overall status: `{status.get('overall_status')}`.",
        f"- Target date: `{status.get('target_date')}`.",
        f"- Snapshot phase: `{status.get('snapshot_phase')}`.",
        f"- Fetch live: `{status.get('fetch_live')}`.",
        f"- Update archive: `{status.get('update_archive')}`.",
        f"- Guardrail: `{status.get('guardrail')}`.",
        "",
        "## Archive Refresh",
        "",
        f"- Status: `{archive.get('status')}`.",
        f"- Error: `{archive.get('error', '')}`.",
        f"- Rows: `{archive.get('rows', '')}`.",
        f"- Readiness: `{archive.get('readiness', '')}`.",
        f"- Available hourly coverage: `{archive.get('available_hourly_coverage', '')}`.",
        "",
        "## Dual Archive",
        "",
        f"- Status: `{dual_status.get('status')}`.",
        f"- Error: `{dual_status.get('error', '')}`.",
        f"- Hourly rows: `{dual_status.get('hourly_rows')}`.",
        f"- Daily rows: `{dual_status.get('daily_rows')}`.",
        f"- Date range: `{dual_status.get('date_start')}` to `{dual_status.get('date_end')}`.",
        "",
        "## Evidence",
        "",
        f"- Status: `{evidence_status.get('status', 'ok')}`.",
        f"- Error: `{evidence_status.get('error', '')}`.",
        f"- Trading status: `{evidence_status.get('trading_status')}`.",
        f"- Market real snapshot rows: `{evidence_status.get('market_real_snapshot_rows')}`.",
        f"- Daily reconciliation rows: `{evidence_status.get('daily_reconciliation_rows')}`.",
        f"- Last WU status: `{last_live.get('wu_status', '')}`.",
        f"- Last Polymarket statuses: `{last_live.get('market_statuses', {})}`.",
        "",
        "## Next Step",
        "",
        f"- {evidence_status.get('next_step', 'continue scheduled collection')}",
        "",
    ]
    return "\n".join(lines)


def london_today() -> str:
    return datetime.now(LONDON_TZ).date().isoformat()


def error_status(status: str, exc: Exception) -> Dict[str, Any]:
    return {
        "status": status,
        "error_type": type(exc).__name__,
        "error": str(exc)[:500],
    }


def overall_status(status: Dict[str, Any]) -> str:
    checked = (
        status.get("archive_refresh"),
        status.get("dual_archive_refresh"),
        status.get("evidence"),
    )
    for item in checked:
        if isinstance(item, dict) and str(item.get("status", "")).endswith("_failed"):
            return "partial_error"
    return "ok"


def utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


if __name__ == "__main__":
    main()
