#!/usr/bin/env python3
"""Resolve micro-live pending/missing closeouts from local weather facts.

This report is read-only: it does not rewrite the micro-live journal and does
not mark Polymarket settlement as official. It converts available daily max
facts into operator closeout candidates so promotion/autopsy work can separate
"still open" from "we have enough local evidence to review".
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR, data_file


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
WARMING_DAILY_CSV = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_daily.csv"
DAY_STATE_JSON = BASE_DIR / "data" / "day_state.json"
SOURCE_CLOSEOUT_AUDIT_JSONL = data_file("source_closeout_audit.jsonl")
DAY_MAX_REGRESSION_AUDIT_JSONL = data_file("day_max_regression_audit.jsonl")
OUTPUT_JSON = ANALYSIS_DIR / "micro_live_closeout_resolver.json"
OUTPUT_MD = ANALYSIS_DIR / "micro_live_closeout_resolver.md"
OPEN_OUTCOMES = {"pending", "missing_closeout"}
WIN_OUTCOMES = {"NO_win", "YES_win"}
LOSS_OUTCOMES = {"NO_lose", "YES_lose"}
ICAO_ALIASES = {
    "LFPG": "LFPB",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return ICAO_ALIASES.get(code, code)


def iter_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return rows
    return rows


def parse_date(value: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


def bucket_round(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if parsed >= 0:
        return float(math.floor(parsed + 0.5))
    return float(math.ceil(parsed - 0.5))


def load_daily_facts(path: Path = WARMING_DAILY_CSV) -> Dict[Tuple[str, str], Dict[str, Any]]:
    facts: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if not path.exists():
        return facts
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            icao = str(row.get("icao") or "").strip().upper()
            local_date = str(row.get("local_date") or "").strip()
            actual_max = safe_float(row.get("daily_max_c"))
            if not icao or not local_date or actual_max is None:
                continue
            facts[(icao, local_date)] = {
                "icao": icao,
                "local_date": local_date,
                "actual_max_c": actual_max,
                "actual_bucket_c": bucket_round(actual_max),
                "obs_count": int(float(row.get("obs_count") or 0)),
                "regime": row.get("regime") or "",
                "source": str(path),
            }
    return facts


def load_day_state_facts(path: Path = DAY_STATE_JSON) -> Dict[Tuple[str, str], Dict[str, Any]]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {}
    facts: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for icao_raw, row in payload.items():
        if not isinstance(row, Mapping):
            continue
        icao = normalize_icao(icao_raw or row.get("icao"))
        local_date = str(row.get("date") or row.get("local_date") or "").strip()
        actual_max = safe_float(row.get("day_max"))
        if not icao or not local_date or actual_max is None:
            continue
        facts[(icao, local_date)] = {
            "icao": icao,
            "local_date": local_date,
            "actual_max_c": actual_max,
            "actual_bucket_c": bucket_round(actual_max),
            "obs_count": None,
            "regime": ((row.get("last_day_state_info") or {}).get("state") if isinstance(row.get("last_day_state_info"), Mapping) else "")
            or "",
            "source": str(path),
            "day_max_time_local": row.get("day_max_time_local"),
            "closeout_mode": bool(
                isinstance(row.get("last_day_state_info"), Mapping)
                and row["last_day_state_info"].get("state") == "PEAK_LOCKED"
            ),
        }
    return facts


def load_source_closeout_audit_facts(path: Path = SOURCE_CLOSEOUT_AUDIT_JSONL) -> Dict[Tuple[str, str], Dict[str, Any]]:
    facts: Dict[Tuple[str, str], Dict[str, Any]] = {}
    latest_ts: Dict[Tuple[str, str], str] = {}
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
            "actual_bucket_c": bucket_round(actual_max),
            "obs_count": None,
            "regime": row.get("day_state") or "",
            "source": str(path),
            "source_layer": "source_closeout_audit",
            "timestamp_utc": timestamp,
            "closeout_mode": bool(row.get("closeout_mode")),
            "verification_quality_grade": row.get("verification_quality_grade"),
        }
    return facts


def load_day_max_regression_audit_facts(path: Path = DAY_MAX_REGRESSION_AUDIT_JSONL) -> Dict[Tuple[str, str], Dict[str, Any]]:
    facts: Dict[Tuple[str, str], Dict[str, Any]] = {}
    counts: Counter[Tuple[str, str]] = Counter()
    latest_ts: Dict[Tuple[str, str], str] = {}
    latest_time_local: Dict[Tuple[str, str], str] = {}
    max_values: Dict[Tuple[str, str], float] = {}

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
        if key not in max_values or actual_max > max_values[key]:
            max_values[key] = float(actual_max)

    for key, actual_max in max_values.items():
        icao, local_date = key
        facts[key] = {
            "icao": icao,
            "source_icao": icao,
            "local_date": local_date,
            "actual_max_c": actual_max,
            "actual_bucket_c": bucket_round(actual_max),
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


def load_closeout_review_facts(
    daily_fact_csv: Path = WARMING_DAILY_CSV,
    day_state_json: Path = DAY_STATE_JSON,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    day_max_regression_jsonl: Path = DAY_MAX_REGRESSION_AUDIT_JSONL,
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    facts = load_daily_facts(daily_fact_csv)
    for key, row in load_day_state_facts(day_state_json).items():
        facts.setdefault(key, row)
    for key, row in load_day_max_regression_audit_facts(day_max_regression_jsonl).items():
        facts.setdefault(key, row)
    facts.update(load_source_closeout_audit_facts(source_closeout_jsonl))
    return facts


def pnl_for_outcome(side: str, price: float, stake: float, outcome: str) -> Optional[float]:
    if price <= 0.0 or price >= 1.0 or stake <= 0.0:
        return None
    if outcome in LOSS_OUTCOMES:
        return -round(stake, 6)
    if outcome in WIN_OUTCOMES:
        return round(stake * (1.0 / price - 1.0), 6)
    return None


def resolve_entry(
    row: Mapping[str, Any],
    facts: Mapping[Tuple[str, str], Mapping[str, Any]],
    *,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    icao = normalize_icao(row.get("icao"))
    local_date = str(row.get("local_date") or "").strip()
    side = str(row.get("side") or "").strip().upper()
    current_outcome = str(row.get("micro_outcome") or "")
    entry_date = parse_date(local_date)
    ref_date = reference_date or datetime.now(timezone.utc).date()

    base = {
        "timestamp_utc": row.get("timestamp_utc"),
        "icao": icao,
        "city": row.get("city"),
        "local_date": local_date,
        "bucket_c": safe_float(row.get("bucket_c")),
        "side": side,
        "price": safe_float(row.get("price") if row.get("price") is not None else row.get("no_price")),
        "stake_usd": safe_float(row.get("stake_usd")) or 1.0,
        "current_micro_outcome": current_outcome,
    }
    if current_outcome not in OPEN_OUTCOMES:
        return {**base, "resolver_status": "already_closed"}
    if entry_date is None:
        return {**base, "resolver_status": "blocked_invalid_date"}
    if entry_date >= ref_date:
        return {**base, "resolver_status": "still_open_day"}

    fact = facts.get((icao, local_date))
    if not fact:
        return {**base, "resolver_status": "missing_daily_fact"}

    bucket = bucket_round(row.get("bucket_c"))
    actual_bucket = safe_float(fact.get("actual_bucket_c"))
    if actual_bucket is None:
        actual_bucket = bucket_round(fact.get("actual_max_c"))
    price = safe_float(base.get("price")) or 0.0
    stake = safe_float(base.get("stake_usd")) or 1.0
    if bucket is None or actual_bucket is None or side not in {"YES", "NO"}:
        return {**base, "resolver_status": "blocked_incomplete_entry", "fact": dict(fact)}

    exact_bucket_hit = abs(actual_bucket - bucket) <= 0.05
    if side == "YES":
        resolved = "YES_win" if exact_bucket_hit else "YES_lose"
    else:
        resolved = "NO_lose" if exact_bucket_hit else "NO_win"

    return {
        **base,
        "resolver_status": "resolved_from_local_daily_fact",
        "resolved_micro_outcome": resolved,
        "resolved_pnl_usd": pnl_for_outcome(side, price, stake, resolved),
        "fact": dict(fact),
        "resolution_basis": "local_daily_max_exact_bucket_proxy",
        "official_settlement": False,
    }


def build_payload(
    replay_payload: Mapping[str, Any],
    *,
    daily_fact_csv: Path = WARMING_DAILY_CSV,
    day_state_json: Path = DAY_STATE_JSON,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_AUDIT_JSONL,
    day_max_regression_jsonl: Path = DAY_MAX_REGRESSION_AUDIT_JSONL,
    reference_date: Optional[date] = None,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    rows = [row for row in replay_payload.get("rows", []) if isinstance(row, Mapping)]
    facts = load_closeout_review_facts(
        daily_fact_csv,
        day_state_json,
        source_closeout_jsonl,
        day_max_regression_jsonl,
    )
    resolved_rows = [resolve_entry(row, facts, reference_date=reference_date) for row in rows]
    exposure_keys = [
        (
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(bucket_round(row.get("bucket_c"))),
            str(row.get("side") or "").strip().upper(),
            str(row.get("micro_outcome") or ""),
        )
        for row in rows
        if str(row.get("micro_outcome") or "") in OPEN_OUTCOMES
    ]
    duplicate_exposures = [
        {
            "icao": key[0],
            "local_date": key[1],
            "bucket_c": key[2],
            "side": key[3],
            "micro_outcome": key[4],
            "count": count,
        }
        for key, count in Counter(exposure_keys).items()
        if count > 1
    ]
    actionable = [row for row in resolved_rows if row.get("resolver_status") == "resolved_from_local_daily_fact"]
    unresolved = [
        row
        for row in resolved_rows
        if row.get("current_micro_outcome") in OPEN_OUTCOMES
        and row.get("resolver_status") != "resolved_from_local_daily_fact"
    ]
    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_micro_live_closeout_resolver",
        "schema_version": 1,
        "source_paths": {
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
            "daily_fact_csv": str(daily_fact_csv),
            "day_state_json": str(day_state_json),
            "source_closeout_audit_jsonl": str(source_closeout_jsonl),
            "day_max_regression_audit_jsonl": str(day_max_regression_jsonl),
        },
        "summary": {
            "entries": len(rows),
            "open_or_missing": sum(1 for row in rows if str(row.get("micro_outcome") or "") in OPEN_OUTCOMES),
            "resolved_from_local_daily_fact": len(actionable),
            "still_unresolved": len(unresolved),
            "resolved_wins": sum(1 for row in actionable if row.get("resolved_micro_outcome") in WIN_OUTCOMES),
            "resolved_losses": sum(1 for row in actionable if row.get("resolved_micro_outcome") in LOSS_OUTCOMES),
            "resolved_pnl_usd": round(
                sum(float(row.get("resolved_pnl_usd") or 0.0) for row in actionable),
                6,
            ),
            "duplicate_open_exposure_groups": len(duplicate_exposures),
            "duplicate_open_exposure_rows": sum(int(row["count"]) for row in duplicate_exposures),
        },
        "resolved_rows": actionable,
        "unresolved_rows": unresolved,
        "duplicate_open_exposures": duplicate_exposures,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Micro-Live Closeout Resolver",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: local daily max facts are review evidence, not official Polymarket settlement.",
        "",
        f"- Open/missing entries: **{summary.get('open_or_missing', 0)}**",
        f"- Resolved from local daily fact: **{summary.get('resolved_from_local_daily_fact', 0)}**",
        f"- Still unresolved: **{summary.get('still_unresolved', 0)}**",
        f"- Resolved wins/losses: **{summary.get('resolved_wins', 0)}/{summary.get('resolved_losses', 0)}**",
        f"- Resolved PnL proxy: **${float(summary.get('resolved_pnl_usd') or 0.0):.2f}**",
        f"- Duplicate open exposure groups: **{summary.get('duplicate_open_exposure_groups', 0)}**",
        "",
        "## Resolved Review Rows",
    ]
    resolved = payload.get("resolved_rows") if isinstance(payload.get("resolved_rows"), list) else []
    if resolved:
        lines.append("| Date | City | Bucket | Side | Fact max | Fact bucket | Outcome | Proxy PnL |")
        lines.append("|---|---|---:|---|---:|---:|---|---:|")
        for row in resolved:
            fact = row.get("fact") if isinstance(row.get("fact"), Mapping) else {}
            lines.append(
                "| {date} | {city} / {icao} | {bucket} | {side} | {actual:.1f} | {actual_bucket:.0f} | `{outcome}` | ${pnl:.2f} |".format(
                    date=row.get("local_date"),
                    city=row.get("city"),
                    icao=row.get("icao"),
                    bucket=row.get("bucket_c"),
                    side=row.get("side"),
                    actual=float(fact.get("actual_max_c") or 0.0),
                    actual_bucket=float(fact.get("actual_bucket_c") or 0.0),
                    outcome=row.get("resolved_micro_outcome"),
                    pnl=float(row.get("resolved_pnl_usd") or 0.0),
                )
            )
    else:
        lines.append("- No open/missing row could be resolved from local daily facts.")

    lines.extend(["", "## Still Unresolved"])
    unresolved = payload.get("unresolved_rows") if isinstance(payload.get("unresolved_rows"), list) else []
    if unresolved:
        lines.append("| Date | City | Bucket | Side | Status | Reason |")
        lines.append("|---|---|---:|---|---|---|")
        for row in unresolved:
            lines.append(
                "| {date} | {city} / {icao} | {bucket} | {side} | `{outcome}` | `{status}` |".format(
                    date=row.get("local_date"),
                    city=row.get("city"),
                    icao=row.get("icao"),
                    bucket=row.get("bucket_c"),
                    side=row.get("side"),
                    outcome=row.get("current_micro_outcome"),
                    status=row.get("resolver_status"),
                )
            )
    else:
        lines.append("- No unresolved open/missing rows.")

    lines.extend(["", "## Duplicate Open Exposures"])
    duplicates = payload.get("duplicate_open_exposures") if isinstance(payload.get("duplicate_open_exposures"), list) else []
    if duplicates:
        lines.append("| Date | ICAO | Bucket | Side | Outcome | Count |")
        lines.append("|---|---|---:|---|---|---:|")
        for row in duplicates:
            lines.append(
                f"| {row.get('local_date')} | {row.get('icao')} | {row.get('bucket_c')} | "
                f"{row.get('side')} | `{row.get('micro_outcome')}` | {row.get('count')} |"
            )
    else:
        lines.append("- No duplicate open economic exposure groups detected.")
    return "\n".join(lines).rstrip() + "\n"


def run_resolver(
    *,
    replay_json: Path = MICRO_LIVE_REPLAY_JSON,
    daily_fact_csv: Path = WARMING_DAILY_CSV,
    day_state_json: Path = DAY_STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    replay_payload = read_json(replay_json, {})
    payload = build_payload(
        replay_payload if isinstance(replay_payload, Mapping) else {},
        daily_fact_csv=daily_fact_csv,
        day_state_json=day_state_json,
        reference_date=reference_date,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build read-only micro-live closeout resolver report.")
    parser.add_argument("--json", action="store_true", help="Print generated JSON.")
    parser.add_argument("--reference-date", help="YYYY-MM-DD date used to decide whether a market day is closed.")
    args = parser.parse_args()
    reference = parse_date(args.reference_date) if args.reference_date else None
    payload = run_resolver(reference_date=reference)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = payload.get("summary") or {}
        print(
            "micro_live_closeout_resolver "
            f"open_or_missing={summary.get('open_or_missing')} "
            f"resolved={summary.get('resolved_from_local_daily_fact')} "
            f"unresolved={summary.get('still_unresolved')} "
            f"report={OUTPUT_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
