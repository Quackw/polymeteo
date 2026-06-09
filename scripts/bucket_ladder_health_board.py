#!/usr/bin/env python3
"""Audit bucket/ladder visibility across the weather-core money path.

Read-only. This board does not approve live trading, change risk limits, or
send orders. It answers the "eyes" question for each city: does the core have a
probability surface, does the market quote the buckets we care about, did any
market bucket move without evidence coverage, and is the source layer usable?
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
MARKET_COVERAGE_JSON = ANALYSIS_DIR / "market_bucket_coverage_audit.json"
SOURCE_RECONCILIATION_JSON = ANALYSIS_DIR / "source_core_blocker_reconciliation_board.json"
SOURCE_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"

OUTPUT_JSON = ANALYSIS_DIR / "bucket_ladder_health_board.json"
OUTPUT_MD = ANALYSIS_DIR / "bucket_ladder_health_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "bucket_ladder_health_board.csv"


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


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def bucket_key(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def parse_probability_buckets(value: Any) -> set[int]:
    if not isinstance(value, Mapping):
        return set()
    out: set[int] = set()
    for key, raw_prob in value.items():
        bucket = bucket_key(key)
        prob = safe_float(raw_prob)
        if bucket is not None and prob is not None and prob > 0:
            out.add(bucket)
    return out


def parse_bucket_roles(value: Any) -> dict[int, Mapping[str, Any]]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[int, Mapping[str, Any]] = {}
    for key, role in value.items():
        bucket = bucket_key(key)
        if bucket is not None and isinstance(role, Mapping):
            out[bucket] = role
    return out


def critical_missing_quote_buckets(
    missing_buckets: list[int],
    bucket_roles: Mapping[int, Mapping[str, Any]],
    probabilities: Mapping[str, Any],
) -> list[int]:
    critical_roles = {
        "current_trace",
        "observed_day_max",
        "forecast_target",
        "next_threshold",
    }
    critical: list[int] = []
    for bucket in missing_buckets:
        role = bucket_roles.get(bucket, {})
        roles = {str(item) for item in role.get("roles") or []} if isinstance(role, Mapping) else set()
        probability = safe_float(probabilities.get(str(bucket)) if isinstance(probabilities, Mapping) else None) or 0.0
        if roles.intersection(critical_roles) or probability >= 0.12:
            critical.append(bucket)
    return critical


def city_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return str(row.get("icao") or "").upper(), str(row.get("local_date") or "")


def source_health(
    category: str,
    clearance_verdict: str = "",
    clearance_repair_status: str = "",
) -> tuple[str, str]:
    clearance_persisted = (
        clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
        and clearance_repair_status == "cleared_persisted"
    )
    if category in {"stale_clearance_current_source_block", "source_temp_trace_mismatch"}:
        if clearance_persisted:
            return "source_ok", "none"
        return "source_evidence_watch", "collect_source_evidence"
    if clearance_verdict in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
        return "source_ok", "none"
    if category == "runtime_repair_active":
        return "source_runtime_repair", "repair_source_runtime"
    if category == "clean_sample_collection":
        return "source_clean_sample_collection", "collect_clean_samples"
    if category in {
        "source_evidence_watch",
        "core_source_block_without_repair_lane",
    }:
        return "source_evidence_watch", "collect_source_evidence"
    if category == "clearance_ready":
        return "source_clearance_ready", "run_clearance_review"
    if category == "board_state_mismatch":
        return "source_board_mismatch", "refresh_board_state"
    if category in {"late_closeout_context", "late_not_source_repair"}:
        return "source_late_context", "lesson_only_late"
    if category in {"warning_not_money_source_block", "warning_not_brain_source_block"}:
        return "source_warning", "normal_watch_or_lesson"
    if category:
        return "source_review", "review_source_reconciliation"
    return "source_ok", "none"


def row_action(
    *,
    surface_status: str,
    quote_status: str,
    evidence_status: str,
    source_action_name: str,
    source_status: str,
    heating_path: str,
    missing_quote_buckets: list[int],
    critical_missing_quote_buckets: list[int],
    market_gap_buckets: list[int],
    current_date: bool,
) -> tuple[str, str, str]:
    if evidence_status == "market_gap":
        if not current_date:
            return (
                "P2",
                "backfill_market_bucket_coverage_lesson",
                f"historical market gap buckets {market_gap_buckets}; backfill as lesson, not current brain-quality blocker",
            )
        return (
            "P0",
            "repair_market_bucket_coverage",
            f"market moved buckets {market_gap_buckets}; add them to evidence/forward/task routing",
        )
    if source_action_name in {"repair_source_runtime", "refresh_board_state"}:
        return "P0", source_action_name, "source layer is the limiting gate for brain-quality visibility"
    if quote_status == "quote_missing":
        return (
            "P0",
            "repair_quote_coverage",
            f"missing market quotes for core buckets {missing_quote_buckets}",
        )
    if quote_status == "quote_date_gap":
        return (
            "P1",
            "refresh_current_market_quotes",
            "quote cache is fresh but still points to an older market date; wait for or refresh current-day market quotes",
        )
    if quote_status == "quote_partial":
        if not critical_missing_quote_buckets:
            return (
                "P2",
                "verify_noncritical_quote_coverage",
                f"partial quotes only miss non-critical tail buckets {missing_quote_buckets}; keep as quality cleanup",
            )
        return (
            "P1",
            "repair_partial_quote_coverage",
            f"partial market quotes; missing critical core buckets {critical_missing_quote_buckets}",
        )
    if quote_status == "quote_unknown" and surface_status == "surface_ok":
        if source_status == "source_late_context" or heating_path == "peak_locked":
            return (
                "P2",
                "verify_quote_coverage",
                "probability surface exists, but late-context quote bridge can wait for the next active window",
            )
        return (
            "P1",
            "verify_quote_coverage",
            "probability surface exists, but market quote bridge has no confirmed bucket quotes",
        )
    if source_action_name in {
        "collect_clean_samples",
        "collect_source_evidence",
        "run_clearance_review",
    }:
        if source_action_name == "collect_clean_samples" and surface_status == "surface_ok" and quote_status == "quote_ok":
            return (
                "P2",
                "watch_ok",
                "bucket surface and quote bridge are usable; sampling continues, but this is no longer an active visibility tail",
            )
        if heating_path == "peak_locked":
            return "P2", source_action_name, "source quality evidence remains useful, but peak-locked context no longer blocks current brain vision"
        return "P1", source_action_name, "source layer is the limiting gate for brain-quality visibility"
    if surface_status != "surface_ok":
        return "P1", "repair_probability_surface", "probability surface is missing or too narrow for full bucket vision"
    return "P2", "watch_ok", "surface, quote, evidence, and source coverage are usable"


def build_payload(
    *,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    market_coverage_json: Path = MARKET_COVERAGE_JSON,
    source_reconciliation_json: Path = SOURCE_RECONCILIATION_JSON,
    source_clearance_json: Path = SOURCE_CLEARANCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    probability_rows = rows(read_json(bucket_probability_json))
    cvm_rows = rows(read_json(core_vs_market_json))
    market_gap_rows = rows(read_json(market_coverage_json))
    source_rows = rows(read_json(source_reconciliation_json))
    clearance_by_icao = {
        str(row.get("icao") or "").upper(): row for row in rows(read_json(source_clearance_json)) if str(row.get("icao") or "")
    }

    surface: dict[tuple[str, str], dict[str, Any]] = {}
    latest_surface_date_by_icao: dict[str, str] = {}
    for row in probability_rows:
        key = city_key(row)
        if not key[0]:
            continue
        if key[1]:
            latest_surface_date_by_icao[key[0]] = max(latest_surface_date_by_icao.get(key[0], ""), key[1])
        buckets = parse_probability_buckets(row.get("probabilities"))
        bucket_roles = parse_bucket_roles(row.get("bucket_roles"))
        surface[key] = {
            "icao": key[0],
            "city": row.get("city"),
            "local_date": key[1],
            "market_unit": row.get("market_unit"),
            "probability_buckets": sorted(buckets),
            "probabilities": row.get("probabilities") if isinstance(row.get("probabilities"), Mapping) else {},
            "bucket_roles": bucket_roles,
            "bucket_posture": row.get("bucket_posture"),
            "core_confidence": row.get("core_confidence"),
            "heating_path": row.get("heating_path"),
        }

    quote_present: dict[tuple[str, str], set[int]] = defaultdict(set)
    quote_missing: dict[tuple[str, str], set[int]] = defaultdict(set)
    quote_date_gap: dict[tuple[str, str], set[int]] = defaultdict(set)
    quote_cache_latest_dates: dict[tuple[str, str], str] = {}
    cvm_verdicts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    for row in cvm_rows:
        key = city_key(row)
        bucket = bucket_key(row.get("bucket"))
        if not key[0] or bucket is None:
            continue
        verdict = str(row.get("market_verdict") or "")
        cvm_verdicts[key][verdict] += 1
        latest_quote_date = str(row.get("quote_cache_latest_date") or "")
        if latest_quote_date:
            quote_cache_latest_dates[key] = max(quote_cache_latest_dates.get(key, ""), latest_quote_date)
        if verdict in {"missing_market_quote", "missing_market_price"}:
            quote_missing[key].add(bucket)
        elif verdict == "market_quote_date_gap":
            quote_date_gap[key].add(bucket)
        elif row.get("market_yes_price") is not None or row.get("market_no_price") is not None:
            quote_present[key].add(bucket)

    market_gaps: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in market_gap_rows:
        key = city_key(row)
        if key[0]:
            market_gaps[key].append(row)

    source_by_icao: dict[str, Mapping[str, Any]] = {
        str(row.get("icao") or "").upper(): row for row in source_rows if str(row.get("icao") or "")
    }

    all_keys = set(surface) | set(quote_present) | set(quote_missing) | set(quote_date_gap) | set(market_gaps)
    icaos_with_dated_rows = {key[0] for key in all_keys}
    for row in source_rows:
        icao = str(row.get("icao") or "").upper()
        if icao and icao not in icaos_with_dated_rows:
            all_keys.add((icao, str(row.get("local_date") or "")))

    out_rows: list[dict[str, Any]] = []
    generated_date = str((generated_at_utc or now_utc())[:10])
    for key in sorted(all_keys):
        icao, local_date = key
        surface_info = surface.get(key, {})
        source_row = source_by_icao.get(icao, {})
        clearance_row = clearance_by_icao.get(icao) or {}
        clearance_verdict = str(clearance_row.get("clearance_verdict") or source_row.get("clearance_verdict") or "")
        clearance_repair_status = str(clearance_row.get("repair_status") or "")
        source_status, source_action_name = source_health(
            str(source_row.get("category") or ""),
            clearance_verdict,
            clearance_repair_status,
        )
        probability_buckets = list(surface_info.get("probability_buckets") or [])
        missing_buckets = sorted(quote_missing.get(key, set()))
        present_buckets = sorted(quote_present.get(key, set()))
        date_gap_buckets = sorted(quote_date_gap.get(key, set()))
        if probability_buckets and (present_buckets or missing_buckets) and not date_gap_buckets:
            expected_missing = sorted(set(probability_buckets) - set(present_buckets) - set(missing_buckets))
            missing_buckets = sorted(set(missing_buckets) | set(expected_missing))
        gap_buckets = sorted(
            {
                bucket
                for row in market_gaps.get(key, [])
                if (bucket := bucket_key(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))) is not None
            }
        )
        critical_missing = critical_missing_quote_buckets(
            missing_buckets,
            surface_info.get("bucket_roles") or {},
            surface_info.get("probabilities") or {},
        )
        quote_coverage_scope = "critical_gap" if critical_missing else ("tail_gap" if missing_buckets else "complete")

        if not probability_buckets:
            surface_status = "surface_missing"
        elif len(probability_buckets) < 3:
            surface_status = "surface_narrow"
        else:
            surface_status = "surface_ok"

        if date_gap_buckets and not present_buckets and not missing_buckets:
            quote_status = "quote_date_gap"
        elif missing_buckets and present_buckets:
            quote_status = "quote_partial"
        elif missing_buckets:
            quote_status = "quote_missing"
        elif present_buckets:
            quote_status = "quote_ok"
        else:
            quote_status = "quote_unknown"

        evidence_status = "market_gap" if gap_buckets else "evidence_ok"
        latest_surface_date = latest_surface_date_by_icao.get(icao, "")
        is_current_gap = bool(local_date and local_date >= generated_date)
        if latest_surface_date and local_date and local_date < latest_surface_date:
            is_current_gap = False
        priority, action, detail = row_action(
            surface_status=surface_status,
            quote_status=quote_status,
            evidence_status=evidence_status,
            source_action_name=source_action_name,
            source_status=source_status,
            heating_path=str(surface_info.get("heating_path") or ""),
            missing_quote_buckets=missing_buckets,
            critical_missing_quote_buckets=critical_missing,
            market_gap_buckets=gap_buckets,
            current_date=is_current_gap,
        )
        display_source_status = source_status
        if action == "watch_ok" and source_status == "source_clean_sample_collection":
            display_source_status = "source_ok"
        health = "healthy" if action == "watch_ok" else action
        out_rows.append(
            {
                "priority": priority,
                "icao": icao,
                "city": surface_info.get("city") or source_row.get("city"),
                "local_date": local_date,
                "market_unit": surface_info.get("market_unit"),
                "surface_status": surface_status,
                "quote_status": quote_status,
                "quote_date_gap_buckets": date_gap_buckets,
                "quote_cache_latest_date": quote_cache_latest_dates.get(key),
                "evidence_status": evidence_status,
                "source_status": display_source_status,
                "ladder_health": health,
                "action": action,
                "detail": detail,
                "probability_buckets": probability_buckets,
                "quote_present_buckets": present_buckets,
                "missing_quote_buckets": missing_buckets,
                "critical_missing_quote_buckets": critical_missing,
                "quote_coverage_scope": quote_coverage_scope,
                "market_gap_buckets": gap_buckets,
                "market_gap_rows": len(market_gaps.get(key, [])),
                "cvm_verdicts": dict(cvm_verdicts.get(key, Counter())),
                "source_category": source_row.get("category"),
                "source_clearance_verdict": clearance_verdict or None,
                "latest_surface_date": latest_surface_date or None,
                "core_confidence": surface_info.get("core_confidence"),
                "bucket_posture": surface_info.get("bucket_posture"),
                "heating_path": surface_info.get("heating_path"),
                "money_allowed_by_this_report": False,
            }
        )

    order = {"P0": 0, "P1": 1, "P2": 2}
    out_rows.sort(key=lambda row: (order.get(str(row.get("priority")), 9), str(row.get("action")), str(row.get("icao"))))
    by_action = Counter(str(row.get("action")) for row in out_rows)
    by_surface = Counter(str(row.get("surface_status")) for row in out_rows)
    by_quote = Counter(str(row.get("quote_status")) for row in out_rows)
    by_evidence = Counter(str(row.get("evidence_status")) for row in out_rows)
    by_source = Counter(str(row.get("source_status")) for row in out_rows)
    active_rows = [row for row in out_rows if row.get("priority") in {"P0", "P1"}]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "bucket_ladder_health_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "p0_rows": sum(1 for row in out_rows if row.get("priority") == "P0"),
            "p1_rows": sum(1 for row in out_rows if row.get("priority") == "P1"),
            "by_action": dict(by_action),
            "by_surface_status": dict(by_surface),
            "by_quote_status": dict(by_quote),
            "by_evidence_status": dict(by_evidence),
            "by_source_status": dict(by_source),
            "quote_coverage_repair_icaos": sorted({row["icao"] for row in out_rows if row.get("action") in {"repair_quote_coverage", "repair_partial_quote_coverage"}}),
            "noncritical_quote_cleanup_icaos": sorted({row["icao"] for row in out_rows if row.get("action") == "verify_noncritical_quote_coverage"}),
            "market_gap_repair_icaos": sorted({row["icao"] for row in out_rows if row.get("action") == "repair_market_bucket_coverage"}),
            "historical_market_gap_lesson_icaos": sorted({row["icao"] for row in out_rows if row.get("action") == "backfill_market_bucket_coverage_lesson"}),
            "source_runtime_repair_icaos": sorted({row["icao"] for row in active_rows if row.get("source_status") == "source_runtime_repair"}),
            "clean_sample_icaos": sorted({row["icao"] for row in active_rows if row.get("source_status") == "source_clean_sample_collection"}),
            "top_actions": [
                {
                    "priority": row.get("priority"),
                    "icao": row.get("icao"),
                    "action": row.get("action"),
                    "detail": row.get("detail"),
                }
                for row in out_rows[:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "bucket_probability_json": str(bucket_probability_json),
            "core_vs_market_json": str(core_vs_market_json),
            "market_coverage_json": str(market_coverage_json),
            "source_reconciliation_json": str(source_reconciliation_json),
            "source_clearance_json": str(source_clearance_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Bucket Ladder Health Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only bucket/ladder visibility audit**. Quality-only: no orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- P0/P1 rows: **{summary.get('p0_rows')} / {summary.get('p1_rows')}**",
        f"- Quote coverage repair: `{summary.get('quote_coverage_repair_icaos')}`",
        f"- Market gap repair: `{summary.get('market_gap_repair_icaos')}`",
        f"- Source runtime repair: `{summary.get('source_runtime_repair_icaos')}`",
        "",
        "| Priority | ICAO | City | Surface | Quote | Evidence | Source | Action | Detail |",
        "|---|---:|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {priority} | `{icao}` | {city} | {surface} | {quote} | {evidence} | {source} | {action} | {detail} |".format(
                    priority=row.get("priority"),
                    icao=row.get("icao"),
                    city=row.get("city"),
                    surface=row.get("surface_status"),
                    quote=row.get("quote_status"),
                    evidence=row.get("evidence_status"),
                    source=row.get("source_status"),
                    action=row.get("action"),
                    detail=row.get("detail"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "icao",
    "city",
    "local_date",
    "surface_status",
    "quote_status",
    "evidence_status",
    "source_status",
    "ladder_health",
    "action",
    "detail",
    "probability_buckets",
    "quote_present_buckets",
    "missing_quote_buckets",
    "critical_missing_quote_buckets",
    "quote_coverage_scope",
    "market_gap_buckets",
    "source_category",
    "source_clearance_verdict",
]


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


def run_bucket_ladder_health_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_bucket_ladder_health_board()
    summary = payload["summary"]
    print(
        "bucket_ladder_health_board "
        f"rows={summary.get('rows')} p0={summary.get('p0_rows')} "
        f"quote_repair={summary.get('quote_coverage_repair_icaos')} "
        f"market_gap={summary.get('market_gap_repair_icaos')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
