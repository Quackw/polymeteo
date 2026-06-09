#!/usr/bin/env python3
"""30-day shadow comparison of consensus/shadow bucket vs primary bucket.

This board is deliberately conservative: if no consensus bucket is present in
the current artifacts, it reports missing data instead of inventing uplift.
Read-only: no forecast, Telegram, trading, live, or risk changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
CONSENSUS_JOURNAL_JSONL = data_file("weather_brain_consensus_shadow_journal.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_consensus_vs_primary_shadow_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_consensus_vs_primary_shadow_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_consensus_vs_primary_shadow_board.csv"

CONSENSUS_BUCKET_KEYS = (
    "consensus_bucket",
    "shadow_bucket",
    "consensus_primary_bucket",
    "station_consensus_bucket",
    "shadow_primary_bucket",
)


def now_utc_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_utc_dt().isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def read_jsonl(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, Mapping):
            out.append(item)
    return out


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


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def consensus_bucket(row: Mapping[str, Any]) -> tuple[int | None, str]:
    for key in CONSENSUS_BUCKET_KEYS:
        bucket = bucket_int(row.get(key))
        if bucket is not None:
            return bucket, key
    nested = row.get("consensus_info")
    if isinstance(nested, Mapping):
        for key in CONSENSUS_BUCKET_KEYS + ("bucket", "primary_bucket"):
            bucket = bucket_int(nested.get(key))
            if bucket is not None:
                return bucket, f"consensus_info.{key}"
    return None, ""


def truth_bucket(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("truth_bucket"))


def primary_bucket(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("primary_bucket"))


def snapshot_key(row: Mapping[str, Any]) -> tuple[str, str, str, int | None, int | None]:
    return (
        str(row.get("snapshot_hour_utc") or ""),
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        bucket_int(row.get("primary_bucket")),
        bucket_int(row.get("consensus_bucket")),
    )


def decision_snapshots(decision_payload: Mapping[str, Any], generated_at_utc: str) -> list[dict[str, Any]]:
    snapshot_hour = generated_at_utc[:13] + ":00:00+00:00" if generated_at_utc else now_utc()
    out: list[dict[str, Any]] = []
    for row in rows(decision_payload):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        primary = primary_bucket(row)
        consensus, consensus_key = consensus_bucket(row)
        if primary is None:
            continue
        out.append(
            {
                "snapshot_hour_utc": snapshot_hour,
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "primary_bucket": primary,
                "consensus_bucket": consensus,
                "consensus_source_key": consensus_key,
                "brain_verdict": row.get("brain_verdict"),
                "core_confidence": row.get("core_confidence"),
                "heating_path": row.get("heating_path"),
                "source_trust": row.get("source_trust"),
                "snapshot_status": "consensus_present" if consensus is not None else "missing_consensus_bucket",
                "read_only": True,
                "shadow_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    return out


def append_snapshots(path: Path, snapshots: list[Mapping[str, Any]]) -> tuple[int, int]:
    existing = read_jsonl(path)
    seen = {snapshot_key(row) for row in existing}
    new_rows = [dict(row) for row in snapshots if snapshot_key(row) not in seen]
    if new_rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for row in new_rows:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new_rows), len(existing) + len(new_rows)


def score(bucket: int | None, truth: int | None) -> tuple[bool, int | None]:
    if bucket is None or truth is None:
        return False, None
    error = bucket - truth
    return abs(error) <= 1, error


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    decision_json: Path = DECISION_JSON,
    consensus_journal_jsonl: Path = CONSENSUS_JOURNAL_JSONL,
    append_current_snapshots: bool = True,
    generated_at_utc: str | None = None,
    window_days: int = 30,
) -> dict[str, Any]:
    generated = parse_dt(generated_at_utc) or now_utc_dt()
    generated_iso = generated.isoformat()
    start = generated - timedelta(days=window_days)
    truth_rows = []
    for row in rows(read_json(truth_audit_json)):
        dt = parse_dt(row.get("detected_at_utc") or row.get("snapshot_hour_utc"))
        if dt is not None and dt < start:
            continue
        if truth_bucket(row) is None:
            continue
        truth_rows.append(row)
    decision_payload = read_json(decision_json)
    current_snapshots = decision_snapshots(decision_payload, generated_iso)
    new_snapshots, journal_rows = (
        append_snapshots(consensus_journal_jsonl, current_snapshots)
        if append_current_snapshots
        else (0, len(read_jsonl(consensus_journal_jsonl)))
    )
    journal_by_key = {
        (str(row.get("icao") or "").upper(), str(row.get("local_date") or "")): row
        for row in read_jsonl(consensus_journal_jsonl)
    }
    decision_by_key = {
        (str(row.get("icao") or "").upper(), str(row.get("local_date") or "")): row
        for row in rows(decision_payload)
    }
    out_rows: list[dict[str, Any]] = []
    for row in truth_rows:
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        merged = dict(decision_by_key.get(key, {}))
        if key in journal_by_key:
            merged.update(dict(journal_by_key.get(key, {})))
        merged.update(dict(row))
        primary = primary_bucket(merged)
        consensus, consensus_key = consensus_bucket(merged)
        truth = truth_bucket(merged)
        primary_usable, primary_error = score(primary, truth)
        consensus_usable, consensus_error = score(consensus, truth)
        if consensus is None:
            comparison = "missing_consensus_history"
        elif consensus_usable and not primary_usable:
            comparison = "consensus_beats_primary"
        elif primary_usable and not consensus_usable:
            comparison = "primary_beats_consensus"
        elif primary_usable and consensus_usable:
            comparison = "both_usable"
        else:
            comparison = "both_missed"
        out_rows.append(
            {
                "icao": key[0],
                "local_date": key[1],
                "primary_bucket": primary,
                "consensus_bucket": consensus,
                "consensus_source_key": consensus_key,
                "truth_bucket": truth,
                "primary_error": primary_error,
                "consensus_error": consensus_error,
                "primary_usable": primary_usable,
                "consensus_usable": consensus_usable,
                "comparison": comparison,
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    comparable = [row for row in out_rows if row.get("consensus_bucket") is not None]
    consensus_wins = sum(1 for row in comparable if row.get("comparison") == "consensus_beats_primary")
    primary_wins = sum(1 for row in comparable if row.get("comparison") == "primary_beats_consensus")
    verdict = "missing_consensus_history"
    if comparable:
        if consensus_wins > primary_wins:
            verdict = "consensus_shows_shadow_uplift"
        elif primary_wins > consensus_wins:
            verdict = "primary_still_better"
        else:
            verdict = "no_clear_uplift"
    return {
        "schema_version": 1,
        "generated_at_utc": generated_iso,
        "mode": "weather_brain_consensus_vs_primary_shadow_board",
        "read_only": True,
        "shadow_only": True,
        "window_days": window_days,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "truth_rows_30d": len(truth_rows),
            "comparable_consensus_rows": len(comparable),
            "current_consensus_snapshot_rows": sum(1 for row in current_snapshots if row.get("consensus_bucket") is not None),
            "current_missing_consensus_rows": sum(1 for row in current_snapshots if row.get("consensus_bucket") is None),
            "new_snapshots_appended": new_snapshots,
            "journal_rows": journal_rows,
            "by_comparison": dict(Counter(str(row.get("comparison")) for row in out_rows)),
            "consensus_wins": consensus_wins,
            "primary_wins": primary_wins,
            "verdict": verdict,
            "next_action": (
                "start writing consensus bucket snapshots before uplift evaluation"
                if not comparable
                else "keep consensus shadow-only until stable 30-day uplift is proven"
            ),
        },
        "rows": out_rows,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "decision_json": str(decision_json),
            "consensus_journal_jsonl": str(consensus_journal_jsonl),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Consensus vs Primary Shadow Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Shadow-only: reports uplift only when consensus bucket exists in artifacts.",
        "",
        f"- Truth rows 30d: **{summary.get('truth_rows_30d')}**",
        f"- Comparable consensus rows: **{summary.get('comparable_consensus_rows')}**",
        f"- New snapshots appended: **{summary.get('new_snapshots_appended')}**",
        f"- Journal rows: **{summary.get('journal_rows')}**",
        f"- Verdict: **{summary.get('verdict')}**",
        f"- By comparison: `{summary.get('by_comparison')}`",
        "",
        "| ICAO | Date | Primary | Consensus | Truth | Comparison |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in (payload.get("rows") or [])[:80]:
        if isinstance(row, Mapping):
            lines.append(
                f"| `{row.get('icao')}` | {row.get('local_date')} | {row.get('primary_bucket')} | "
                f"{row.get('consensus_bucket')} | {row.get('truth_bucket')} | {row.get('comparison')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "local_date",
    "primary_bucket",
    "consensus_bucket",
    "consensus_source_key",
    "truth_bucket",
    "primary_error",
    "consensus_error",
    "primary_usable",
    "consensus_usable",
    "comparison",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_consensus_vs_primary_shadow_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_consensus_vs_primary_shadow_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
