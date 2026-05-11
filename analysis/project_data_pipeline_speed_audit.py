# ARCH_TAG: analysis

from __future__ import annotations

import sys
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"
RUNTIME_DIR = ROOT / "runtime"


OUT_SPEED_MD = REPORTS_DIR / "runtime_speed_profile.md"
OUT_LATENCY_CSV = REPORTS_DIR / "data_pipeline_latency_matrix.csv"
OUT_CACHE_MD = REPORTS_DIR / "cache_ttl_candidate_plan.md"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def age_minutes(now: datetime, path: Path) -> Optional[float]:
    if not path.exists():
        return None
    return max(0.0, (now.timestamp() - path.stat().st_mtime) / 60.0)


def fmt_age_minutes(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}"


def fmt_age_compact(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    if value < 60:
        return f"{value:.0f}m"
    return f"{value/60.0:.1f}h"


def iter_candidate_dirs(root: Path) -> List[Path]:
    dirs = [
        root / "reports" / "analysis",
        root / "data",
        root / "data-passive",
        root / "logs-passive",
    ]
    return [d for d in dirs if d.exists() and d.is_dir()]


def scan_largest_files(now: datetime, *, min_bytes: int = 1_000_000, limit: int = 30) -> List[Tuple[str, int, str]]:
    rows: List[Tuple[str, int, str]] = []
    for base in iter_candidate_dirs(ROOT):
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            try:
                size = path.stat().st_size
            except FileNotFoundError:
                continue
            if size < min_bytes:
                continue
            rel = str(path.relative_to(ROOT))
            age = fmt_age_compact(age_minutes(now, path))
            rows.append((rel, size, age))
    rows.sort(key=lambda item: (-item[1], item[0]))
    return rows[:limit]


def render_speed_profile(now: datetime, largest: Sequence[Tuple[str, int, str]]) -> str:
    lines: List[str] = []
    lines.append("# Runtime Speed Profile (Static)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    lines.append("- Method: static artifact scan (no live profiling / no runtime behavior changes).")
    lines.append("")
    lines.append("## Largest Hotspot Candidates (>1MB)")
    lines.append("")
    if not largest:
        lines.append("_none_")
        lines.append("")
        return "\n".join(lines)
    for rel, size, age in largest:
        lines.append(f"- `{rel}`: {size/1_000_000:.1f}MB, age ~{age}")
    lines.append("")
    lines.append("## Safe-now Speed Ideas (No Truth Changes)")
    lines.append("")
    speed_ideas = [
        "- Prefer reading `*_matrix.csv` artifacts instead of raw JSONL/CSV when generating nightly summaries.",
        "- Avoid full re-reads of append-only logs (e.g., `preview_gate_history.csv`); use tail-only parsing for dashboards.",
        "- Keep large passive data (`data/**`) out of product-control scans unless explicitly required by a check.",
    ]
    history_csv = REPORTS_DIR / "preview_gate_history.csv"
    rollup_json = REPORTS_DIR / "preview_gate_rollup.json"
    if history_csv.exists() and rollup_json.exists():
        speed_ideas.insert(
            1,
            "- Preview gate dashboards: prefer `reports/analysis/preview_gate_rollup.json` over parsing `preview_gate_history.csv` each cycle.",
        )
    lines.extend(speed_ideas)
    lines.append("")
    return "\n".join(lines)


@dataclass(frozen=True)
class LatencyRow:
    artifact: str
    path: str
    age_minutes: Optional[float]
    bytes: Optional[int]
    notes: str


def build_latency_rows(now: datetime) -> List[LatencyRow]:
    targets = [
        ("runtime_state", RUNTIME_DIR / "polymeteo_minute_state.json", ""),
        ("runtime_source_report", REPORTS_DIR / "runtime_source_status_report.md", "runtime report can be stale; prefer minute-state JSON"),
        (
            "runtime_source_snapshot",
            REPORTS_DIR / "runtime_source_status_snapshot.md",
            "fresh runtime source snapshot derived from minute-state JSON",
        ),
        ("source_preflight_matrix", REPORTS_DIR / "source_preflight_matrix.csv", ""),
        ("source_preflight_summary", REPORTS_DIR / "source_preflight_summary.md", ""),
        ("source_runtime_preflight_diff", REPORTS_DIR / "source_runtime_preflight_diff.md", ""),
        ("reliability_gate_matrix", REPORTS_DIR / "reliability_gate_matrix.csv", ""),
        ("reliability_gate_summary", REPORTS_DIR / "reliability_gate_summary.md", ""),
        ("clob_integrity_matrix", REPORTS_DIR / "clob_snapshot_integrity_matrix.csv", ""),
        ("settlement_freshness_matrix", REPORTS_DIR / "settlement_evidence_freshness_matrix.csv", ""),
        ("verification_learning_coverage", REPORTS_DIR / "verification_learning_coverage.csv", ""),
    ]
    rows: List[LatencyRow] = []
    for artifact, path, notes in targets:
        if not path.exists():
            rows.append(LatencyRow(artifact=artifact, path=str(path.relative_to(ROOT)), age_minutes=None, bytes=None, notes="missing"))
            continue
        stat = path.stat()
        rows.append(
            LatencyRow(
                artifact=artifact,
                path=str(path.relative_to(ROOT)),
                age_minutes=age_minutes(now, path),
                bytes=stat.st_size,
                notes=notes,
            )
        )
    rows.sort(key=lambda row: (row.age_minutes is None, -(row.age_minutes or 0.0), row.artifact))
    return rows


def write_latency_csv(path: Path, rows: Sequence[LatencyRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["artifact", "path", "age_minutes", "bytes", "notes"])
        for row in rows:
            writer.writerow([row.artifact, row.path, fmt_age_minutes(row.age_minutes), row.bytes or "", row.notes])


def render_cache_plan(now: datetime) -> str:
    return "\n".join(
        [
            "# Cache TTL Candidate Plan (Report-Only)",
            "",
            f"- Generated at (UTC): `{iso(now)}`",
            "- Scope: report generation / dashboards only. No truth/threshold/trading behavior changes.",
            "",
            "| Data surface | Suggested TTL | Risk | Notes |",
            "| --- | --- | --- | --- |",
            "| Source preflight probes | 10–30m | low | Avoid hammering probes; surface last probe time clearly. |",
            "| Runtime source report table | 5–15m | low | Treat stale runtime report as informational only; prefer minute-state JSON for freshness. |",
            "| CLOB/market snapshots (when live fetch disabled) | 60m | low | When live fetch is blocked, cache is effectively infinite; label as stale. |",
            "| Preview gate history summaries | 5–15m | low | Summaries can be cached; history remains append-only. |",
            "| Settlement evidence reconciliation | 12–24h | medium | Only if explicitly labeled; never used as settlement truth directly. |",
            "",
        ]
    )


def main() -> int:
    now = utc_now()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_SPEED_MD.write_text(render_speed_profile(now, scan_largest_files(now)), encoding="utf-8")
    write_latency_csv(OUT_LATENCY_CSV, build_latency_rows(now))
    OUT_CACHE_MD.write_text(render_cache_plan(now), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
