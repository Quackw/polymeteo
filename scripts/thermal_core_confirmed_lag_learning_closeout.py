#!/usr/bin/env python3
"""Close out confirmed-bucket-lag learning observations.

Read-only: this script never places orders and never changes live flags.  It
joins the all-city confirmed-lag learning ledger to the thermal-core closeout
monitor so the strategy can learn which candidates were good, which filters
helped, and which blocks may be too strict.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


REPORT_DIR = BASE_DIR / "reports" / "analysis"
LEDGER_JSONL = data_file("thermal_core_confirmed_lag_learning_observations.jsonl")
CLOSEOUT_JSON = REPORT_DIR / "thermal_core_closeout_monitor.json"
CLOSEOUT_CSV = REPORT_DIR / "thermal_core_closeout_monitor.csv"
OUTPUT_JSON = REPORT_DIR / "thermal_core_confirmed_lag_learning_closeout.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_confirmed_lag_learning_closeout.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_confirmed_lag_learning_closeout.csv"

SCHEMA_VERSION = 1
WIN_OUTCOMES = {"YES_win", "NO_win"}
LOSS_OUTCOMES = {"YES_lose", "NO_lose"}
STATION_ALIASES = {
    "LFPG": "LFPB",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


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


def read_csv_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def rows_from_payload(payload: Any) -> list[Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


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


def parse_date(value: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        return None


def normalize_side(value: Any) -> str:
    side = str(value or "").strip().upper()
    return side if side in {"YES", "NO"} else ""


def closeout_key(row: Mapping[str, Any]) -> Optional[tuple[str, str, float, str]]:
    icao = normalize_icao(row.get("icao"))
    local_date = str(row.get("local_date") or row.get("target_local_date") or "").strip()
    bucket = normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label"))
    side = normalize_side(row.get("side")) or "YES"
    if not icao or not local_date or bucket is None or side not in {"YES", "NO"}:
        return None
    return icao, local_date, bucket, side


def is_confirmed_lag_closeout(row: Mapping[str, Any]) -> bool:
    label = str(row.get("label") or row.get("thermal_core_label") or "").strip()
    strategy_code = str(row.get("strategy_code") or "")
    return label == "confirmed_bucket_lag" or strategy_code == "THERMAL_CORE_confirmed_bucket_lag"


def load_closeout_rows(*, closeout_json: Path, closeout_csv: Path) -> list[Mapping[str, Any]]:
    rows = rows_from_payload(read_json(closeout_json, {}))
    if rows:
        return rows
    return read_csv_rows(closeout_csv)


def closeout_index(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str, float, str], Mapping[str, Any]]:
    output: dict[tuple[str, str, float, str], Mapping[str, Any]] = {}
    for row in rows:
        if not is_confirmed_lag_closeout(row):
            continue
        key = closeout_key(row)
        if key is None:
            continue
        output[key] = row
    return output


def unique_observations(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = str(row.get("observation_key") or "")
        if not key:
            key_tuple = closeout_key(row)
            key = "|".join(str(item) for item in key_tuple) if key_tuple else json.dumps(row, sort_keys=True, ensure_ascii=False)
        latest[key] = row
    return list(latest.values())


def closeout_status(
    closeout: Optional[Mapping[str, Any]],
    *,
    observation: Mapping[str, Any],
    reference_date: date,
) -> tuple[str, Optional[str]]:
    if not closeout:
        local_date = parse_date(observation.get("local_date"))
        if local_date is not None and local_date >= reference_date:
            return "pending_closeout", None
        return "no_closeout_match", None
    status = str(closeout.get("status") or "").strip()
    outcome = str(closeout.get("outcome") or "").strip() or None
    if status in {"win", "loss", "pending_closeout", "missing_contract_context"}:
        return status, outcome
    if outcome in WIN_OUTCOMES:
        return "win", outcome
    if outcome in LOSS_OUTCOMES:
        return "loss", outcome
    return status or "pending_closeout", outcome


def blocker_quality(row: Mapping[str, Any], status: str, outcome: Optional[str]) -> str:
    lane = str(row.get("learning_lane") or "")
    is_core = bool(row.get("counts_toward_core_strategy_pnl")) or lane == "v2_forward_paper"
    if status not in {"win", "loss"}:
        return "pending_learning_closeout"
    won = outcome in WIN_OUTCOMES or status == "win"
    if is_core and won:
        return "core_candidate_good"
    if is_core and not won:
        return "core_candidate_bad"
    if won:
        return "blocked_or_noncore_would_have_won"
    return "blocked_or_noncore_correctly_rejected"


def learning_result(
    row: Mapping[str, Any],
    closeout: Optional[Mapping[str, Any]],
    *,
    reference_date: date,
) -> dict[str, Any]:
    status, outcome = closeout_status(closeout, observation=row, reference_date=reference_date)
    quality = blocker_quality(row, status, outcome)
    entry = safe_float(row.get("entry_price"))
    pnl_units = None
    if status == "win" and entry is not None:
        pnl_units = round(1.0 - entry, 6)
    elif status == "loss" and entry is not None:
        pnl_units = round(-entry, 6)
    return {
        "observation_key": row.get("observation_key"),
        "generated_at_utc": row.get("generated_at_utc"),
        "strategy": "confirmed_bucket_lag",
        "learning_lane": row.get("learning_lane") or "unknown",
        "learning_pressure": row.get("learning_pressure") or "unknown",
        "counts_toward_core_strategy_pnl": bool(row.get("counts_toward_core_strategy_pnl")),
        "city_tier": row.get("city_tier"),
        "source_permission": row.get("source_permission"),
        "source_reason": row.get("source_reason"),
        "icao": normalize_icao(row.get("icao")),
        "city": row.get("city") or normalize_icao(row.get("icao")),
        "local_date": row.get("local_date"),
        "side": normalize_side(row.get("side")) or "YES",
        "bucket_c": normalize_bucket(row.get("bucket_c")),
        "entry_price": entry,
        "entry_price_band": row.get("entry_price_band"),
        "closeout_status": status,
        "closeout_outcome": outcome,
        "blocker_quality": quality,
        "paper_pnl_units": pnl_units,
        "actual_max_c": (closeout or {}).get("actual_max_c"),
        "actual_market_bucket": (closeout or {}).get("actual_market_bucket"),
        "resolution_basis": (closeout or {}).get("resolution_basis"),
        "station_settlement_status": row.get("station_settlement_status"),
        "re_admission_requirement": row.get("re_admission_requirement"),
    }


def summarize_group(rows: Sequence[Mapping[str, Any]], field: str) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = defaultdict(lambda: {
        field: "",
        "observations": 0,
        "closed": 0,
        "wins": 0,
        "losses": 0,
        "pending": 0,
        "no_closeout_match": 0,
        "paper_pnl_units": 0.0,
    })
    for row in rows:
        key = str(row.get(field) or "unknown")
        item = groups[key]
        item[field] = key
        item["observations"] += 1
        status = str(row.get("closeout_status") or "")
        if status == "win":
            item["closed"] += 1
            item["wins"] += 1
        elif status == "loss":
            item["closed"] += 1
            item["losses"] += 1
        elif status == "no_closeout_match":
            item["no_closeout_match"] += 1
        else:
            item["pending"] += 1
        pnl = safe_float(row.get("paper_pnl_units"))
        if pnl is not None:
            item["paper_pnl_units"] = round(float(item["paper_pnl_units"]) + pnl, 6)
    output = []
    for item in groups.values():
        closed = int(item["closed"])
        wins = int(item["wins"])
        item["win_rate"] = round(wins / closed, 4) if closed else None
        output.append(item)
    output.sort(
        key=lambda row: (
            -(row.get("closed") or 0),
            -(row.get("win_rate") or 0.0),
            str(row.get(field) or ""),
        )
    )
    return output


def summarize(rows: Sequence[Mapping[str, Any]], *, observation_count: int, closeout_count: int) -> dict[str, Any]:
    statuses = Counter(str(row.get("closeout_status") or "unknown") for row in rows)
    qualities = Counter(str(row.get("blocker_quality") or "unknown") for row in rows)
    closed = statuses.get("win", 0) + statuses.get("loss", 0)
    wins = statuses.get("win", 0)
    return {
        "learning_observations": observation_count,
        "confirmed_lag_closeout_rows": closeout_count,
        "joined_rows": len(rows),
        "closed": closed,
        "wins": wins,
        "losses": statuses.get("loss", 0),
        "pending_or_unmatched": len(rows) - closed,
        "win_rate": round(wins / closed, 4) if closed else None,
        "by_closeout_status": dict(statuses),
        "by_blocker_quality": dict(qualities),
        "by_learning_lane": summarize_group(rows, "learning_lane"),
        "by_learning_pressure": summarize_group(rows, "learning_pressure"),
        "by_city": summarize_group(rows, "icao"),
    }


def build_payload(
    *,
    ledger_jsonl: Path = LEDGER_JSONL,
    closeout_json: Path = CLOSEOUT_JSON,
    closeout_csv: Path = CLOSEOUT_CSV,
    generated_at_utc: Optional[str] = None,
    reference_date: Optional[date] = None,
) -> dict[str, Any]:
    observations = unique_observations(iter_jsonl(ledger_jsonl))
    closeouts = load_closeout_rows(closeout_json=closeout_json, closeout_csv=closeout_csv)
    index = closeout_index(closeouts)
    ref_date = reference_date or datetime.now(timezone.utc).date()
    rows = []
    for observation in observations:
        key = closeout_key(observation)
        rows.append(learning_result(observation, index.get(key) if key else None, reference_date=ref_date))
    rows.sort(
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            float(row.get("bucket_c") or 0.0),
            str(row.get("learning_lane") or ""),
        )
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_confirmed_lag_learning_closeout",
        "read_only": True,
        "policy": {
            "orders_placed": False,
            "live_flags_changed": False,
            "purpose": "join all-city confirmed-lag learning observations to closeout outcomes",
        },
        "source_paths": {
            "learning_ledger": str(ledger_jsonl),
            "thermal_core_closeout_monitor_json": str(closeout_json),
            "thermal_core_closeout_monitor_csv": str(closeout_csv),
        },
        "summary": summarize(rows, observation_count=len(observations), closeout_count=len(index)),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Confirmed-Lag Learning Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only learning closeout**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Learning observations: **{summary.get('learning_observations')}**",
        f"- Joined rows: **{summary.get('joined_rows')}**",
        f"- Closed W/L: **{summary.get('wins')}/{summary.get('losses')}**",
        f"- Win rate: **{summary.get('win_rate')}**",
        f"- By status: `{summary.get('by_closeout_status')}`",
        f"- By quality: `{summary.get('by_blocker_quality')}`",
        "",
        "## Lanes",
        "",
        "| Lane | Obs | Closed | W/L | Pending | No match | Win rate | PnL units |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("by_learning_lane") or []:
        win_rate = row.get("win_rate")
        lines.append(
            "| {lane} | {obs} | {closed} | {wins}/{losses} | {pending} | {missing} | {wr} | {pnl} |".format(
                lane=row.get("learning_lane"),
                obs=row.get("observations"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                pending=row.get("pending"),
                missing=row.get("no_closeout_match"),
                wr="n/a" if win_rate is None else f"{float(win_rate) * 100:.1f}%",
                pnl=row.get("paper_pnl_units"),
            )
        )
    lines.extend(
        [
            "",
            "## Rows",
            "",
            "| Quality | Lane | Pressure | City | Date | Bucket | Entry | Status | Outcome | Actual bucket |",
            "|---|---|---|---|---|---:|---:|---|---|---:|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            "| {quality} | {lane} | {pressure} | {city}/{icao} | {date} | {bucket} | {entry} | {status} | {outcome} | {actual} |".format(
                quality=row.get("blocker_quality"),
                lane=row.get("learning_lane"),
                pressure=row.get("learning_pressure"),
                city=row.get("city"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                bucket=row.get("bucket_c"),
                entry=row.get("entry_price"),
                status=row.get("closeout_status"),
                outcome=row.get("closeout_outcome"),
                actual=row.get("actual_market_bucket"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_confirmed_lag_learning_closeout(
    *,
    ledger_jsonl: Path = LEDGER_JSONL,
    closeout_json: Path = CLOSEOUT_JSON,
    closeout_csv: Path = CLOSEOUT_CSV,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(ledger_jsonl=ledger_jsonl, closeout_json=closeout_json, closeout_csv=closeout_csv)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "blocker_quality",
            "learning_lane",
            "learning_pressure",
            "counts_toward_core_strategy_pnl",
            "city_tier",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "entry_price",
            "entry_price_band",
            "closeout_status",
            "closeout_outcome",
            "paper_pnl_units",
            "actual_max_c",
            "actual_market_bucket",
            "resolution_basis",
            "source_permission",
            "source_reason",
            "station_settlement_status",
            "re_admission_requirement",
            "observation_key",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_confirmed_lag_learning_closeout()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_confirmed_lag_learning_closeout "
        f"observations={summary.get('learning_observations')} "
        f"closed={summary.get('closed')} "
        f"wins={summary.get('wins')} "
        f"losses={summary.get('losses')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
