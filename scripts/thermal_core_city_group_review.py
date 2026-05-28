#!/usr/bin/env python3
"""Build a read-only review board for C-group regimes and B-group promotion.

This report does not change trading permissions. It turns the existing city
program, quote enricher, Bucket Flip, and shortlist outputs into an operator
map: what to keep collecting, what to retire, and which B cities deserve manual
promotion review first.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from project_paths import data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CITY_PROGRAM_JSON = ANALYSIS_DIR / "city_a_class_program.json"
CITY_STATUS_JSON = ANALYSIS_DIR / "city_status_board.json"
QUOTE_ENRICHER_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
BUCKET_FLIP_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.json"
BUCKET_FLIP_MISSED_JSONL = data_file("thermal_core_bucket_flip_missed_entry_journal.jsonl")
DAILY_SHORTLIST_JSON = ANALYSIS_DIR / "polymeteo_2_0_daily_shortlist.json"

OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_city_group_review.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_city_group_review.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_city_group_review.csv"

C_GROUP = {"NZWN", "KAUS", "LIMC", "KDAL"}
B_GROUP = {"KLAX", "KSEA", "KLGA", "RKPK", "HKO"}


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


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def read_jsonl(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    output: list[Mapping[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            output.append(row)
    return output


def by_icao(items: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in items:
        icao = str(row.get("icao") or "").upper()
        if icao:
            grouped[icao].append(row)
    return grouped


def city_name(icao: str, *groups: Mapping[str, list[Mapping[str, Any]]]) -> str:
    for group in groups:
        for row in group.get(icao, []):
            city = row.get("city")
            if city:
                return str(city)
    return icao


def action_for_c_city(icao: str, quote_rows: Sequence[Mapping[str, Any]], missed_rows: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    labels = Counter(str(row.get("thermal_core_label") or row.get("operator_action") or "unknown") for row in quote_rows)
    blockers = Counter(str(row.get("scanner_block_reason") or "") for row in quote_rows)
    missed = len(missed_rows)
    if missed:
        return "keep_shadow_collect_bucket_flip", "Bucket Flip is visible but entries are late/below min; keep minute history before promotion."
    if any("market_repriced_before_review" in blocker for blocker in blockers):
        return "retire_late_repricing_from_entry", "Market already repriced before review; keep as missed-opportunity evidence, not entry."
    if labels:
        return "keep_shadow_review", "Signals exist; collect closed outcomes and split profitable regimes from noisy ones."
    return "collect_forward_only", "No current actionable quote-enriched regime; keep forward snapshots."


def action_for_b_city(icao: str, quote_rows: Sequence[Mapping[str, Any]], shortlist_rows: Sequence[Mapping[str, Any]]) -> tuple[str, str, int]:
    reviewable = sum(1 for row in quote_rows if row.get("thermal_core_review_eligible"))
    shortlist_hits = len(shortlist_rows)
    source_blocks = sum(1 for row in shortlist_rows if "source_conflict" in str(row.get("thermal_core_label") or ""))
    score = reviewable * 3 + shortlist_hits - source_blocks * 2
    if reviewable:
        return "manual_review_now", "Has review-eligible quote-enriched candidates; run source/liquidity/recent-miss sheet.", score
    if shortlist_hits:
        return "manual_review_queue", "Appears in shortlist, but current quote review is not clean yet.", score
    return "wait_for_clean_signal", "Keep in B group but wait for a fresh clean signal before promotion.", score


def build_payload() -> Dict[str, Any]:
    city_program = rows(read_json(CITY_PROGRAM_JSON, {}))
    city_status = rows(read_json(CITY_STATUS_JSON, {}))
    quote_rows = rows(read_json(QUOTE_ENRICHER_JSON, {}))
    missed_rows = read_jsonl(BUCKET_FLIP_MISSED_JSONL)
    shortlist_rows = rows(read_json(DAILY_SHORTLIST_JSON, {}))

    program_by_icao = by_icao(city_program)
    status_by_icao = by_icao(city_status)
    quote_by_icao = by_icao(quote_rows)
    missed_by_icao = by_icao([row for row in missed_rows if isinstance(row, Mapping)])
    shortlist_by_icao = by_icao(shortlist_rows)

    output_rows: list[Dict[str, Any]] = []
    for icao in sorted(C_GROUP):
        qrows = quote_by_icao.get(icao, [])
        mrows = missed_by_icao.get(icao, [])
        action, rationale = action_for_c_city(icao, qrows, mrows)
        output_rows.append(
            {
                "group": "C",
                "icao": icao,
                "city": city_name(icao, program_by_icao, status_by_icao, quote_by_icao),
                "rating": "C",
                "recommended_action": action,
                "rationale": rationale,
                "quote_rows": len(qrows),
                "review_eligible_rows": sum(1 for row in qrows if row.get("thermal_core_review_eligible")),
                "missed_bucket_flip_rows": len(mrows),
                "labels": dict(Counter(str(row.get("thermal_core_label") or "unknown") for row in qrows)),
                "blockers": dict(Counter(str(row.get("scanner_block_reason") or "") for row in qrows if row.get("scanner_block_reason"))),
            }
        )
    b_rows: list[Dict[str, Any]] = []
    for icao in sorted(B_GROUP):
        qrows = quote_by_icao.get(icao, [])
        srows = shortlist_by_icao.get(icao, [])
        action, rationale, score = action_for_b_city(icao, qrows, srows)
        b_rows.append(
            {
                "group": "B",
                "icao": icao,
                "city": city_name(icao, program_by_icao, status_by_icao, quote_by_icao, shortlist_by_icao),
                "rating": "B",
                "recommended_action": action,
                "review_priority_score": score,
                "rationale": rationale,
                "quote_rows": len(qrows),
                "review_eligible_rows": sum(1 for row in qrows if row.get("thermal_core_review_eligible")),
                "shortlist_rows": len(srows),
                "labels": dict(Counter(str(row.get("thermal_core_label") or "unknown") for row in qrows)),
                "blockers": dict(Counter(str(row.get("scanner_block_reason") or "") for row in qrows if row.get("scanner_block_reason"))),
            }
        )
    output_rows.extend(sorted(b_rows, key=lambda row: (-int(row.get("review_priority_score") or 0), str(row.get("icao")))))
    return {
        "schema_version": 1,
        "mode": "thermal_core_city_group_review",
        "read_only": True,
        "source_paths": {
            "city_a_class_program": str(CITY_PROGRAM_JSON),
            "city_status_board": str(CITY_STATUS_JSON),
            "thermal_core_quote_enricher": str(QUOTE_ENRICHER_JSON),
            "thermal_core_bucket_flip_strategy_simulator": str(BUCKET_FLIP_JSON),
            "thermal_core_bucket_flip_missed_entry_journal": str(BUCKET_FLIP_MISSED_JSONL),
            "polymeteo_2_0_daily_shortlist": str(DAILY_SHORTLIST_JSON),
        },
        "summary": {
            "rows": len(output_rows),
            "c_group": sorted(C_GROUP),
            "b_group": sorted(B_GROUP),
            "by_group": dict(Counter(row["group"] for row in output_rows)),
            "by_recommended_action": dict(Counter(row["recommended_action"] for row in output_rows)),
        },
        "rows": output_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core City Group Review",
        "",
        "Mode: **read-only C/B group review**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By group: `{summary.get('by_group')}`",
        f"- By action: `{summary.get('by_recommended_action')}`",
        "",
        "| Group | City | Action | Review rows | Missed flips | Rationale |",
        "|---|---|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('group')} | {row.get('city')}/{row.get('icao')} | {row.get('recommended_action')} | "
            f"{row.get('review_eligible_rows')} | {row.get('missed_bucket_flip_rows', '')} | {row.get('rationale')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, output_rows: Sequence[Mapping[str, Any]]) -> None:
    fields = [
        "group",
        "icao",
        "city",
        "rating",
        "recommended_action",
        "review_priority_score",
        "quote_rows",
        "review_eligible_rows",
        "missed_bucket_flip_rows",
        "shortlist_rows",
        "rationale",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in output_rows:
            writer.writerow(dict(row))


def run_thermal_core_city_group_review(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_city_group_review()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_city_group_review "
        f"rows={summary.get('rows')} "
        f"actions={summary.get('by_recommended_action')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
