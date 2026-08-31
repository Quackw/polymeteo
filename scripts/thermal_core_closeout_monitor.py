#!/usr/bin/env python3
"""Closeout monitor for thermal-core shadow candidates.

Read-only: this script never places orders and never changes live flags.  It
turns thermal-core candidates into reviewable lessons so the operator can see
which classes are actually working after daily settlement/fact closeout.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_thermal_core import infer_market_unit, market_bucket_for_c, safe_float  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import (  # noqa: E402
    closeout_key,
    closeout_map_from_no_avoid,
    read_json,
)
from scripts.micro_live_closeout_resolver import load_closeout_review_facts  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
THERMAL_CANDIDATE_JSON = ANALYSIS_DIR / "thermal_core_candidate_generator.json"
THERMAL_QUOTE_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
THERMAL_LIVE_REVIEW_JSON = ANALYSIS_DIR / "thermal_core_live_review.json"
SHADOW_FIREHOSE_JSONL = data_file("shadow_learning_firehose.jsonl")
NO_AVOID_CLOSEOUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_no_avoid_closeout.json"
SOURCE_CLOSEOUT_AUDIT_JSONL = data_file("source_closeout_audit.jsonl")
DAY_MAX_REGRESSION_AUDIT_JSONL = data_file("day_max_regression_audit.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_closeout_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_closeout_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_closeout_monitor.csv"

THERMAL_LEARNING_PREFIX = "THERMAL_CORE_"
THERMAL_LABELS = {
    "post_peak_upper_NO",
    "confirmed_bucket_lag",
    "fast_warm_breakout",
    "source_conflict_block",
    "wrong_bucket_NO_watch",
}
WIN_OUTCOMES = {"YES_win", "NO_win"}
LOSS_OUTCOMES = {"YES_lose", "NO_lose"}
STATION_ALIASES = {
    "LFPG": "LFPB",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def parse_date(value: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


def normalize_bucket(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if math.isclose(parsed, round(parsed), abs_tol=1e-9):
        return float(int(round(parsed)))
    return round(parsed, 3)


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return STATION_ALIASES.get(code, code)


def thermal_label(row: Mapping[str, Any]) -> str:
    label = str(row.get("thermal_core_label") or "").strip()
    if label:
        return label
    learning = str(row.get("learning_class") or "")
    if learning.startswith(THERMAL_LEARNING_PREFIX):
        return learning.removeprefix(THERMAL_LEARNING_PREFIX)
    strategy_code = str(row.get("strategy_code") or "")
    if strategy_code.startswith(THERMAL_LEARNING_PREFIX):
        return strategy_code.removeprefix(THERMAL_LEARNING_PREFIX)
    return ""


def is_thermal_row(row: Mapping[str, Any]) -> bool:
    label = thermal_label(row)
    return label in THERMAL_LABELS or str(row.get("strategy_code") or "").startswith(THERMAL_LEARNING_PREFIX)


def candidate_key(row: Mapping[str, Any]) -> Optional[tuple[str, str, float, str, str]]:
    icao = normalize_icao(row.get("icao"))
    local_date = str(row.get("local_date") or row.get("target_local_date") or "").strip()
    bucket = normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label"))
    side = str(row.get("shadow_closeout_side") or row.get("side") or "").strip().upper()
    label = thermal_label(row)
    if not icao or not local_date or bucket is None or side not in {"YES", "NO"} or not label:
        return None
    return icao, local_date, bucket, side, label


def official_settlement_yes(
    row: Mapping[str, Any],
    closeouts: Mapping[tuple[str, str, float], Mapping[str, Any]],
) -> Optional[bool]:
    key = closeout_key(row)
    if key is None:
        return None
    closeout = closeouts.get(key)
    if not closeout:
        return None
    outcome = str(closeout.get("outcome") or "")
    if outcome == "NO_lose":
        return True
    if outcome == "NO_win_real":
        return False
    if outcome == "pending":
        return None
    return None


def outcome_from_settlement_yes(side: str, settlement_yes: bool) -> str:
    if side == "YES":
        return "YES_win" if settlement_yes else "YES_lose"
    return "NO_lose" if settlement_yes else "NO_win"


def resolve_from_fact(
    row: Mapping[str, Any],
    facts: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[str, Optional[str], Optional[Mapping[str, Any]], Optional[float], Optional[float]]:
    icao = normalize_icao(row.get("icao"))
    local_date = str(row.get("local_date") or row.get("target_local_date") or "").strip()
    side = str(row.get("shadow_closeout_side") or row.get("side") or "").strip().upper()
    bucket = normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label"))
    if not icao or not local_date or side not in {"YES", "NO"} or bucket is None:
        return "missing_contract_context", None, None, None, None

    fact = facts.get((icao, local_date))
    if not fact:
        return "pending_closeout", None, None, None, None

    actual_max_c = safe_float(fact.get("actual_max_c"))
    unit = str(row.get("market_unit") or row.get("bucket_unit") or infer_market_unit(icao, bucket) or "C").upper()
    actual_bucket = market_bucket_for_c(actual_max_c, unit) if actual_max_c is not None else None
    if actual_bucket is None:
        return "pending_closeout", None, fact, actual_max_c, None

    settlement_yes = math.isclose(float(actual_bucket), float(bucket), abs_tol=0.05)
    return (
        "resolved_from_local_daily_fact",
        outcome_from_settlement_yes(side, settlement_yes),
        fact,
        actual_max_c,
        float(actual_bucket),
    )


def resolve_candidate(
    row: Mapping[str, Any],
    *,
    closeouts: Mapping[tuple[str, str, float], Mapping[str, Any]],
    facts: Mapping[tuple[str, str], Mapping[str, Any]],
    reference_date: date,
) -> dict[str, Any]:
    key = candidate_key(row)
    label = thermal_label(row)
    side = str(row.get("shadow_closeout_side") or row.get("side") or "").strip().upper()
    local_date = str(row.get("local_date") or row.get("target_local_date") or "").strip()
    candidate_date = parse_date(local_date)
    base = {
        "label": label or "unknown",
        "timestamp_utc": row.get("timestamp_utc") or row.get("source_timestamp_utc") or row.get("generated_at_utc"),
        "icao": normalize_icao(row.get("icao")),
        "source_icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": local_date,
        "bucket_c": normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit") or infer_market_unit(row.get("icao"), row.get("bucket_c")),
        "side": side,
        "price": safe_float(row.get("price") if row.get("price") is not None else row.get("fresh_price")),
        "yes_probability": safe_float(row.get("yes_probability") if row.get("yes_probability") is not None else row.get("fresh_yes_price")),
        "no_price": safe_float(row.get("no_price") if row.get("no_price") is not None else row.get("fresh_no_price")),
        "priority_score": safe_float(row.get("priority_score")),
        "thermal_core_class": row.get("thermal_core_class"),
        "thermal_core_points": row.get("thermal_core_points"),
        "thermal_core_warm_rate_60m_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "thermal_core_peak_local": row.get("thermal_core_peak_local"),
        "source": row.get("source"),
        "strategy_code": row.get("strategy_code"),
        "scanner_block_reason": row.get("scanner_block_reason"),
    }
    if key is None:
        return {**base, "status": "missing_contract_context", "outcome": None, "resolution_basis": None}
    if candidate_date is None:
        return {**base, "status": "missing_contract_context", "outcome": None, "resolution_basis": None}
    if candidate_date >= reference_date:
        return {**base, "status": "pending_closeout", "outcome": None, "resolution_basis": "open_or_current_day"}

    settlement_yes = official_settlement_yes(row, closeouts)
    if settlement_yes is not None:
        outcome = outcome_from_settlement_yes(side, settlement_yes)
        return {
            **base,
            "status": "win" if outcome in WIN_OUTCOMES else "loss",
            "outcome": outcome,
            "resolution_basis": "joined_no_avoid_closeout",
            "settlement_yes": settlement_yes,
        }

    status, outcome, fact, actual_max_c, actual_bucket = resolve_from_fact(row, facts)
    if status != "resolved_from_local_daily_fact":
        return {**base, "status": status, "outcome": outcome, "resolution_basis": None}
    return {
        **base,
        "status": "win" if outcome in WIN_OUTCOMES else "loss",
        "outcome": outcome,
        "resolution_basis": status,
        "actual_max_c": actual_max_c,
        "actual_market_bucket": actual_bucket,
        "official_settlement": False,
        "fact_source": fact.get("source") if isinstance(fact, Mapping) else None,
    }


def recommendation(closed: int, wins: int, losses: int, pending: int, missing: int) -> str:
    win_rate = wins / closed if closed else None
    if closed >= 25 and win_rate is not None and win_rate >= 0.65:
        return "promotion_review_candidate"
    if closed >= 8 and win_rate is not None and win_rate >= 0.65:
        return "shadow_priority"
    if closed >= 5 and win_rate is not None and win_rate >= 0.75:
        return "shadow_watchlist"
    if closed >= 8 and win_rate is not None and win_rate <= 0.45:
        return "reject_or_tighten"
    if pending:
        return "pending_closeout"
    if missing:
        return "needs_contract_context"
    return "collect_more"


def build_groups(rows: Sequence[Mapping[str, Any]], group_field: str) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        group_key = str(row.get(group_field) or "")
        item = groups.setdefault(
            group_key,
            {
                group_field: group_key,
                "unique_candidates": 0,
                "closed": 0,
                "wins": 0,
                "losses": 0,
                "pending": 0,
                "missing_contract_context": 0,
                "other": 0,
            },
        )
        if group_field == "icao":
            item["city"] = row.get("city") or item.get("city")
        item["unique_candidates"] += 1
        status = str(row.get("status") or "")
        if status == "win":
            item["closed"] += 1
            item["wins"] += 1
        elif status == "loss":
            item["closed"] += 1
            item["losses"] += 1
        elif status == "pending_closeout":
            item["pending"] += 1
        elif status == "missing_contract_context":
            item["missing_contract_context"] += 1
        else:
            item["other"] += 1

    output = []
    for item in groups.values():
        closed = int(item["closed"])
        wins = int(item["wins"])
        item["win_rate"] = round(wins / closed, 4) if closed else None
        item["recommendation"] = recommendation(
            closed,
            wins,
            int(item["losses"]),
            int(item["pending"]),
            int(item["missing_contract_context"]),
        )
        output.append(item)
    output.sort(
        key=lambda row: (
            {
                "promotion_review_candidate": 0,
                "shadow_priority": 1,
                "shadow_watchlist": 2,
                "pending_closeout": 3,
                "collect_more": 4,
                "needs_contract_context": 5,
                "reject_or_tighten": 6,
            }.get(str(row.get("recommendation")), 9),
            -(row.get("closed") or 0),
            -(row.get("win_rate") or 0.0),
            -(row.get("unique_candidates") or 0),
        )
    )
    return output


def collect_candidate_rows(*payloads: Any, firehose_rows: Iterable[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    dedup: dict[tuple[str, str, float, str, str], dict[str, Any]] = {}
    for payload in payloads:
        for row in rows_from_payload(payload):
            if not is_thermal_row(row):
                continue
            key = candidate_key(row)
            if key is None:
                continue
            dedup.setdefault(key, dict(row))
    for row in firehose_rows:
        if not is_thermal_row(row):
            continue
        key = candidate_key(row)
        if key is None:
            continue
        dedup.setdefault(key, dict(row))
    return list(dedup.values())


def load_source_closeout_audit_facts(path: Path = SOURCE_CLOSEOUT_AUDIT_JSONL) -> dict[tuple[str, str], dict[str, Any]]:
    facts: dict[tuple[str, str], dict[str, Any]] = {}
    latest_ts: dict[tuple[str, str], str] = {}
    for row in iter_jsonl(path):
        if str(row.get("audit_status") or "").strip() != "finalized":
            continue
        if row.get("has_day_max") is False:
            continue
        icao = normalize_icao(row.get("icao"))
        local_date = str(row.get("date_local") or row.get("local_date") or "").strip()
        actual_max = safe_float(row.get("day_max"))
        if not icao or not local_date or actual_max is None:
            continue
        key = (icao, local_date)
        timestamp = str(row.get("timestamp_utc") or "")
        if key in latest_ts and timestamp < latest_ts[key]:
            continue
        latest_ts[key] = timestamp
        facts[key] = {
            "icao": icao,
            "source_icao": str(row.get("icao") or "").strip().upper(),
            "local_date": local_date,
            "actual_max_c": actual_max,
            "actual_bucket_c": None,
            "obs_count": None,
            "regime": row.get("day_state") or "",
            "source": str(path),
            "source_layer": "source_closeout_audit",
            "timestamp_utc": timestamp,
            "closeout_mode": bool(row.get("closeout_mode")),
            "verification_quality_grade": row.get("verification_quality_grade"),
        }
    return facts


def load_day_max_regression_audit_facts(
    path: Path = DAY_MAX_REGRESSION_AUDIT_JSONL,
) -> dict[tuple[str, str], dict[str, Any]]:
    facts: dict[tuple[str, str], dict[str, Any]] = {}
    counts: Counter[tuple[str, str]] = Counter()
    latest_ts: dict[tuple[str, str], str] = {}
    latest_time_local: dict[tuple[str, str], str] = {}
    max_values: dict[tuple[str, str], float] = {}

    for row in iter_jsonl(path):
        icao = normalize_icao(row.get("icao"))
        local_date = str(row.get("date") or row.get("date_local") or row.get("local_date") or "").strip()
        actual_max = safe_float(row.get("saved_max"))
        if actual_max is None:
            actual_max = safe_float(row.get("candidate_max"))
        if not icao or not local_date or actual_max is None:
            continue

        key = (icao, local_date)
        counts[key] += 1
        timestamp = str(row.get("timestamp_utc") or "")
        if key not in latest_ts or timestamp >= latest_ts[key]:
            latest_ts[key] = timestamp
            latest_time_local[key] = str(row.get("saved_time_local") or "")
        if key not in max_values or float(actual_max) > max_values[key]:
            max_values[key] = float(actual_max)

    for key, actual_max in max_values.items():
        icao, local_date = key
        facts[key] = {
            "icao": icao,
            "source_icao": icao,
            "local_date": local_date,
            "actual_max_c": actual_max,
            "actual_bucket_c": None,
            "obs_count": counts[key],
            "regime": "",
            "source": str(path),
            "source_layer": "day_max_regression_audit_fallback",
            "timestamp_utc": latest_ts.get(key, ""),
            "day_max_time_local": latest_time_local.get(key, ""),
            "closeout_mode": True,
            "verification_quality_grade": "C",
        }
    return facts


def load_thermal_closeout_facts() -> dict[tuple[str, str], Mapping[str, Any]]:
    facts = load_closeout_review_facts()
    # The warming-speed daily CSV may lag the latest intraday closeout audit by
    # one or two days.  The source closeout audit is read-only, finalized, and
    # already records the day max used by the runtime truth-path guard, so it is
    # a better closeout source for yesterday's thermal-core lessons.
    fallback_facts = load_day_max_regression_audit_facts()
    for key, fact in fallback_facts.items():
        facts.setdefault(key, fact)
    facts.update(load_source_closeout_audit_facts())
    return facts


def build_monitor(
    *,
    candidate_rows: Sequence[Mapping[str, Any]],
    closeout_payload: Mapping[str, Any],
    daily_facts: Optional[Mapping[tuple[str, str], Mapping[str, Any]]] = None,
    reference_date: Optional[date] = None,
) -> dict[str, Any]:
    closeouts = closeout_map_from_no_avoid(closeout_payload)
    facts = daily_facts if daily_facts is not None else load_thermal_closeout_facts()
    ref_date = reference_date or datetime.now(timezone.utc).date()
    resolved = [
        resolve_candidate(row, closeouts=closeouts, facts=facts, reference_date=ref_date)
        for row in candidate_rows
        if is_thermal_row(row)
    ]
    status_counts = Counter(str(row.get("status") or "unknown") for row in resolved)
    outcome_counts = Counter(str(row.get("outcome") or "pending") for row in resolved)
    return {
        "unique_candidates": len(resolved),
        "by_status": dict(status_counts.most_common()),
        "by_outcome": dict(outcome_counts.most_common()),
        "closed": status_counts.get("win", 0) + status_counts.get("loss", 0),
        "wins": status_counts.get("win", 0),
        "losses": status_counts.get("loss", 0),
        "groups": build_groups(resolved, "label"),
        "city_groups": build_groups(resolved, "icao"),
        "rows": sorted(
            resolved,
            key=lambda row: (
                str(row.get("local_date") or ""),
                str(row.get("icao") or ""),
                str(row.get("label") or ""),
                float(row.get("bucket_c") or 0.0),
                str(row.get("side") or ""),
            ),
        ),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Closeout Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: this is a learning/closeout report, not a trading switch.",
        "",
        "## Summary",
        "",
        f"- Unique thermal candidates: **{summary.get('unique_candidates', 0)}**",
        f"- Closed W/L: **{summary.get('wins', 0)}/{summary.get('losses', 0)}**",
        f"- By status: `{summary.get('by_status')}`",
        f"- By outcome: `{summary.get('by_outcome')}`",
        "",
        "## Classes",
        "",
        "| Recommendation | Class | Unique | Closed | W/L | Pending | Missing | Win rate |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("groups") or []:
        wr = row.get("win_rate")
        wr_text = "n/a" if wr is None else f"{float(wr) * 100:.1f}%"
        lines.append(
            "| {rec} | {label} | {unique} | {closed} | {wins}/{losses} | {pending} | {missing} | {wr} |".format(
                rec=row.get("recommendation"),
                label=row.get("label"),
                unique=row.get("unique_candidates"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                pending=row.get("pending"),
                missing=row.get("missing_contract_context"),
                wr=wr_text,
            )
        )
    lines.extend(["", "## Open / Pending Rows", ""])
    pending = [row for row in payload.get("rows") or [] if row.get("status") not in {"win", "loss"}]
    if not pending:
        lines.append("- No pending thermal-core rows.")
    else:
        lines.append("| Date | City | Class | Side | Bucket | Status | Reason |")
        lines.append("|---|---|---|---|---:|---|---|")
        for row in pending[:20]:
            lines.append(
                "| {date} | {city}/{icao} | {label} | {side} | {bucket}{unit} | {status} | {reason} |".format(
                    date=row.get("local_date"),
                    city=row.get("city") or "",
                    icao=row.get("icao"),
                    label=row.get("label"),
                    side=row.get("side"),
                    bucket=row.get("bucket_c"),
                    unit=row.get("market_unit") or "",
                    status=row.get("status"),
                    reason=row.get("resolution_basis") or row.get("scanner_block_reason") or "",
                )
            )
        if len(pending) > 20:
            lines.append(f"- Plus {len(pending) - 20} more pending rows in JSON/CSV.")
    lines.extend(
        [
            "",
            "## Next Actions",
            "",
            "- Keep YES thermal classes in shadow until they have closed samples.",
            "- Promote only class/city pairs with stable closed win rate and clean settlement source.",
            "- If rows stay pending after the market date, refresh daily closeout facts before touching live gates.",
            "",
        ]
    )
    return "\n".join(lines)


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    fieldnames = [
        "label",
        "timestamp_utc",
        "icao",
        "city",
        "local_date",
        "bucket_c",
        "market_unit",
        "side",
        "price",
        "yes_probability",
        "no_price",
        "priority_score",
        "status",
        "outcome",
        "resolution_basis",
        "actual_max_c",
        "actual_market_bucket",
        "thermal_core_class",
        "thermal_core_points",
        "thermal_core_warm_rate_60m_c_h",
        "thermal_core_peak_local",
        "source",
        "strategy_code",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def build_payload(
    *,
    thermal_candidate_json: Path = THERMAL_CANDIDATE_JSON,
    thermal_quote_json: Path = THERMAL_QUOTE_JSON,
    thermal_live_review_json: Path = THERMAL_LIVE_REVIEW_JSON,
    shadow_firehose_jsonl: Path = SHADOW_FIREHOSE_JSONL,
    no_avoid_closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    generated_at_utc: Optional[str] = None,
    reference_date: Optional[date] = None,
) -> dict[str, Any]:
    candidate_payload = read_json(thermal_candidate_json, {})
    quote_payload = read_json(thermal_quote_json, {})
    review_payload = read_json(thermal_live_review_json, {})
    closeout_payload = read_json(no_avoid_closeout_json, {})
    rows = collect_candidate_rows(
        candidate_payload,
        quote_payload,
        review_payload,
        firehose_rows=iter_jsonl(shadow_firehose_jsonl),
    )
    monitor = build_monitor(
        candidate_rows=rows,
        closeout_payload=closeout_payload if isinstance(closeout_payload, Mapping) else {},
        reference_date=reference_date,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_closeout_monitor_read_only",
        "source_paths": {
            "thermal_candidate_json": str(thermal_candidate_json),
            "thermal_quote_json": str(thermal_quote_json),
            "thermal_live_review_json": str(thermal_live_review_json),
            "shadow_firehose": str(shadow_firehose_jsonl),
            "no_avoid_closeout": str(no_avoid_closeout_json),
        },
        "summary": {
            "unique_candidates": monitor["unique_candidates"],
            "by_status": monitor["by_status"],
            "by_outcome": monitor["by_outcome"],
            "closed": monitor["closed"],
            "wins": monitor["wins"],
            "losses": monitor["losses"],
        },
        "groups": monitor["groups"],
        "city_groups": monitor["city_groups"],
        "rows": monitor["rows"],
    }


def run_thermal_core_closeout_monitor(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_thermal_core_closeout_monitor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_closeout_monitor "
        f"unique={summary.get('unique_candidates')} "
        f"closed={summary.get('closed')} "
        f"wins={summary.get('wins')} "
        f"losses={summary.get('losses')} "
        f"status={summary.get('by_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
