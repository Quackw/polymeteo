#!/usr/bin/env python3
"""Read-only split/owner map for a large package module cleanup candidate."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import package_module_api_review as api_review


REPORT_DIR = ROOT / "reports" / "analysis"


@dataclass(frozen=True)
class SplitMapRow:
    group: str
    target_path: str
    migration_phase: str
    rationale: str
    symbol_count: int
    public_symbols: int
    line_start: int
    line_end: int
    symbols: str


OWNER_RULES = [
    (
        "orchestration_outputs",
        "legacy/paris_dual_readiness/orchestration.py",
        "phase_3_with_wrapper",
        "top-level writer that stitches all derived archives and reports",
        ("write_paris_dual_readiness_outputs",),
    ),
    (
        "path_contract_constants",
        "legacy/paris_dual_readiness/paths.py",
        "phase_2_constants_only",
        "file path constants and day-window constants shared by the module",
        ("_PATH", "_DIR", "DAY_", "EXPECTED_", "MIN_", "MODEL_FIELDS"),
    ),
    (
        "archive_quality_and_station_delta",
        "legacy/paris_dual_readiness/archive_quality.py",
        "phase_3_after_characterization",
        "station observation loading, hourly archive quality, gaps, freezes, and station deltas",
        (
            "load_station",
            "dedupe_observations",
            "build_hourly",
            "blackout",
            "sensor",
            "temp_jumps",
            "build_tmax_daily_series",
            "in_day_window",
            "classify_day_regime",
            "station_tmax",
            "build_station_delta",
            "cloud_oktas",
            "monthly_coverage",
            "seasonal_coverage",
            "season_for_month",
        ),
    ),
    (
        "tmax_settlement_and_bucket_router",
        "legacy/paris_dual_readiness/tmax_settlement.py",
        "phase_3_after_settlement_tests",
        "Tmax market event loading, settlement verification, source router, bucket mapping",
        (
            "load_tmax_events",
            "build_tmax_settlement",
            "build_tmax_source_aligned",
            "tmax_resolution",
            "infer_station",
            "market_buckets",
            "winning_bucket",
            "normalize_temp",
            "tmax_bucket",
            "round_half_up",
            "yes_price",
        ),
    ),
    (
        "tmin_archive_and_calibration",
        "legacy/paris_dual_readiness/tmin_model.py",
        "phase_3_after_tmin_tests",
        "Tmin archive extension, monthly/RCP stats, bucket and calibration helpers",
        (
            "PARIS_TMIN",
            "build_tmin",
            "tmin_model",
            "tmin_bucket",
        ),
    ),
    (
        "report_renderers",
        "legacy/paris_dual_readiness/renderers.py",
        "phase_3_after_snapshot_tests",
        "Markdown/report rendering functions; should move after output snapshot tests",
        ("render_",),
    ),
    (
        "tmax_regime_and_model_calibration",
        "legacy/paris_dual_readiness/tmax_model.py",
        "phase_3_after_model_tests",
        "Tmax regime stats, previous-run forecast alignment, and model calibration",
        (
            "build_tmax_regime",
            "build_tmax_seasonal",
            "load_previous_runs",
            "build_tmax_model",
            "build_tmax_source_aware_model",
            "build_forecast_tmax",
            "model_metrics",
            "error_metrics",
            "choose_best_model",
            "metric_line",
        ),
    ),
    (
        "readiness_matrix_and_passport",
        "legacy/paris_dual_readiness/readiness.py",
        "phase_3_after_readiness_tests",
        "readiness matrix and passport aggregation helpers",
        ("build_readiness_matrix", "settlement_verified_count"),
    ),
    (
        "shared_io_and_format_helpers",
        "legacy/paris_dual_readiness/io_format.py",
        "phase_2_helper_extraction",
        "small local IO/formatting utilities that can be extracted after compatibility tests",
        (
            "json_list",
            "temp_bucket_sort_key",
            "present_",
            "mean_present",
            "top_counter",
            "_safe_float",
            "fmt",
            "_one_hour",
            "load_csv_rows",
            "write_csv",
            "write_text",
        ),
    ),
]


def _matches(name: str, patterns: Sequence[str]) -> bool:
    return any(name == pattern or name.startswith(pattern) or pattern in name for pattern in patterns)


def owner_for(symbol: Mapping[str, object]) -> tuple[str, str, str, str]:
    name = str(symbol.get("name") or "")
    if name.startswith("render_"):
        return (
            "report_renderers",
            "legacy/paris_dual_readiness/renderers.py",
            "phase_3_after_snapshot_tests",
            "Markdown/report rendering functions; should move after output snapshot tests",
        )
    for group, target, phase, rationale, patterns in OWNER_RULES:
        if _matches(name, patterns):
            return group, target, phase, rationale
    return (
        "manual_review_residual",
        "legacy/paris_dual_readiness/manual_review.py",
        "phase_3_manual_review",
        "residual symbols need owner decision before any move",
    )


def build_split_map(module_path: str, *, root: Path = ROOT) -> dict[str, object]:
    api_payload = api_review.build_api_review(root=root, module_path=module_path)
    symbols = [row for row in api_payload.get("symbols", []) if isinstance(row, Mapping)]
    grouped: dict[tuple[str, str, str, str], list[Mapping[str, object]]] = {}
    for symbol in symbols:
        grouped.setdefault(owner_for(symbol), []).append(symbol)

    rows: list[SplitMapRow] = []
    for (group, target, phase, rationale), members in sorted(grouped.items()):
        lines = [int(member.get("line_start") or 0) for member in members]
        ends = [int(member.get("line_end") or 0) for member in members]
        rows.append(
            SplitMapRow(
                group=group,
                target_path=target,
                migration_phase=phase,
                rationale=rationale,
                symbol_count=len(members),
                public_symbols=sum(1 for member in members if member.get("public") and member.get("kind") != "constant"),
                line_start=min(lines) if lines else 0,
                line_end=max(ends) if ends else 0,
                symbols=", ".join(str(member.get("name") or "") for member in members),
            )
        )
    rows.sort(key=lambda row: (row.migration_phase, row.group))
    by_phase = Counter(row.migration_phase for row in rows)
    return {
        "schema_version": 1,
        "mode": "package_module_split_map",
        "read_only": True,
        "module_path": module_path,
        "source_api_review_mode": api_payload.get("mode"),
        "summary": {
            "groups": len(rows),
            "symbols": sum(row.symbol_count for row in rows),
            "public_symbols": sum(row.public_symbols for row in rows),
            "by_phase": dict(sorted(by_phase.items())),
            "next_action": "add characterization/snapshot tests for each group before moving symbols",
        },
        "groups": [asdict(row) for row in rows],
    }


def write_outputs(payload: Mapping[str, object], *, output_dir: Path = REPORT_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    module_path = str(payload.get("module_path") or "module")
    slug = api_review.slug_for(module_path)
    json_path = output_dir / f"package_module_split_map_{slug}.json"
    csv_path = output_dir / f"package_module_split_map_{slug}.csv"
    md_path = output_dir / f"package_module_split_map_{slug}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rows = [row for row in payload.get("groups", []) if isinstance(row, Mapping)]
    fieldnames = [
        "group",
        "target_path",
        "migration_phase",
        "rationale",
        "symbol_count",
        "public_symbols",
        "line_start",
        "line_end",
        "symbols",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})

    summary = payload.get("summary")
    summary_map = summary if isinstance(summary, Mapping) else {}
    lines = [
        "# Package Module Split Map",
        "",
        f"- Module: `{module_path}`",
        f"- Read only: `{payload.get('read_only')}`",
        f"- Groups: `{summary_map.get('groups')}`",
        f"- Symbols: `{summary_map.get('symbols')}`",
        f"- Public symbols: `{summary_map.get('public_symbols')}`",
        f"- By phase: `{summary_map.get('by_phase')}`",
        f"- Next action: `{summary_map.get('next_action')}`",
        "",
        "## Proposed Owners",
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"### `{row.get('group')}`",
                "",
                f"- Target: `{row.get('target_path')}`",
                f"- Phase: `{row.get('migration_phase')}`",
                f"- Symbols: `{row.get('symbol_count')}` public=`{row.get('public_symbols')}` lines=`{row.get('line_start')}-{row.get('line_end')}`",
                f"- Rationale: {row.get('rationale')}",
                f"- Members: `{row.get('symbols')}`",
                "",
            ]
        )
    md_path.write_text("\n".join(lines), encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_path", help="Tracked package module path")
    parser.add_argument("--no-write", action="store_true", help="Print summary without writing outputs.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_split_map(args.module_path)
    if not args.no_write:
        write_outputs(payload)
    summary = payload["summary"]
    print(
        "package_module_split_map "
        f"module={payload['module_path']} "
        f"groups={summary['groups']} "
        f"symbols={summary['symbols']} "
        f"public_symbols={summary['public_symbols']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
