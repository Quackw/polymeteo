#!/usr/bin/env python3
"""Compare IEM ASOS shadow previews against current Quant Memory archives.

This is a review gate, not a merge script. It identifies new backfill-support
days and existing-overlap conflicts before any archive promotion decision.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES, StationProfile  # noqa: E402


SHADOW_DAILY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_daily_preview.csv"
SHADOW_HOURLY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_hourly_preview.csv"
COMPARE_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_compare.csv"
COMPARE_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_compare.md"
MERGE_CANDIDATE_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_merge_candidate_daily.csv"


@dataclass(frozen=True)
class ExistingDaily:
    local_date: str
    daily_max_c: Optional[float]
    daily_max_time_local: str
    source: str
    observation_count: int
    quality_flag: str


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _safe_float(value: Any) -> Optional[float]:
    try:
        text = str(value or "").strip()
        if not text or text in {"M", "NULL", "None", "nan", "NaN"}:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _source_text(row: Dict[str, str]) -> str:
    for key in ("source_names", "source", "source_name"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def _time_text(row: Dict[str, str]) -> str:
    for key in ("daily_max_time_local", "tmax_time_local", "max_time_local"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def _observation_count(row: Dict[str, str]) -> int:
    for key in ("observation_count", "observations"):
        value = _safe_float(row.get(key))
        if value is not None:
            return int(value)
    return 0


def load_existing_daily(profile: StationProfile) -> Dict[str, ExistingDaily]:
    rows = _read_csv_rows(profile.daily_path)
    loaded: Dict[str, ExistingDaily] = {}
    for row in rows:
        local_date = str(row.get(profile.daily_date_column) or row.get("local_date") or row.get("date") or "").strip()
        if not local_date:
            continue
        loaded[local_date] = ExistingDaily(
            local_date=local_date,
            daily_max_c=_safe_float(row.get(profile.daily_tmax_column) or row.get("daily_max_c")),
            daily_max_time_local=_time_text(row),
            source=_source_text(row),
            observation_count=_observation_count(row),
            quality_flag=str(row.get("quality_flag") or "").strip(),
        )
    return loaded


def _archive_last_date(existing: Dict[str, ExistingDaily]) -> str:
    dates = sorted(existing)
    return dates[-1] if dates else ""


def _archive_last_tmax_date(existing: Dict[str, ExistingDaily]) -> str:
    dates = sorted(local_date for local_date, row in existing.items() if row.daily_max_c is not None)
    return dates[-1] if dates else ""


def classify_daily_delta(
    delta_c: Optional[float],
    existing: Optional[ExistingDaily],
    *,
    shadow_obs_count: int = 0,
    min_obs_for_candidate: int = 20,
) -> str:
    if existing is None:
        return "append_candidate"
    if existing.daily_max_c is None:
        return "fill_missing_existing"
    if delta_c is None:
        return "review"
    abs_delta = abs(delta_c)
    if abs_delta <= 0.2:
        return "match"
    if abs_delta <= 0.5:
        return "small_delta_review"
    if existing.observation_count and existing.observation_count < min_obs_for_candidate <= shadow_obs_count:
        return "replace_low_coverage_existing_review"
    return "conflict_review"


def compare_shadow_daily(
    shadow_rows: Sequence[Dict[str, str]],
    profiles: Dict[str, StationProfile],
    *,
    min_obs_for_candidate: int = 20,
) -> List[Dict[str, Any]]:
    existing_by_station = {
        icao: load_existing_daily(profile)
        for icao, profile in profiles.items()
        if icao in {str(row.get("icao") or "").upper() for row in shadow_rows}
    }
    compared: List[Dict[str, Any]] = []
    for row in shadow_rows:
        icao = str(row.get("icao") or "").upper()
        if icao not in profiles:
            continue
        local_date = str(row.get("local_date") or "").strip()
        if not local_date:
            continue
        shadow_tmax = _safe_float(row.get("daily_max_c"))
        obs_count = int(_safe_float(row.get("observation_count")) or 0)
        existing = existing_by_station.get(icao, {}).get(local_date)
        delta = None
        if shadow_tmax is not None and existing and existing.daily_max_c is not None:
            delta = round(shadow_tmax - existing.daily_max_c, 2)
        action = classify_daily_delta(
            delta,
            existing,
            shadow_obs_count=obs_count,
            min_obs_for_candidate=min_obs_for_candidate,
        )
        if action == "append_candidate" and obs_count < min_obs_for_candidate:
            action = "append_candidate_low_coverage_review"
        archive_last = _archive_last_date(existing_by_station.get(icao, {}))
        compared.append(
            {
                "icao": icao,
                "local_date": local_date,
                "archive_last_date": archive_last,
                "archive_last_tmax_date": _archive_last_tmax_date(existing_by_station.get(icao, {})),
                "shadow_daily_max_c": f"{shadow_tmax:.1f}" if shadow_tmax is not None else "",
                "existing_daily_max_c": f"{existing.daily_max_c:.1f}" if existing and existing.daily_max_c is not None else "",
                "delta_c": f"{delta:.2f}" if delta is not None else "",
                "shadow_time_local": row.get("daily_max_time_local", ""),
                "existing_time_local": existing.daily_max_time_local if existing else "",
                "observation_count": obs_count,
                "existing_observation_count": existing.observation_count if existing else "",
                "existing_quality_flag": existing.quality_flag if existing else "",
                "existing_source": existing.source if existing else "",
                "shadow_source": row.get("source_name", ""),
                "merge_action": action,
                "notes": _notes_for_action(action),
            }
        )
    return compared


def _notes_for_action(action: str) -> str:
    return {
        "append_candidate": "new day after/current archive gap; eligible only as backfill/support",
        "append_candidate_low_coverage_review": "new day but observation count is low; review before append",
        "fill_missing_existing": "archive has date but missing Tmax; review fill",
        "match": "overlap agrees with existing archive",
        "small_delta_review": "overlap delta is small but needs review",
        "conflict_review": "overlap delta is too large for automatic merge",
        "replace_low_coverage_existing_review": "existing day is low coverage; shadow has fuller day but replacement requires review",
        "review": "insufficient data for automatic classification",
    }.get(action, "review")


def summarize_actions(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_station: Dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        by_station[str(row.get("icao") or "")][str(row.get("merge_action") or "")] += 1
    summaries: List[Dict[str, Any]] = []
    for icao in sorted(by_station):
        counter = by_station[icao]
        summaries.append(
            {
                "icao": icao,
                "total_days": sum(counter.values()),
                "append_candidates": counter["append_candidate"],
                "low_coverage_candidates": counter["append_candidate_low_coverage_review"],
                "matches": counter["match"],
                "small_delta_reviews": counter["small_delta_review"],
                "conflict_reviews": counter["conflict_review"],
                "replace_low_coverage_reviews": counter["replace_low_coverage_existing_review"],
                "fill_missing_existing": counter["fill_missing_existing"],
            }
        )
    return summaries


def build_merge_candidates(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        row
        for row in rows
        if row.get("merge_action") in {"append_candidate", "fill_missing_existing"}
    ]


def render_markdown(rows: Sequence[Dict[str, Any]], summaries: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# IEM ASOS Shadow Compare",
        "",
        "Review gate only. This report does not merge data into live Quant Memory archives.",
        "",
        "## Station Summary",
        "",
        "| ICAO | Days | Append | Low coverage | Match | Small delta | Replace low-cov | Conflict | Fill missing |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summaries:
        lines.append(
            f"| `{row['icao']}` | {row['total_days']} | {row['append_candidates']} | "
            f"{row['low_coverage_candidates']} | {row['matches']} | {row['small_delta_reviews']} | "
            f"{row['replace_low_coverage_reviews']} | {row['conflict_reviews']} | {row['fill_missing_existing']} |"
        )
    review_rows = [
        row
        for row in rows
        if row.get("merge_action") in {
            "conflict_review",
            "small_delta_review",
            "append_candidate_low_coverage_review",
            "replace_low_coverage_existing_review",
        }
    ]
    lines.extend(
        [
            "",
            "## Review Items",
            "",
            "| ICAO | Date | Action | Shadow | Existing | Delta | Shadow obs | Existing obs | Notes |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    if review_rows:
        for row in review_rows[:120]:
            lines.append(
                f"| `{row['icao']}` | {row['local_date']} | `{row['merge_action']}` | "
                f"{row['shadow_daily_max_c']} | {row['existing_daily_max_c']} | {row['delta_c']} | "
                f"{row['observation_count']} | {row.get('existing_observation_count', '')} | {row['notes']} |"
            )
        if len(review_rows) > 120:
            lines.append(f"| ... | ... | ... | ... | ... | ... | ... | {len(review_rows) - 120} more |")
    else:
        lines.append("|  |  | `none` |  |  |  |  | No review items. |")
    append_rows = [row for row in rows if row.get("merge_action") == "append_candidate"]
    fill_rows = [row for row in rows if row.get("merge_action") == "fill_missing_existing"]
    lines.extend(
        [
            "",
            "## Candidate Meaning",
            "",
            f"- Clean append candidates: `{len(append_rows)}`.",
            f"- Fill-missing candidates: `{len(fill_rows)}`.",
            "- They must remain labeled as backfill/support if promoted later.",
            "- `append_candidate` means the date is absent from the current archive.",
            "- `fill_missing_existing` means the archive already has the date but no usable Tmax.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_compare(*, write: bool = True) -> Dict[str, Any]:
    shadow_daily = _read_csv_rows(SHADOW_DAILY_PATH)
    rows = compare_shadow_daily(shadow_daily, STATION_PROFILES)
    summaries = summarize_actions(rows)
    merge_candidates = build_merge_candidates(rows)
    compare_fields = [
        "icao",
        "local_date",
        "archive_last_date",
        "archive_last_tmax_date",
        "shadow_daily_max_c",
        "existing_daily_max_c",
        "delta_c",
        "shadow_time_local",
        "existing_time_local",
        "observation_count",
        "existing_observation_count",
        "existing_quality_flag",
        "existing_source",
        "shadow_source",
        "merge_action",
        "notes",
    ]
    if write:
        _write_csv(COMPARE_CSV_PATH, rows, compare_fields)
        _write_csv(MERGE_CANDIDATE_CSV_PATH, merge_candidates, compare_fields)
        COMPARE_MD_PATH.write_text(render_markdown(rows, summaries), encoding="utf-8")
    return {
        "rows": rows,
        "summaries": summaries,
        "merge_candidates": merge_candidates,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compare IEM ASOS shadow previews against current archives.")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = run_compare(write=not args.no_write)
    total = len(result["rows"])
    candidates = len(result["merge_candidates"])
    conflicts = sum(1 for row in result["rows"] if row.get("merge_action") == "conflict_review")
    print(f"days={total} merge_candidates={candidates} conflicts={conflicts}")
    if not args.no_write:
        print(f"report={COMPARE_MD_PATH}")
        print(f"candidates={MERGE_CANDIDATE_CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
