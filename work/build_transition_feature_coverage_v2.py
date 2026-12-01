#!/usr/bin/env python3
"""Build a compact read-only Transition V2 coverage report from atomic bundles."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import statistics
import sys
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from analysis.transition_feature_coverage_v2 import REQUIRED_FEATURES, audit_dataset_row


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 3)


def build_report(paths: Iterable[Path]) -> dict[str, Any]:
    totals = Counter()
    reasons = Counter()
    source_validation_reasons = Counter()
    stations: dict[str, Counter] = defaultdict(Counter)
    station_dates: dict[str, set[str]] = defaultdict(set)
    feature_counts = {name: Counter() for name in REQUIRED_FEATURES}
    lags: list[float] = []
    for path in paths:
        totals["bundle_count"] += 1
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                bundle = json.load(stream)
        except (OSError, json.JSONDecodeError, EOFError):
            totals["unreadable_count"] += 1
            reasons["ADAPTER_BUNDLE_UNREADABLE"] += 1
            continue
        request = bundle.get("request") if isinstance(bundle, dict) else {}
        request = request if isinstance(request, dict) else {}
        station = str(request.get("station") or "UNKNOWN").upper()
        local_date = str(request.get("local_date") or "")
        station_dates[station].add(local_date)
        stations[station]["bundle_count"] += 1
        result = adapt_station_max_jump_bundle(bundle)
        if result.row is None:
            totals["rejected_count"] += 1
            stations[station]["rejected_count"] += 1
            reasons[result.reason_code] += 1
            stations[station][f"reason:{result.reason_code}"] += 1
            if result.reason_code == "ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN":
                validation = bundle.get("validation")
                validation = validation if isinstance(validation, dict) else {}
                raw_reasons = validation.get("reasons")
                raw_reasons = raw_reasons if isinstance(raw_reasons, list) else []
                if not raw_reasons:
                    source_validation_reasons["SOURCE_REASON_MISSING"] += 1
                for source_reason in raw_reasons:
                    normalized = str(source_reason or "SOURCE_REASON_EMPTY")
                    source_validation_reasons[normalized] += 1
                    stations[station][f"source_reason:{normalized}"] += 1
            continue
        totals["frozen_count"] += 1
        stations[station]["frozen_count"] += 1
        audit = audit_dataset_row(result.row)
        if audit["model_ready"]:
            totals["model_ready_count"] += 1
            stations[station]["model_ready_count"] += 1
        for name, item in audit["feature_status"].items():
            feature_counts[name][item["status"]] += 1
        lag = result.row.get("feature_snapshot", {}).get(
            "reached_to_atomic_seconds", {}
        ).get("value")
        if isinstance(lag, (int, float)):
            lags.append(float(lag))
    station_rows = []
    for station in sorted(stations):
        counts = stations[station]
        station_reasons = {
            key.removeprefix("reason:"): value
            for key, value in sorted(counts.items()) if key.startswith("reason:")
        }
        station_source_reasons = {
            key.removeprefix("source_reason:"): value
            for key, value in sorted(counts.items())
            if key.startswith("source_reason:")
        }
        station_rows.append({
            "station": station,
            "date_count": len({value for value in station_dates[station] if value}),
            "bundle_count": counts["bundle_count"],
            "frozen_count": counts["frozen_count"],
            "rejected_count": counts["rejected_count"],
            "model_ready_count": counts["model_ready_count"],
            "rejection_reasons": station_reasons,
            "source_validation_reasons": station_source_reasons,
        })
    return {
        "schema_version": "transition_feature_coverage_v2_archive_report_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "archive_boundary": "LOCAL_READ_ONLY_COPY",
        "bundle_count": totals["bundle_count"],
        "unreadable_count": totals["unreadable_count"],
        "frozen_count": totals["frozen_count"],
        "rejected_count": totals["rejected_count"],
        "model_ready_count": totals["model_ready_count"],
        "decision": "READY_FOR_BASELINE" if totals["frozen_count"] and (
            totals["model_ready_count"] == totals["frozen_count"]
        ) else "NOT_READY_FOR_MODEL",
        "rejection_reasons": dict(reasons.most_common()),
        "source_validation_reasons": dict(source_validation_reasons.most_common()),
        "atomic_lag_seconds": {
            "sample_count": len(lags),
            "min": round(min(lags), 3) if lags else None,
            "median": round(statistics.median(lags), 3) if lags else None,
            "p95": _percentile(lags, 0.95),
            "max": round(max(lags), 3) if lags else None,
        },
        "feature_counts": {
            name: dict(sorted(counts.items())) for name, counts in feature_counts.items()
        },
        "stations": station_rows,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "economic_entries_created": 0,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lag = report["atomic_lag_seconds"]
    lines = [
        "# Transition Trading V2 — causal archive coverage",
        "",
        f"Generated UTC: `{report['generated_at_utc']}`",
        "",
        "## Итог",
        "",
        f"- Пакетов: **{report['bundle_count']}**",
        f"- Причинно заморожено: **{report['frozen_count']}**",
        f"- Видимо отклонено: **{report['rejected_count']}**",
        f"- Нечитаемо: **{report['unreadable_count']}**",
        f"- Полностью готово для модели: **{report['model_ready_count']}**",
        f"- Решение: **{report['decision']}**",
        "",
        "## Atomic lag",
        "",
        f"samples={lag['sample_count']}, min={lag['min']}s, median={lag['median']}s, "
        f"p95={lag['p95']}s, max={lag['max']}s.",
        "",
        "## Причины исключения",
        "",
    ]
    for reason, count in report["rejection_reasons"].items():
        lines.append(f"- `{reason}`: {count}")
    lines += ["", "### Исходные причины atomic validation", ""]
    for reason, count in report["source_validation_reasons"].items():
        lines.append(f"- `{reason}`: {count}")
    lines += ["", "## Покрытие обязательных признаков", ""]
    for name, counts in report["feature_counts"].items():
        rendered = ", ".join(f"{key}={value}" for key, value in counts.items())
        lines.append(f"- `{name}`: {rendered or 'нет строк'}")
    lines += [
        "", "## По станциям", "",
        "| Station | Days | Bundles | Frozen | Rejected | Model-ready |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in report["stations"]:
        lines.append(
            f"| {row['station']} | {row['date_count']} | {row['bundle_count']} | "
            f"{row['frozen_count']} | {row['rejected_count']} | "
            f"{row['model_ready_count']} |"
        )
    lines += [
        "", "## Safety", "",
        "Этот отчёт read-only. Он не создаёт proposal, owner, position или order и "
        "не влияет на действующую paper-когорту.", "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("capture_dir", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.capture_dir.glob("*/evidence_bundle.json.gz"))
    report = build_report(paths)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    args.markdown.write_text(render_markdown(report))
    print(json.dumps({
        key: report[key] for key in (
            "bundle_count", "frozen_count", "rejected_count",
            "unreadable_count", "model_ready_count", "decision",
        )
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
