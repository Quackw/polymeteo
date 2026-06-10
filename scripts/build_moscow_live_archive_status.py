from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]

import sys

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from legacy.project_moscow_live_archive import LIVE_ARCHIVE_PATH, load_moscow_live_archive  # noqa: E402


STATUS_MD_PATH = Path("reports/analysis/moscow_live_archive_status.md")
STATUS_CSV_PATH = Path("reports/analysis/moscow_live_archive_status.csv")


def _parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _fmt_pct(value: Optional[float]) -> str:
    return "" if value is None else f"{value * 100:.1f}%"


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "metric",
        "value",
        "note",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def build_status(root: Path, archive_path: Path = LIVE_ARCHIVE_PATH) -> Dict[str, Any]:
    rows = load_moscow_live_archive(archive_path)
    obs_times = [_parse_dt(row.get("obs_time_utc")) for row in rows]
    obs_times = [value for value in obs_times if value is not None]
    recorded_times = [_parse_dt(row.get("recorded_at_utc")) for row in rows]
    recorded_times = [value for value in recorded_times if value is not None]
    source_counts = Counter(str(row.get("source_name") or "unknown") for row in rows)
    quality_counts = Counter(str(row.get("source_quality") or "unknown") for row in rows)
    row_keys = [str(row.get("row_key") or "") for row in rows if row.get("row_key")]
    duplicate_count = len(row_keys) - len(set(row_keys))
    latest = max(recorded_times) if recorded_times else None
    now = datetime.now(timezone.utc)
    latest_age_min = ((now - latest).total_seconds() / 60.0) if latest else None
    temp_count = sum(1 for row in rows if row.get("temperature_c") not in (None, ""))
    raw_count = sum(1 for row in rows if row.get("raw_observation"))
    cached_count = sum(1 for row in rows if "cache" in str(row.get("source_quality", "")).lower())
    metrics = {
        "rows": len(rows),
        "unique_row_keys": len(set(row_keys)),
        "duplicate_row_keys": duplicate_count,
        "obs_start_utc": min(obs_times).isoformat(timespec="minutes").replace("+00:00", "Z") if obs_times else "",
        "obs_end_utc": max(obs_times).isoformat(timespec="minutes").replace("+00:00", "Z") if obs_times else "",
        "latest_recorded_at_utc": latest.isoformat(timespec="minutes").replace("+00:00", "Z") if latest else "",
        "latest_age_min": round(latest_age_min, 1) if latest_age_min is not None else "",
        "temperature_coverage": (temp_count / len(rows)) if rows else None,
        "raw_metar_coverage": (raw_count / len(rows)) if rows else None,
        "cached_row_share": (cached_count / len(rows)) if rows else None,
        "top_sources": ", ".join(f"{source}:{count}" for source, count in source_counts.most_common(5)),
        "quality_mix": ", ".join(f"{quality}:{count}" for quality, count in quality_counts.most_common(5)),
    }
    status_rows = [
        {"metric": "rows", "value": metrics["rows"], "note": "live rows accumulated by passive Moscow archive"},
        {"metric": "unique_row_keys", "value": metrics["unique_row_keys"], "note": "deduplicated observation keys"},
        {"metric": "duplicate_row_keys", "value": metrics["duplicate_row_keys"], "note": "should remain zero"},
        {"metric": "obs_start_utc", "value": metrics["obs_start_utc"], "note": "first observation timestamp"},
        {"metric": "obs_end_utc", "value": metrics["obs_end_utc"], "note": "last observation timestamp"},
        {"metric": "latest_age_min", "value": metrics["latest_age_min"], "note": "freshness of archive write"},
        {"metric": "temperature_coverage", "value": _fmt_pct(metrics["temperature_coverage"]), "note": "temperature present"},
        {"metric": "raw_metar_coverage", "value": _fmt_pct(metrics["raw_metar_coverage"]), "note": "raw METAR present"},
        {"metric": "cached_row_share", "value": _fmt_pct(metrics["cached_row_share"]), "note": "cached rows are support-only"},
        {"metric": "top_sources", "value": metrics["top_sources"], "note": "source distribution"},
        {"metric": "quality_mix", "value": metrics["quality_mix"], "note": "quality labels"},
    ]
    _write_csv(root / STATUS_CSV_PATH, status_rows)

    if rows:
        verdict = "ACTIVE"
        decision = "Moscow live archive is collecting passive rows; keep it support/shadow until a sustained window exists."
    else:
        verdict = "WAITING_FOR_FIRST_ROW"
        decision = "Accumulator is installed, but no live row has been captured yet in this archive file."
    lines = [
        "# Moscow Live Archive Status",
        "",
        f"- Verdict: `{verdict}`.",
        f"- Archive path: `{archive_path}`.",
        f"- Rows: `{metrics['rows']}`.",
        f"- Unique row keys: `{metrics['unique_row_keys']}`; duplicates: `{metrics['duplicate_row_keys']}`.",
        f"- Observation range: `{metrics['obs_start_utc']}` → `{metrics['obs_end_utc']}`.",
        f"- Latest write age: `{metrics['latest_age_min']}` minutes.",
        f"- Temperature coverage: `{_fmt_pct(metrics['temperature_coverage'])}`.",
        f"- Raw METAR coverage: `{_fmt_pct(metrics['raw_metar_coverage'])}`.",
        f"- Cached row share: `{_fmt_pct(metrics['cached_row_share'])}`.",
        f"- Sources: `{metrics['top_sources']}`.",
        f"- Quality mix: `{metrics['quality_mix']}`.",
        "",
        "## Operational Decision",
        "",
        f"- {decision}",
        "- This file is observational memory only; it does not alter live truth, alerts, thresholds, or market decisions.",
    ]
    (root / STATUS_MD_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / STATUS_MD_PATH).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"verdict": verdict, **metrics, "paths": [str(root / STATUS_MD_PATH), str(root / STATUS_CSV_PATH)]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Moscow live archive status artifacts.")
    parser.add_argument("--root", default=str(REPO_ROOT))
    parser.add_argument("--archive-path", default=str(LIVE_ARCHIVE_PATH))
    args = parser.parse_args()
    result = build_status(Path(args.root), Path(args.archive_path))
    import json

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
