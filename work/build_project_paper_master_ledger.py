#!/usr/bin/env python3
"""Build the canonical read-only Polymeteo paper accounting ledger."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.project_paper_master_ledger import (  # noqa: E402
    build_master,
    file_manifest,
    normalize_degree_state,
    normalize_airport_transition_shadow_state,
    normalize_full_passports,
    normalize_post_peak_v11_state,
    normalize_telegram_reconciliation,
    read_json,
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else ["model_position_key"]
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(incoming, path)


def write_markdown(path: Path, payload: dict[str, Any]) -> None:
    summary = payload["summary"]
    overall = summary["all_versioned_positions"]
    clean = summary["clean_evidence_positions"]
    lines = [
        "# Polymeteo Project Paper Master Ledger",
        "",
        f"Generated: `{payload['generated_at_utc']}`",
        "",
        "Cross-version PnL is deliberately not treated as one additive portfolio.",
        "",
        f"- versioned positions: `{overall['positions']}`",
        f"- closed: `{overall['closed']}`",
        f"- wins/losses: `{overall['wins']}/{overall['losses']}`",
        f"- open or unscored: `{overall['open_or_unscored']}`",
        f"- clean-evidence wins/losses: `{clean['wins']}/{clean['losses']}`",
        f"- unique exchange exposures: `{summary['unique_exchange_exposures']}`",
        f"- overlapping exposures: `{summary['overlapping_exchange_exposures']}`",
        "",
        "| Lane | Positions | Closed | W/L | PnL after costs | Open/unscored |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for lane, row in summary["by_lane"].items():
        lines.append(
            f"| {lane} | {row['positions']} | {row['closed']} | "
            f"{row['wins']}/{row['losses']} | {row['pnl_after_costs_usd']} | "
            f"{row['open_or_unscored']} |"
        )
    lines += [
        "",
        "Safety: paper only; no orders, Telegram, live, or risk changes.",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def parse_degree(value: str) -> tuple[str, Path]:
    version, separator, raw_path = value.partition("=")
    if not separator or not version or not raw_path:
        raise argparse.ArgumentTypeError("degree input must be VERSION=PATH")
    return version, Path(raw_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telegram-reconciliation", type=Path)
    parser.add_argument("--full-passports", type=Path)
    parser.add_argument("--degree-state", action="append", type=parse_degree, default=[])
    parser.add_argument("--post-peak-v11-state", type=Path)
    parser.add_argument("--airport-transition-state", type=Path)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-csv", type=Path)
    parser.add_argument("--output-md", type=Path)
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    if args.telegram_reconciliation:
        sources.append(file_manifest(args.telegram_reconciliation))
        rows.extend(normalize_telegram_reconciliation(read_json(args.telegram_reconciliation)))
    if args.full_passports:
        sources.append(file_manifest(args.full_passports))
        rows.extend(normalize_full_passports(read_json(args.full_passports)))
    for version, path in args.degree_state:
        sources.append({**file_manifest(path), "model_version": version})
        rows.extend(normalize_degree_state(read_json(path), model_version=version))
    if args.post_peak_v11_state:
        sources.append(
            {
                **file_manifest(args.post_peak_v11_state),
                "model_version": "v11",
                "lane": "post_peak_upper_no",
            }
        )
        rows.extend(normalize_post_peak_v11_state(read_json(args.post_peak_v11_state)))
    if args.airport_transition_state and args.airport_transition_state.exists():
        sources.append({
            **file_manifest(args.airport_transition_state),
            "model_version": "airport_transition_shadow_v1",
            "lane": "airport_degree_transition",
        })
        rows.extend(
            normalize_airport_transition_shadow_state(
                read_json(args.airport_transition_state)
            )
        )

    payload = build_master(rows)
    payload["generated_at_utc"] = now_utc()
    payload["source_manifests"] = sources
    atomic_json(args.output_json, payload)
    if args.output_csv:
        write_csv(args.output_csv, payload["rows"])
    if args.output_md:
        write_markdown(args.output_md, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
