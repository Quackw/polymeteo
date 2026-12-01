#!/usr/bin/env python3
"""Replay five July 24 Asia cases without treating screenshots as settlement."""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from analysis.aviation_weather_decision import (
    AviationWeatherSnapshot,
    evaluate_aviation_weather,
)


def parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def wu_max(path: Path) -> float | None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    values = [
        float(row["temp"])
        for row in payload.get("observations") or ()
        if row.get("temp") is not None
    ]
    return max(values) if values else None


def add_energy_changes(
    snapshot: AviationWeatherSnapshot,
    previous: AviationWeatherSnapshot | None,
) -> AviationWeatherSnapshot:
    if previous is None:
        return snapshot
    now = parse_time(snapshot.observed_at_utc)
    then = parse_time(previous.observed_at_utc)
    if now is None or then is None:
        return snapshot
    elapsed = (now - then).total_seconds() / 60.0
    if not 5 <= elapsed <= 90:
        return snapshot
    changes: dict[str, float] = {"observation_cadence_minutes": elapsed}
    if (
        15 <= elapsed <= 45
        and snapshot.cloud_cover_pct is not None
        and previous.cloud_cover_pct is not None
    ):
        changes["cloud_cover_change_30m_pct"] = (
            snapshot.cloud_cover_pct - previous.cloud_cover_pct
        )
    if (
        15 <= elapsed <= 45
        and snapshot.shortwave_wm2 is not None
        and previous.shortwave_wm2 is not None
    ):
        changes["shortwave_change_30m_wm2"] = (
            snapshot.shortwave_wm2 - previous.shortwave_wm2
        )
    return replace(snapshot, **changes) if changes else snapshot


def market_winner(rows: list[dict[str, str]], station: str, bucket: int) -> dict[str, Any]:
    matches = [
        row for row in rows
        if row.get("station") == station
        and row.get("date") == "2026-07-24"
        and row.get("side") == "BUY YES"
        and row.get("bucket") == str(bucket)
    ]
    if not matches:
        return {}
    row = matches[0]
    return {
        "first_ask": float(row["first_ask"]),
        "peak_ask": float(row["peak_ask"]),
        "latest_ask": float(row["latest_ask"]),
        "fill_proven": row.get("fill_proven") == "True",
        "proof_quality": row.get("proof_quality"),
    }


def replay(args: argparse.Namespace) -> dict[str, Any]:
    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    cases = truth["cases"]
    aviation = defaultdict(list)
    for row in load_jsonl(args.aviation):
        station = str(row.get("icao") or "")
        if station in cases and row.get("local_date") == truth["date"]:
            aviation[station].append(row)
    with args.market.open(encoding="utf-8", newline="") as stream:
        market_rows = list(csv.DictReader(stream))

    output_cases: dict[str, Any] = {}
    for station, manifest in cases.items():
        rows = sorted(
            aviation.get(station, ()),
            key=lambda row: (
                parse_time((row.get("weather_snapshot") or {}).get("observed_at_utc", ""))
                or datetime.min.replace(tzinfo=timezone.utc)
            ),
        )
        before = Counter()
        after = Counter()
        first_allow_before = None
        first_allow_after = None
        internal_max = None
        previous = None
        clearing_events = []
        for row in rows:
            snapshot = AviationWeatherSnapshot(**row["weather_snapshot"])
            recorded = row["decision"]
            before[recorded["verdict"]] += 1
            if (
                recorded.get("recommended_gate") == "allow_shadow_review"
                and first_allow_before is None
            ):
                first_allow_before = snapshot.observed_at_utc
            snapshot = add_energy_changes(snapshot, previous)
            decision = evaluate_aviation_weather(snapshot)
            after[decision.verdict] += 1
            if decision.recommended_gate == "allow_shadow_review" and first_allow_after is None:
                first_allow_after = snapshot.observed_at_utc
            if any("rapid clearing" in item for item in decision.supporting_factors):
                clearing_events.append(snapshot.observed_at_utc)
            if snapshot.observed_max_c is not None:
                internal_max = max(internal_max or snapshot.observed_max_c, snapshot.observed_max_c)
            previous = snapshot

        visual_bucket = int(manifest["visual_market_bucket_c"])
        source_max = wu_max(args.wu_dir / f"{station}_wu.json")
        divergent = len({
            value for value in (visual_bucket, source_max, internal_max)
            if value is not None
        }) > 1
        output_cases[station] = {
            "city": manifest["city"],
            "visual_market_bucket_c": visual_bucket,
            "visual_outcome_is_not_financial_settlement": True,
            "wu_api_max_c": source_max,
            "internal_observed_max_c": internal_max,
            "truth_sources_diverge": divergent,
            "snapshots": len(rows),
            "recorded_verdict_counts": dict(before),
            "replayed_verdict_counts": dict(after),
            "first_allow_before": first_allow_before,
            "first_allow_after": first_allow_after,
            "rapid_clearing_events": clearing_events,
            "winning_market_quote_summary": market_winner(
                market_rows, station, visual_bucket
            ),
        }

    return {
        "schema_version": "july24_five_city_forensic_replay_v1",
        "replay_only": True,
        "prospective_sample": False,
        "date": truth["date"],
        "outcome_provenance": truth["provenance"],
        "official_api_verified": truth["official_api_verified"],
        "financial_settlement_allowed": False,
        "cases": output_cases,
        "summary": {
            "cases": len(output_cases),
            "source_divergence_cases": sum(
                row["truth_sources_diverge"] for row in output_cases.values()
            ),
            "cases_with_executable_winner_series": sum(
                bool(row["winning_market_quote_summary"].get("fill_proven"))
                for row in output_cases.values()
            ),
            "corrections_tested": [
                "provisional_outcome_separation",
                "station_specific_observation_cadence_grace",
                "rapid_cloud_clearing_and_radiation_recovery",
            ],
        },
        "safety": {
            "paper_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_limits_changed": False,
            "live_flags_changed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--aviation", type=Path, required=True)
    parser.add_argument("--market", type=Path, required=True)
    parser.add_argument("--wu-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = replay(args)
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
