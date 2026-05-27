from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: London EGLC day/night settlement evidence factory.

Builds separate evidence ledgers for London Tmax and Tmin markets from local
archive/WU samples. This is a shadow/report layer only: no live truth,
thresholds, alerts, Telegram routing, settlement contracts, or auto-trading are
changed.
"""

import csv
import argparse
import json
import math
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Tuple

from project_config import WU_HISTORY_API_KEY
from project_paths import BASE_DIR
from market.project_polymarket_client import decode_gamma_events, extract_weather_snapshot


RUN_DATE = "2026-04-27"
CITY = "London"
STATION = "EGLC"
TIMEZONE = "Europe/London"

REPO_ROOT = BASE_DIR
DUAL_ARCHIVE_PATH = REPO_ROOT / "reports/analysis/london_dual_temperature_archive.csv"
WU_TMAX_SAMPLE_PATH = REPO_ROOT / "reports/analysis/london_settlement_crosscheck.csv"
CLOB_HISTORY_PATH = REPO_ROOT / "reports/market/london/london_clob_history.csv"

DATA_EVIDENCE = REPO_ROOT / "data/london/evidence"
OUT_SETTLEMENT = REPO_ROOT / "reports/settlement/london"
OUT_MARKET = REPO_ROOT / "reports/market/london"
OUT_ANALYSIS = REPO_ROOT / "reports/analysis/london"

TMAX_EVIDENCE_PATH = OUT_SETTLEMENT / "london_tmax_settlement_evidence.csv"
TMIN_EVIDENCE_PATH = OUT_SETTLEMENT / "london_tmin_settlement_evidence.csv"
COMBINED_EVIDENCE_PATH = OUT_SETTLEMENT / "london_dual_settlement_evidence.csv"
DAY_NIGHT_POLICY_PATH = OUT_SETTLEMENT / "london_day_night_split_policy.md"
EVIDENCE_SUMMARY_PATH = OUT_SETTLEMENT / "london_settlement_evidence_summary.md"
SNAPSHOT_REQUIREMENTS_PATH = OUT_MARKET / "london_market_snapshot_requirements.md"
DECISION_JSON_PATH = OUT_ANALYSIS / "london_settlement_evidence_factory_decision.json"
WU_DAILY_JSONL_PATH = DATA_EVIDENCE / "wu_eglc_daily_history.jsonl"
POLYMARKET_SNAPSHOT_JSONL_PATH = DATA_EVIDENCE / "polymarket_london_market_snapshots.jsonl"
RECONCILIATION_JSONL_PATH = DATA_EVIDENCE / "london_archive_market_reconciliation.jsonl"
MARKET_SNAPSHOT_CSV_PATH = OUT_MARKET / "london_market_snapshot_ledger.csv"
DAILY_RECONCILIATION_CSV_PATH = OUT_SETTLEMENT / "london_daily_archive_market_reconciliation.csv"
DAILY_RUN_STATUS_PATH = OUT_SETTLEMENT / "london_daily_evidence_run_status.md"

WU_HISTORY_API_URL = "https://api.weather.com/v3/wx/conditions/historical/dailysummary/30day"
GAMMA_API_BASE = "https://gamma-api.polymarket.com"
HTTP_USER_AGENT = "Polymeteo-LondonEvidenceFactory/1.0"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build London day/night settlement evidence and optional daily WU/Polymarket snapshots.")
    parser.add_argument("--date", default=RUN_DATE, help="London local market date to snapshot, YYYY-MM-DD.")
    parser.add_argument("--fetch-live", action="store_true", help="Fetch WU daily summary and Polymarket high/low market snapshots.")
    parser.add_argument("--snapshot-phase", default="manual_run", help="Snapshot phase label, e.g. market_start/pre_peak/closeout.")
    args = parser.parse_args()
    build_evidence_outputs(target_date=args.date, snapshot_phase=args.snapshot_phase, fetch_live=args.fetch_live)


def build_evidence_outputs(*, target_date: str = RUN_DATE, snapshot_phase: str = "manual_run", fetch_live: bool = False) -> Dict[str, Any]:
    DATA_EVIDENCE.mkdir(parents=True, exist_ok=True)
    OUT_SETTLEMENT.mkdir(parents=True, exist_ok=True)
    OUT_MARKET.mkdir(parents=True, exist_ok=True)
    OUT_ANALYSIS.mkdir(parents=True, exist_ok=True)

    dual_rows = read_csv(DUAL_ARCHIVE_PATH)
    wu_tmax_rows = read_csv(WU_TMAX_SAMPLE_PATH)
    clob_rows = read_csv(CLOB_HISTORY_PATH)

    tmax_evidence = build_tmax_evidence(dual_rows, wu_tmax_rows)
    tmin_evidence = build_tmin_evidence(dual_rows, wu_tmax_rows)
    combined = tmax_evidence + tmin_evidence
    live_result = run_daily_snapshot(target_date, snapshot_phase, dual_rows) if fetch_live else daily_snapshot_skipped(target_date)
    market_snapshot_rows = read_csv(MARKET_SNAPSHOT_CSV_PATH)
    reconciliation_rows = read_csv(DAILY_RECONCILIATION_CSV_PATH)
    summary = evidence_summary(tmax_evidence, tmin_evidence, clob_rows, market_snapshot_rows, reconciliation_rows, live_result)

    write_csv(TMAX_EVIDENCE_PATH, tmax_evidence, evidence_fields())
    write_csv(TMIN_EVIDENCE_PATH, tmin_evidence, evidence_fields())
    write_csv(COMBINED_EVIDENCE_PATH, combined, evidence_fields())
    write_text(DAY_NIGHT_POLICY_PATH, render_day_night_policy())
    write_text(EVIDENCE_SUMMARY_PATH, render_evidence_summary(summary))
    write_text(SNAPSHOT_REQUIREMENTS_PATH, render_snapshot_requirements(summary))
    write_text(DAILY_RUN_STATUS_PATH, render_daily_run_status(live_result, summary))
    write_json(DECISION_JSON_PATH, summary)
    return summary


def build_tmax_evidence(dual_rows: Sequence[Dict[str, str]], wu_rows: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    dual_by_date = {row.get("date", ""): row for row in dual_rows}
    out: List[Dict[str, Any]] = []
    for wu in sorted(wu_rows, key=lambda row: row.get("local_date", "")):
        local_date = wu.get("local_date", "")
        if not local_date:
            continue
        dual = dual_by_date.get(local_date, {})
        wu_final = safe_float(wu.get("wu_summary_max_c"))
        wu_bucket = wu.get("wu_bucket") or bucket(wu_final)
        archive_value = safe_float(dual.get("tmax_c") or wu.get("archive_raw_max_c"))
        archive_bucket = dual.get("tmax_bucket") or wu.get("archive_raw_bucket") or bucket(archive_value)
        delta = None if wu_final is None or archive_value is None else wu_final - archive_value
        match = bucket_match(wu_bucket, archive_bucket)
        out.append(
            {
                "date": local_date,
                "city": CITY,
                "station": STATION,
                "market_type": "tmax_day",
                "temperature_side": "day_high",
                "local_window": "00:00-23:59 Europe/London",
                "settlement_source": "WU_EGLC_daily_high",
                "settlement_final_c": fmt(wu_final),
                "settlement_bucket": wu_bucket,
                "archive_proxy_c": fmt(archive_value),
                "archive_proxy_bucket": archive_bucket,
                "archive_proxy_time_local": dual.get("tmax_time_local") or wu.get("archive_max_time_local", ""),
                "archive_segment": dual.get("tmax_segment", ""),
                "settlement_minus_archive_c": fmt(delta),
                "bucket_match": match,
                "evidence_status": "settlement_sample_verified" if wu_final is not None else "pending_wu_final",
                "trade_gate": "support_only_clob_pending",
                "notes": tmax_note(match, delta, wu),
            }
        )
    return out


def build_tmin_evidence(dual_rows: Sequence[Dict[str, str]], wu_tmax_rows: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    sample_dates = {row.get("local_date", "") for row in wu_tmax_rows if row.get("local_date")}
    if not sample_dates:
        sample_dates = {row.get("date", "") for row in dual_rows[-30:]}
    out: List[Dict[str, Any]] = []
    for dual in sorted((row for row in dual_rows if row.get("date") in sample_dates), key=lambda row: row.get("date", "")):
        archive_value = safe_float(dual.get("tmin_c"))
        archive_bucket = dual.get("tmin_bucket") or bucket(archive_value)
        segment = dual.get("tmin_segment", "")
        out.append(
            {
                "date": dual.get("date", ""),
                "city": CITY,
                "station": STATION,
                "market_type": "tmin_low",
                "temperature_side": "full_day_low",
                "local_window": "00:00-23:59 Europe/London",
                "settlement_source": "WU_EGLC_daily_low",
                "settlement_final_c": "",
                "settlement_bucket": "",
                "archive_proxy_c": fmt(archive_value),
                "archive_proxy_bucket": archive_bucket,
                "archive_proxy_time_local": dual.get("tmin_time_local", ""),
                "archive_segment": segment,
                "settlement_minus_archive_c": "",
                "bucket_match": "pending",
                "evidence_status": "pending_wu_low_final",
                "trade_gate": "paper_shadow_until_wu_low_closeout",
                "notes": tmin_note(segment),
            }
        )
    return out


def evidence_summary(
    tmax_rows: Sequence[Dict[str, Any]],
    tmin_rows: Sequence[Dict[str, Any]],
    clob_rows: Sequence[Dict[str, str]],
    market_snapshot_rows: Sequence[Dict[str, str]],
    reconciliation_rows: Sequence[Dict[str, str]],
    live_result: Dict[str, Any],
) -> Dict[str, Any]:
    tmax_matches = [row for row in tmax_rows if row.get("bucket_match") == "yes"]
    tmax_mismatches = [row for row in tmax_rows if row.get("bucket_match") == "no"]
    tmax_deltas = [value for row in tmax_rows for value in [safe_float(row.get("settlement_minus_archive_c"))] if value is not None]
    tmin_segments = Counter(row.get("archive_segment") or "unknown" for row in tmin_rows)
    clob_real = [row for row in clob_rows if row.get("source_status") not in ("", "missing_clob_snapshot")]
    real_market_snapshots = [row for row in market_snapshot_rows if row.get("source_status") == "ok"]
    market_unique_snapshots = unique_market_snapshot_count(market_snapshot_rows)
    market_real_unique_snapshots = unique_market_snapshot_count(real_market_snapshots)
    usable_reconciliation = [row for row in reconciliation_rows if row.get("source_status") in {"ok", "partial"}]
    tmin_verified = [
        row
        for row in reconciliation_rows
        if row.get("market_type") == "tmin_low" and row.get("wu_final_c") not in ("", None)
    ]
    return {
        "run_date": RUN_DATE,
        "city": CITY,
        "station": STATION,
        "tmax_rows": len(tmax_rows),
        "tmax_bucket_matches": len(tmax_matches),
        "tmax_bucket_mismatches": len(tmax_mismatches),
        "tmax_match_rate": len(tmax_matches) / len(tmax_rows) if tmax_rows else 0.0,
        "tmax_avg_settlement_minus_archive_c": mean(tmax_deltas) if tmax_deltas else None,
        "tmax_status": "support_ready_clob_pending" if len(tmax_rows) >= 10 else "pending_more_wu_samples",
        "tmin_rows": len(tmin_rows),
        "tmin_wu_low_verified_rows": len(tmin_verified),
        "tmin_status": "paper_shadow_wu_low_pending" if len(tmin_verified) < 7 else "settlement_sample_ready_clob_pending",
        "tmin_segment_counts": dict(tmin_segments),
        "clob_snapshot_rows": len(clob_rows),
        "clob_real_snapshot_rows": len(clob_real),
        "market_snapshot_bucket_rows": len(market_snapshot_rows),
        "market_real_snapshot_bucket_rows": len(real_market_snapshots),
        "market_snapshot_rows": market_unique_snapshots,
        "market_real_snapshot_rows": market_real_unique_snapshots,
        "daily_reconciliation_rows": len(reconciliation_rows),
        "daily_reconciliation_usable_rows": len(usable_reconciliation),
        "clob_status": "pending_start_day_snapshots" if not clob_real and not market_real_unique_snapshots else "partial",
        "last_live_run": live_result,
        "day_night_split": {
            "tmax": "day_high market, WU/EGLC daily high",
            "tmin": "full local-day low market, usually morning but evening lows must stay eligible",
        },
        "trading_status": "not_trading",
        "next_step": "Run this factory daily with --fetch-live near market_start, pre_peak/pre_morning_low, and closeout until WU low and market snapshots reach 7-10 closed samples.",
        "blocked_by": [
            "London Tmin needs 7-10 WU low final rows",
            "CLOB/start-phase Polymarket snapshots are missing or insufficient",
            "Tmax WU-vs-archive bucket mismatches require confidence downgrade",
        ],
    }


def unique_market_snapshot_count(rows: Sequence[Dict[str, Any]]) -> int:
    keys = {
        (
            str(row.get("fetched_at_utc") or ""),
            str(row.get("date") or ""),
            str(row.get("market_type") or ""),
            str(row.get("snapshot_phase") or ""),
            str(row.get("slug") or ""),
        )
        for row in rows
        if row.get("date") or row.get("market_type") or row.get("slug")
    }
    return len(keys)


def render_day_night_policy() -> str:
    return "\n".join(
        [
            "# London Day/Night Split Policy",
            "",
            "## Day / Tmax",
            "",
            "- Market side: `Highest Temperature in London`.",
            "- Settlement target: `WU/EGLC daily high`.",
            "- Local window: full London calendar day, `00:00-23:59 Europe/London`.",
            "- Archive proxy: EGLC METAR/IEM daily max.",
            "- Guard: once a daily high is observed, runtime must never lower it after restart or source degradation.",
            "",
            "## Night / Tmin",
            "",
            "- Market side: `Lowest Temperature in London`.",
            "- Settlement target: `WU/EGLC daily low`.",
            "- Local window: full London calendar day, `00:00-23:59 Europe/London`.",
            "- Operational wording may say night/morning low, but the evidence layer must not assume overnight-only.",
            "- Morning lows, evening drops, and unusual daytime lows remain separate segments.",
            "- Guard: once a daily low is observed, runtime must never raise it after restart or source degradation.",
            "",
            "## Why This Matters",
            "",
            "London low-temperature markets can be lost by treating Tmin as a simple night window. The product should describe the scene as night/morning when appropriate, but settlement evidence must track the full local-day low.",
        ]
    )


def render_evidence_summary(summary: Dict[str, Any]) -> str:
    segments = summary.get("tmin_segment_counts", {})
    segment_text = ", ".join(f"{key}={value}" for key, value in sorted(segments.items())) or "none"
    return "\n".join(
        [
            "# London Settlement Evidence Summary",
            "",
            f"- Run date: `{summary['run_date']}`.",
            f"- Trading status: `{summary['trading_status']}`.",
            "",
            "## Tmax / Day High",
            "",
            f"- Rows: `{summary['tmax_rows']}`.",
            f"- Bucket matches WU vs archive: `{summary['tmax_bucket_matches']}`.",
            f"- Bucket mismatches WU vs archive: `{summary['tmax_bucket_mismatches']}`.",
            f"- Match rate: `{fmt(summary['tmax_match_rate'], 3)}`.",
            f"- Avg WU minus archive: `{fmt(summary['tmax_avg_settlement_minus_archive_c'])}°C`.",
            f"- Status: `{summary['tmax_status']}`.",
            "",
            "## Tmin / Full-Day Low",
            "",
            f"- Rows: `{summary['tmin_rows']}`.",
            f"- WU low verified rows: `{summary['tmin_wu_low_verified_rows']}`.",
            f"- Segment counts: `{segment_text}`.",
            f"- Status: `{summary['tmin_status']}`.",
            "",
            "## CLOB",
            "",
            f"- Legacy local rows: `{summary['clob_snapshot_rows']}`.",
            f"- Legacy real start/day snapshot rows: `{summary['clob_real_snapshot_rows']}`.",
            f"- Factory market snapshot rows: `{summary['market_snapshot_rows']}`.",
            f"- Factory real market snapshot rows: `{summary['market_real_snapshot_rows']}`.",
            f"- Factory market bucket rows: `{summary.get('market_snapshot_bucket_rows', summary['market_snapshot_rows'])}`.",
            f"- Factory real market bucket rows: `{summary.get('market_real_snapshot_bucket_rows', summary['market_real_snapshot_rows'])}`.",
            f"- Daily reconciliation rows: `{summary['daily_reconciliation_rows']}`.",
            f"- Status: `{summary['clob_status']}`.",
            "",
            "## Blockers",
            "",
            *[f"- {item}" for item in summary["blocked_by"]],
            "",
            "## Next Step",
            "",
            f"- {summary['next_step']}",
        ]
    )


def render_snapshot_requirements(summary: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# London Market Snapshot Requirements",
            "",
            "For each active London market, store CLOB snapshots at fixed phases:",
            "",
            "| Phase | Tmax | Tmin | Why |",
            "| --- | --- | --- | --- |",
            "| market_start | required | required | unbiased market prior before weather resolves |",
            "| pre_peak | required | optional | Tmax repricing before likely high |",
            "| post_peak | required | optional | detects overconfidence after day high |",
            "| pre_morning_low | optional | required | Tmin repricing before common low window |",
            "| evening_low_watch | optional | required | catches late-day low risk |",
            "| closeout | required | required | audit only, not edge training |",
            "",
            "## Current Status",
            "",
            f"- Real legacy CLOB snapshot rows available locally: `{summary['clob_real_snapshot_rows']}`.",
            f"- Real London market snapshot rows from this factory: `{summary['market_real_snapshot_rows']}`.",
            "- No trading edge can be declared until start-phase snapshots exist.",
        ]
    )


def render_daily_run_status(live_result: Dict[str, Any], summary: Dict[str, Any]) -> str:
    market_statuses = live_result.get("market_statuses") if isinstance(live_result.get("market_statuses"), dict) else {}
    return "\n".join(
        [
            "# London Daily Evidence Run Status",
            "",
            f"- Mode: `{live_result.get('mode')}`.",
            f"- Target date: `{live_result.get('target_date')}`.",
            f"- Fetched at UTC: `{live_result.get('fetched_at_utc')}`.",
            f"- WU status: `{live_result.get('wu_status')}`.",
            f"- WU confirm status: `{live_result.get('wu_confirm_status', '')}`.",
            f"- Polymarket Tmax status: `{market_statuses.get('tmax_day', '')}`.",
            f"- Polymarket Tmin status: `{market_statuses.get('tmin_low', '')}`.",
            f"- Reconciliation rows written this run: `{live_result.get('reconciliation_rows_written')}`.",
            "",
            "## Accumulated Evidence",
            "",
            f"- Market snapshot rows: `{summary.get('market_snapshot_rows')}`.",
            f"- Real market snapshot rows: `{summary.get('market_real_snapshot_rows')}`.",
            f"- Daily reconciliation rows: `{summary.get('daily_reconciliation_rows')}`.",
            f"- Usable reconciliation rows: `{summary.get('daily_reconciliation_usable_rows')}`.",
            "",
            "## Guardrail",
            "",
            "- This run is evidence-only. It does not trigger trades, alerts, truth changes, or Telegram routing changes.",
        ]
    )


def run_daily_snapshot(target_date: str, snapshot_phase: str, dual_rows: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    fetched_at = utc_now()
    archive_by_date = {row.get("date", ""): row for row in dual_rows}
    archive_row = archive_by_date.get(target_date, {})

    wu_entry = fetch_wu_entry(target_date, fetched_at=fetched_at)
    append_jsonl(WU_DAILY_JSONL_PATH, wu_entry)

    market_entries: List[Dict[str, Any]] = []
    reconciliation_rows: List[Dict[str, Any]] = []
    for market_type in ("tmax_day", "tmin_low"):
        market_snapshot = fetch_polymarket_snapshot(target_date, market_type, snapshot_phase, fetched_at=fetched_at)
        market_entries.append(market_snapshot)
        append_jsonl(POLYMARKET_SNAPSHOT_JSONL_PATH, market_snapshot)
        reconciliation_rows.append(build_daily_reconciliation(target_date, market_type, archive_row, wu_entry, market_snapshot, fetched_at))

    append_csv(MARKET_SNAPSHOT_CSV_PATH, flatten_market_snapshots(market_entries), market_snapshot_fields())
    append_csv(DAILY_RECONCILIATION_CSV_PATH, reconciliation_rows, daily_reconciliation_fields())
    for row in reconciliation_rows:
        append_jsonl(RECONCILIATION_JSONL_PATH, row)

    return {
        "mode": "fetch_live",
        "target_date": target_date,
        "fetched_at_utc": fetched_at,
        "wu_status": wu_entry.get("source_status"),
        "wu_confirm_status": wu_entry.get("confirm_status"),
        "market_statuses": {entry.get("market_type"): entry.get("source_status") for entry in market_entries},
        "reconciliation_rows_written": len(reconciliation_rows),
    }


def daily_snapshot_skipped(target_date: str) -> Dict[str, Any]:
    last_wu = last_jsonl_row(WU_DAILY_JSONL_PATH)
    last_markets = last_market_statuses_for_date(target_date)
    if last_wu or last_markets:
        return {
            "mode": "local_reports_only_last_live_preserved",
            "target_date": target_date,
            "fetched_at_utc": utc_now(),
            "last_live_wu_fetched_at_utc": last_wu.get("fetched_at_utc", "") if last_wu else "",
            "wu_status": last_wu.get("source_status", "not_fetched") if last_wu else "not_fetched",
            "wu_confirm_status": last_wu.get("confirm_status", "") if last_wu else "",
            "market_statuses": last_markets,
            "reconciliation_rows_written": 0,
        }
    return {
        "mode": "local_reports_only",
        "target_date": target_date,
        "fetched_at_utc": utc_now(),
        "wu_status": "not_fetched",
        "market_statuses": {},
        "reconciliation_rows_written": 0,
    }


def last_jsonl_row(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    last = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = line
    if not last:
        return {}
    try:
        parsed = json.loads(last)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def last_market_statuses_for_date(target_date: str) -> Dict[str, str]:
    if not POLYMARKET_SNAPSHOT_JSONL_PATH.exists():
        return {}
    statuses: Dict[str, str] = {}
    for line in POLYMARKET_SNAPSHOT_JSONL_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(row.get("date") or "") != target_date:
            continue
        market_type = str(row.get("market_type") or "")
        if market_type:
            statuses[market_type] = str(row.get("source_status") or "")
    return statuses


def fetch_wu_entry(target_date: str, *, fetched_at: str) -> Dict[str, Any]:
    base = {
        "fetched_at_utc": fetched_at,
        "date": target_date,
        "city": CITY,
        "station": STATION,
        "source": "weather_com_wu_daily_summary",
        "source_url": "https://www.wunderground.com/history/daily/gb/london/EGLC",
        "api_url": WU_HISTORY_API_URL,
    }
    if not WU_HISTORY_API_KEY:
        return {
            **base,
            "source_status": "blocked_missing_api_key",
            "confirm_status": "not_fetched",
            "wu_tmax_c": "",
            "wu_tmin_c": "",
            "wu_tmax_bucket": "",
            "wu_tmin_bucket": "",
            "finalized": "false",
            "error": "WU_HISTORY_API_KEY missing",
        }
    url = WU_HISTORY_API_URL + "?" + urllib.parse.urlencode(
        {
            "apiKey": WU_HISTORY_API_KEY,
            "icaoCode": STATION,
            "units": "m",
            "language": "en-US",
            "format": "json",
        }
    )
    try:
        payload = read_json_url(url, timeout=18)
    except Exception as exc:
        return {
            **base,
            "source_status": "error",
            "confirm_status": "fetch_failed",
            "wu_tmax_c": "",
            "wu_tmin_c": "",
            "wu_tmax_bucket": "",
            "wu_tmin_bucket": "",
            "finalized": "false",
            "error": str(exc)[:240],
        }
    row = wu_row_from_payload(payload, target_date)
    if not row:
        return {
            **base,
            "source_status": "missing_row",
            "confirm_status": "row_missing",
            "wu_tmax_c": "",
            "wu_tmin_c": "",
            "wu_tmax_bucket": "",
            "wu_tmin_bucket": "",
            "finalized": "false",
            "error": "target date not present in WU 30day payload",
        }
    current_date = datetime.now(timezone.utc).date().isoformat()
    # Current system timezone is not London. For finalized status, use the target
    # row itself: past dates with both high and low are closeout-ready; current
    # date rows are useful but still open-day.
    finalized = bool(target_date < current_date and row.get("wu_tmax_c") != "" and row.get("wu_tmin_c") != "")
    confirm_status = "finalized_confirmed" if finalized else "current_or_partial_summary"
    return {
        **base,
        **row,
        "source_status": "ok",
        "confirm_status": confirm_status,
        "finalized": str(finalized).lower(),
        "error": "",
    }


def wu_row_from_payload(payload: Dict[str, Any], target_date: str) -> Dict[str, Any]:
    valid_local = list(payload.get("validTimeLocal") or [])
    valid_utc = list(payload.get("validTimeUtc") or [])
    tmax_values = list(payload.get("temperatureMax") or [])
    tmin_values = list(payload.get("temperatureMin") or [])
    for index, local_text in enumerate(valid_local):
        if str(local_text or "")[:10] != target_date:
            continue
        tmax = safe_float(tmax_values[index] if index < len(tmax_values) else None)
        tmin = safe_float(tmin_values[index] if index < len(tmin_values) else None)
        return {
            "wu_row_valid_local": str(local_text or ""),
            "wu_row_valid_utc": str(valid_utc[index] if index < len(valid_utc) else ""),
            "wu_tmax_c": fmt(tmax),
            "wu_tmin_c": fmt(tmin),
            "wu_tmax_bucket": bucket(tmax),
            "wu_tmin_bucket": bucket(tmin),
        }
    return {}


def fetch_polymarket_snapshot(target_date: str, market_type: str, snapshot_phase: str, *, fetched_at: str) -> Dict[str, Any]:
    slug = market_slug(target_date, market_type)
    base = {
        "fetched_at_utc": fetched_at,
        "date": target_date,
        "city": CITY,
        "station": STATION,
        "market_type": market_type,
        "snapshot_phase": snapshot_phase,
        "slug": slug,
        "event_url": f"https://polymarket.com/event/{slug}",
    }
    try:
        event_payload = fetch_gamma_event(slug)
        events = decode_gamma_events(json.dumps(event_payload))
        snapshot = extract_weather_snapshot(events, slug)
    except Exception as exc:
        return {**base, "source_status": "error", "title": "", "active": "", "closed": "", "volume": "", "liquidity": "", "outcomes": [], "error": str(exc)[:240]}
    if not snapshot.ok:
        return {
            **base,
            "source_status": "error",
            "title": snapshot.title,
            "active": snapshot.active,
            "closed": snapshot.closed,
            "volume": snapshot.volume,
            "liquidity": snapshot.liquidity,
            "outcomes": [],
            "error": snapshot.error or "snapshot_not_ok",
        }
    return {
        **base,
        "source_status": "ok",
        "title": snapshot.title,
        "active": snapshot.active,
        "closed": snapshot.closed,
        "volume": snapshot.volume,
        "liquidity": snapshot.liquidity,
        "outcomes": [
            {
                "bucket": row.label,
                "yes_price": row.yes_price,
                "token_id": row.token_id,
                "raw_title": row.raw_title,
            }
            for row in snapshot.outcome_rows
        ],
        "error": "",
    }


def build_daily_reconciliation(
    target_date: str,
    market_type: str,
    archive_row: Dict[str, str],
    wu_entry: Dict[str, Any],
    market_snapshot: Dict[str, Any],
    fetched_at: str,
) -> Dict[str, Any]:
    if market_type == "tmax_day":
        archive_value = safe_float(archive_row.get("tmax_c"))
        archive_bucket = archive_row.get("tmax_bucket") or bucket(archive_value)
        archive_time = archive_row.get("tmax_time_local", "")
        archive_segment = archive_row.get("tmax_segment", "")
        wu_value = safe_float(wu_entry.get("wu_tmax_c"))
        wu_bucket = wu_entry.get("wu_tmax_bucket") or bucket(wu_value)
        side = "day_high"
    else:
        archive_value = safe_float(archive_row.get("tmin_c"))
        archive_bucket = archive_row.get("tmin_bucket") or bucket(archive_value)
        archive_time = archive_row.get("tmin_time_local", "")
        archive_segment = archive_row.get("tmin_segment", "")
        wu_value = safe_float(wu_entry.get("wu_tmin_c"))
        wu_bucket = wu_entry.get("wu_tmin_bucket") or bucket(wu_value)
        side = "full_day_low"
    delta = None if wu_value is None or archive_value is None else wu_value - archive_value
    top_bucket, top_price = top_market_bucket(market_snapshot)
    return {
        "fetched_at_utc": fetched_at,
        "date": target_date,
        "city": CITY,
        "station": STATION,
        "market_type": market_type,
        "temperature_side": side,
        "source_status": reconciliation_status(wu_entry, market_snapshot),
        "wu_confirm_status": wu_entry.get("confirm_status", ""),
        "wu_finalized": wu_entry.get("finalized", ""),
        "wu_final_c": fmt(wu_value),
        "wu_bucket": wu_bucket,
        "archive_proxy_c": fmt(archive_value),
        "archive_proxy_bucket": archive_bucket,
        "archive_proxy_time_local": archive_time,
        "archive_segment": archive_segment,
        "wu_minus_archive_c": fmt(delta),
        "wu_archive_bucket_match": bucket_match(wu_bucket, archive_bucket),
        "polymarket_slug": market_snapshot.get("slug", ""),
        "polymarket_status": market_snapshot.get("source_status", ""),
        "snapshot_phase": market_snapshot.get("snapshot_phase", ""),
        "market_top_bucket": top_bucket,
        "market_top_yes_price": fmt(top_price, 4),
        "market_outcome_count": len(market_snapshot.get("outcomes") or []),
        "trade_gate": "not_trading_evidence_only",
    }


def flatten_market_snapshots(entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for entry in entries:
        outcomes = entry.get("outcomes") if isinstance(entry.get("outcomes"), list) else []
        if not outcomes:
            rows.append(
                {
                    "fetched_at_utc": entry.get("fetched_at_utc", ""),
                    "date": entry.get("date", ""),
                    "city": CITY,
                    "station": STATION,
                    "market_type": entry.get("market_type", ""),
                    "snapshot_phase": entry.get("snapshot_phase", ""),
                    "slug": entry.get("slug", ""),
                    "event_url": entry.get("event_url", ""),
                    "bucket": "",
                    "yes_price": "",
                    "token_id": "",
                    "raw_title": "",
                    "active": entry.get("active", ""),
                    "closed": entry.get("closed", ""),
                    "volume": entry.get("volume", ""),
                    "liquidity": entry.get("liquidity", ""),
                    "source_status": entry.get("source_status", ""),
                    "error": entry.get("error", ""),
                }
            )
            continue
        for outcome in outcomes:
            rows.append(
                {
                    "fetched_at_utc": entry.get("fetched_at_utc", ""),
                    "date": entry.get("date", ""),
                    "city": CITY,
                    "station": STATION,
                    "market_type": entry.get("market_type", ""),
                    "snapshot_phase": entry.get("snapshot_phase", ""),
                    "slug": entry.get("slug", ""),
                    "event_url": entry.get("event_url", ""),
                    "bucket": outcome.get("bucket", ""),
                    "yes_price": outcome.get("yes_price", ""),
                    "token_id": outcome.get("token_id", ""),
                    "raw_title": outcome.get("raw_title", ""),
                    "active": entry.get("active", ""),
                    "closed": entry.get("closed", ""),
                    "volume": entry.get("volume", ""),
                    "liquidity": entry.get("liquidity", ""),
                    "source_status": entry.get("source_status", ""),
                    "error": entry.get("error", ""),
                }
            )
    return rows


def market_slug(target_date: str, market_type: str) -> str:
    date_obj = date.fromisoformat(target_date)
    month = date_obj.strftime("%B").lower()
    prefix = "highest-temperature" if market_type == "tmax_day" else "lowest-temperature"
    return f"{prefix}-in-london-on-{month}-{date_obj.day}-{date_obj.year}"


def fetch_gamma_event(slug: str) -> Dict[str, Any]:
    encoded = urllib.parse.quote(slug, safe="")
    urls = [
        f"{GAMMA_API_BASE}/events?slug={encoded}",
        f"{GAMMA_API_BASE}/events/slug/{encoded}",
    ]
    last_error = ""
    for url in urls:
        try:
            return read_json_url(url, timeout=14)
        except Exception as exc:
            last_error = str(exc)
    raise RuntimeError(last_error or "gamma_event_fetch_failed")


def read_json_url(url: str, timeout: int = 14) -> Dict[str, Any]:
    headers = {
        "User-Agent": HTTP_USER_AGENT,
        "Accept": "application/json",
    }
    if "polymarket" in url:
        headers["Origin"] = "https://polymarket.com"
    request = urllib.request.Request(
        url,
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, list):
        return {"events": payload}
    raise ValueError("JSON response was not object/list")


def top_market_bucket(snapshot: Dict[str, Any]) -> Tuple[str, Optional[float]]:
    outcomes = snapshot.get("outcomes") if isinstance(snapshot.get("outcomes"), list) else []
    pairs = [(str(row.get("bucket") or ""), safe_float(row.get("yes_price"))) for row in outcomes]
    pairs = [(bucket_text, price) for bucket_text, price in pairs if bucket_text and price is not None]
    if not pairs:
        return "", None
    pairs.sort(key=lambda item: item[1], reverse=True)
    return pairs[0]


def reconciliation_status(wu_entry: Dict[str, Any], market_snapshot: Dict[str, Any]) -> str:
    wu_ok = wu_entry.get("source_status") == "ok"
    market_ok = market_snapshot.get("source_status") == "ok"
    if wu_ok and market_ok:
        return "ok"
    if wu_ok or market_ok:
        return "partial"
    return "blocked"


def tmax_note(match: str, delta: Optional[float], wu: Dict[str, str]) -> str:
    if match == "yes":
        return "WU and archive bucket agree; still support-only until CLOB exists."
    if delta is None:
        return "WU final unavailable; do not use for settlement."
    return "WU and archive bucket diverge; confidence must be downgraded for market-facing decisions."


def tmin_note(segment: str) -> str:
    if segment == "morning_cold":
        return "Archive low occurred in the standard morning cold window; WU low final still required."
    if segment == "evening_cold":
        return "Archive low occurred in the evening; full-day Tmin logic is required."
    if segment == "daytime_low_unusual":
        return "Unusual daytime low; must be reviewed before using as market evidence."
    return "WU low final still required."


def bucket_match(a: Any, b: Any) -> str:
    left = clean(a)
    right = clean(b)
    if not left or not right:
        return "pending"
    return "yes" if left == right else "no"


def bucket(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return str(int(math.floor(number + 0.5)))


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def append_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        if not exists:
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "n/a", "None"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}"


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def evidence_fields() -> List[str]:
    return [
        "date",
        "city",
        "station",
        "market_type",
        "temperature_side",
        "local_window",
        "settlement_source",
        "settlement_final_c",
        "settlement_bucket",
        "archive_proxy_c",
        "archive_proxy_bucket",
        "archive_proxy_time_local",
        "archive_segment",
        "settlement_minus_archive_c",
        "bucket_match",
        "evidence_status",
        "trade_gate",
        "notes",
    ]


def market_snapshot_fields() -> List[str]:
    return [
        "fetched_at_utc",
        "date",
        "city",
        "station",
        "market_type",
        "snapshot_phase",
        "slug",
        "event_url",
        "bucket",
        "yes_price",
        "token_id",
        "raw_title",
        "active",
        "closed",
        "volume",
        "liquidity",
        "source_status",
        "error",
    ]


def daily_reconciliation_fields() -> List[str]:
    return [
        "fetched_at_utc",
        "date",
        "city",
        "station",
        "market_type",
        "temperature_side",
        "source_status",
        "wu_confirm_status",
        "wu_finalized",
        "wu_final_c",
        "wu_bucket",
        "archive_proxy_c",
        "archive_proxy_bucket",
        "archive_proxy_time_local",
        "archive_segment",
        "wu_minus_archive_c",
        "wu_archive_bucket_match",
        "polymarket_slug",
        "polymarket_status",
        "snapshot_phase",
        "market_top_bucket",
        "market_top_yes_price",
        "market_outcome_count",
        "trade_gate",
    ]


if __name__ == "__main__":
    main()
