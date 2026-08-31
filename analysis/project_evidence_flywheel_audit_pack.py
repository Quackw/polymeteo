# ARCH_TAG: analysis

from __future__ import annotations

import sys
import csv
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"


RELIABILITY_MATRIX = REPORTS_DIR / "reliability_gate_matrix.csv"
CLOB_MATRIX = REPORTS_DIR / "clob_snapshot_integrity_matrix.csv"
SETTLEMENT_MATRIX = REPORTS_DIR / "settlement_evidence_freshness_matrix.csv"
LEARNING_COVERAGE = REPORTS_DIR / "verification_learning_coverage.csv"
PREFLIGHT_SUMMARY = REPORTS_DIR / "source_preflight_summary.md"


EVIDENCE_STATUS_MD = REPORTS_DIR / "evidence_flywheel_status.md"
BACKTEST_FRESHNESS_MD = REPORTS_DIR / "backtest_freshness_audit.md"
MODEL_VS_REALITY_CSV = REPORTS_DIR / "model_vs_reality_coverage.csv"
MISSING_LEARNING_MD = REPORTS_DIR / "missing_learning_fields.md"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: Sequence[str], rows: Iterable[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def age_minutes(now: datetime, path: Path) -> Optional[float]:
    if not path.exists():
        return None
    return max(0.0, (now.timestamp() - path.stat().st_mtime) / 60.0)


def fmt_age_minutes(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f} min"


def fmt_age_hours(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}"


def parse_ratio(value: str) -> Tuple[Optional[int], Optional[int]]:
    value = (value or "").strip()
    match = re.match(r"^(\d+)\s*/\s*(\d+)", value)
    if not match:
        return (None, None)
    return (int(match.group(1)), int(match.group(2)))


def render_evidence_status(
    now: datetime,
    *,
    reliability_rows: Sequence[Dict[str, str]],
    clob_rows: Sequence[Dict[str, str]],
    settlement_rows: Sequence[Dict[str, str]],
    learning_rows: Sequence[Dict[str, str]],
) -> str:
    locked = [row for row in reliability_rows if str(row.get("reliability") or "").strip().upper() == "TRADING_LOCKED"]
    locked.sort(key=lambda row: str(row.get("city_key") or ""))

    too_sparse = [row for row in learning_rows if str(row.get("coverage_status") or "").strip().lower() == "too_sparse"]
    too_sparse.sort(key=lambda row: float(row.get("completeness_pct") or 0.0))

    inputs = [
        (PREFLIGHT_SUMMARY, "reports/analysis/source_preflight_summary.md"),
        (RELIABILITY_MATRIX, "reports/analysis/reliability_gate_matrix.csv"),
        (CLOB_MATRIX, "reports/analysis/clob_snapshot_integrity_matrix.csv"),
        (SETTLEMENT_MATRIX, "reports/analysis/settlement_evidence_freshness_matrix.csv"),
        (LEARNING_COVERAGE, "reports/analysis/verification_learning_coverage.csv"),
    ]

    lines: List[str] = []
    lines.append("# Evidence Flywheel Status")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    lines.append("")
    lines.append("## Inputs Used")
    lines.append("")
    for path, label in inputs:
        lines.append(f"- `{label}` (age ~{fmt_age_minutes(age_minutes(now, path))})")
    lines.append("")

    lines.append("## Snapshot")
    lines.append("")
    lines.append(f"- Cities trading-locked by gate: {len(locked)}.")
    if locked:
        for row in locked:
            city = row.get("city") or row.get("city_key") or "unknown"
            weakest = row.get("weakest_link") or row.get("settlement_gate") or "unknown"
            lines.append(f"  - {city} ({row.get('city_key')}): {weakest}")
    lines.append("")
    lines.append(f"- Learning fields too sparse: {len(too_sparse)}.")
    if too_sparse:
        for row in too_sparse:
            field = row.get("field") or "field"
            pct = row.get("completeness_pct") or "0"
            impact = row.get("learning_impact") or ""
            lines.append(f"  - {field}: {pct}% ({impact})")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_backtest_freshness(now: datetime) -> str:
    targets = [
        ROOT / "legacy/backtest.py",
        ROOT / "backtest_results.json",
        REPORTS_DIR / "backtest_city_dashboard.csv",
        REPORTS_DIR / "backtest_lineage_audit.csv",
        REPORTS_DIR / "backtest_closeout_accumulator.csv",
        REPORTS_DIR / "backtest_runtime_guard.md",
        REPORTS_DIR / "backtest_runtime_guard.csv",
    ]
    rows: List[Tuple[str, Optional[float], int]] = []
    for path in targets:
        if not path.exists():
            continue
        age_h = max(0.0, (now.timestamp() - path.stat().st_mtime) / 3600.0)
        rows.append((str(path.relative_to(ROOT)), age_h, path.stat().st_size))
    rows.sort(key=lambda item: (-(item[1] or 0.0), item[0]))

    lines: List[str] = []
    lines.append("# Backtest Freshness Audit")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    lines.append("")
    lines.append("| Artifact | Age (hours) | Bytes |")
    lines.append("| --- | ---: | ---: |")
    if not rows:
        lines.append("| _none_ |  |  |")
    else:
        for rel, age_h, size in rows:
            lines.append(f"| `{rel}` | {fmt_age_hours(age_h)} | {size} |")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- This is an mtime-based freshness check; it does not validate backtest correctness or coverage.")
    lines.append("")
    return "\n".join(lines)


def build_model_vs_reality_rows(
    reliability_rows: Sequence[Dict[str, str]],
    settlement_rows: Sequence[Dict[str, str]],
    clob_rows: Sequence[Dict[str, str]],
) -> List[Dict[str, object]]:
    settlement_by_key = {str(row.get("city_key") or ""): row for row in settlement_rows if row.get("city_key")}
    clob_by_key = {str(row.get("city_key") or ""): row for row in clob_rows if row.get("city_key")}

    out: List[Dict[str, object]] = []
    for row in reliability_rows:
        city_key = str(row.get("city_key") or "")
        if not city_key:
            continue
        city = row.get("city") or city_key
        reliability = row.get("reliability") or ""

        settlement = settlement_by_key.get(city_key, {})
        clob = clob_by_key.get(city_key, {})

        settlement_rows_count = int(settlement.get("settlement_sample_size") or 0)
        match_rate = str(settlement.get("match_rate") or "")
        matches, _total = parse_ratio(match_rate)
        closed_rows = matches if matches is not None else 0

        out.append(
            {
                "city_key": city_key,
                "city": city,
                "reliability": reliability,
                "has_settlement_verification": "yes" if settlement_rows_count > 0 else "no",
                "settlement_rows": settlement_rows_count,
                "closed_rows": closed_rows,
                "latest_settlement_date": settlement.get("latest_settlement_evidence_date") or "n/a",
                "clob_unique_snapshots": int(clob.get("unique_market_snapshots") or 0),
                "clob_unique_closed_markets": int(clob.get("unique_closed_markets") or 0),
                "latest_market_snapshot_date": clob.get("latest_market_snapshot_date") or settlement.get("latest_clob_snapshot_date") or "n/a",
            }
        )
    out.sort(key=lambda r: str(r.get("city_key")))
    return out


def render_missing_learning_fields(now: datetime, learning_rows: Sequence[Dict[str, str]]) -> str:
    lines: List[str] = []
    lines.append("# Missing Learning Fields (Night Audit)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    lines.append("")
    lines.append("## Observed Coverage Signals")
    lines.append("")
    for row in learning_rows:
        field = row.get("field") or "field"
        status = row.get("coverage_status") or "unknown"
        pct = row.get("completeness_pct") or "0"
        lines.append(f"- `{field}`: {status} ({pct}%)")
    lines.append("")
    lines.append("## Required (from charter)")
    lines.append("")
    lines.extend(
        [
            "- peak timing",
            "- actual max/min",
            "- model forecast at issue time",
            "- market line/odds at decision time",
            "- source QC snapshot",
        ]
    )
    lines.append("")
    too_sparse = [row for row in learning_rows if str(row.get("coverage_status") or "").strip().lower() == "too_sparse"]
    if too_sparse:
        lines.append("## Priority Gaps")
        lines.append("")
        for row in too_sparse:
            field = row.get("field") or "field"
            impact = row.get("learning_impact") or ""
            lines.append(f"- `{field}`: {impact}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    now = utc_now()
    reliability_rows = read_csv(RELIABILITY_MATRIX)
    clob_rows = read_csv(CLOB_MATRIX)
    settlement_rows = read_csv(SETTLEMENT_MATRIX)
    learning_rows = read_csv(LEARNING_COVERAGE)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    EVIDENCE_STATUS_MD.write_text(
        render_evidence_status(
            now,
            reliability_rows=reliability_rows,
            clob_rows=clob_rows,
            settlement_rows=settlement_rows,
            learning_rows=learning_rows,
        ),
        encoding="utf-8",
    )
    BACKTEST_FRESHNESS_MD.write_text(render_backtest_freshness(now), encoding="utf-8")

    model_rows = build_model_vs_reality_rows(reliability_rows, settlement_rows, clob_rows)
    write_csv(
        MODEL_VS_REALITY_CSV,
        fieldnames=[
            "city_key",
            "city",
            "reliability",
            "has_settlement_verification",
            "settlement_rows",
            "closed_rows",
            "latest_settlement_date",
            "clob_unique_snapshots",
            "clob_unique_closed_markets",
            "latest_market_snapshot_date",
        ],
        rows=model_rows,
    )
    MISSING_LEARNING_MD.write_text(render_missing_learning_fields(now, learning_rows), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
