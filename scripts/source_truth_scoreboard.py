#!/usr/bin/env python3
"""Phase-1 truth scoreboard grouped by current source assignments."""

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
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SETTLEMENT_AUDIT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_truth_scoreboard.json"
OUTPUT_MD = ANALYSIS_DIR / "source_truth_scoreboard.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_truth_scoreboard.csv"

USABLE_HITS = {"exact_hit", "runner_up_hit"}
MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
SCORED_VERDICTS = USABLE_HITS | MISS_VERDICTS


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def settlement_key_map(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    settlement_audit_json: Path = SETTLEMENT_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_rows = rows(read_json(truth_audit_json))
    source_map = by_icao(read_json(source_conflict_json))
    settlement_map = settlement_key_map(read_json(settlement_audit_json))
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in truth_rows:
        icao = str(row.get("icao") or "").strip().upper()
        source_key = str((source_map.get(icao) or {}).get("primary_observed_source") or "unknown")
        grouped[source_key].append(row)

    out_rows: list[dict[str, Any]] = []
    for source_name, items in sorted(grouped.items()):
        scored = [row for row in items if str(row.get("audit_verdict") or "") in SCORED_VERDICTS]
        pending = [row for row in items if str(row.get("audit_verdict") or "") == "pending_truth"]
        exact = sum(1 for row in scored if row.get("audit_verdict") == "exact_hit")
        runner = sum(1 for row in scored if row.get("audit_verdict") == "runner_up_hit")
        wrong = sum(1 for row in scored if row.get("audit_verdict") == "wrong_bucket")
        abs_errors = [abs(safe_float(row.get("bucket_error")) or 0.0) for row in scored if safe_float(row.get("bucket_error")) is not None]
        settlement_rows = [
            settlement_map.get((str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip()))
            for row in items
        ]
        settlement_rows = [row for row in settlement_rows if row]
        settlement_matches = sum(1 for row in settlement_rows if row.get("source_match_status") == "match")
        cities = sorted({str(row.get("icao") or "").strip().upper() for row in items if row.get("icao")})
        out_rows.append(
            {
                "source_name": source_name,
                "cities": cities,
                "city_count": len(cities),
                "truth_rows": len(items),
                "scored_rows": len(scored),
                "pending_truth_rows": len(pending),
                "exact_hit": exact,
                "runner_up_hit": runner,
                "neighbor_miss": sum(1 for row in scored if row.get("audit_verdict") == "neighbor_miss"),
                "wrong_bucket": wrong,
                "usable_hit_rate": rate(exact + runner, len(scored)),
                "wrong_bucket_rate": rate(wrong, len(scored)),
                "mean_abs_bucket_error": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
                "current_settlement_match_rate": rate(settlement_matches, len(settlement_rows)),
            }
        )
    out_rows.sort(key=lambda row: (-(row.get("usable_hit_rate") or -1.0), str(row.get("source_name"))))
    summary = {
        "rows": len(out_rows),
        "sources": [row.get("source_name") for row in out_rows],
        "truth_rows": len(truth_rows),
        "scored_rows": sum(int(row.get("scored_rows") or 0) for row in out_rows),
        "pending_truth_rows": sum(int(row.get("pending_truth_rows") or 0) for row in out_rows),
        "by_source_name": dict(Counter(str(row.get("source_name") or "") for row in out_rows)),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_truth_scoreboard",
        "read_only": True,
        "summary": summary,
        "rows": out_rows,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "source_conflict_json": str(source_conflict_json),
            "settlement_audit_json": str(settlement_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Truth Scoreboard",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Sources: **{summary.get('rows')}**",
        f"- Truth rows: **{summary.get('truth_rows')}**",
        f"- Scored rows: **{summary.get('scored_rows')}**",
        f"- Pending truth rows: **{summary.get('pending_truth_rows')}**",
        "",
        "| Source | Cities | Scored | Pending | Exact | Runner | Usable hit rate | Wrong rate | Mean abs error | Settlement match |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {source} | {cities} | {scored} | {pending} | {exact} | {runner} | {usable} | {wrong} | {error} | {settlement} |".format(
                    source=row.get("source_name"),
                    cities=row.get("city_count"),
                    scored=row.get("scored_rows"),
                    pending=row.get("pending_truth_rows"),
                    exact=row.get("exact_hit"),
                    runner=row.get("runner_up_hit"),
                    usable=row.get("usable_hit_rate"),
                    wrong=row.get("wrong_bucket_rate"),
                    error=row.get("mean_abs_bucket_error"),
                    settlement=row.get("current_settlement_match_rate"),
                )
            )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "source_name",
        "city_count",
        "truth_rows",
        "scored_rows",
        "pending_truth_rows",
        "exact_hit",
        "runner_up_hit",
        "neighbor_miss",
        "wrong_bucket",
        "usable_hit_rate",
        "wrong_bucket_rate",
        "mean_abs_bucket_error",
        "current_settlement_match_rate",
        "cities",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(
                    {
                        field: row.get(field) if field != "cities" else ";".join(row.get("cities") or [])
                        for field in fields
                    }
                )


def run_source_truth_scoreboard() -> dict[str, Any]:
    payload = build_payload()
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, OUTPUT_CSV)
    return payload


def main() -> int:
    payload = run_source_truth_scoreboard()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
