from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Ankara LTAC recent archive repair.

Fetches a recent IEM/METAR LTAC slice into a separate supplemental file and
documents how it affects settlement reconstruction.  This is shadow/report
data only; it does not mutate the primary LTAC historical archive or runtime.
"""

import csv
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlencode

from legacy.project_ankara_settlement_refresh import (
    LTAC_RAW_PATH,
    LTAC_SUPPLEMENTAL_RAW_PATHS,
    build_ltac_daily_tmax,
    refresh_ankara_settlement,
)
from core.project_runtime import fetch_text


RECENT_RAW_PATH = Path("data/ltac/raw/ltac_iem_asos_recent_2026-04-16_2026-04-28.csv")
REPAIR_REPORT_PATH = Path("reports/analysis/ankara_recent_ltac_archive_repair.md")
MISMATCH_CASEBOOK_PATH = Path("reports/analysis/ankara_mismatch_casebook.csv")

IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
STATION = "LTAC"


def run_ankara_recent_archive_repair(repo_root: Optional[Path] = None, fetch: bool = False) -> Dict[str, Any]:
    root = repo_root or Path(".")
    recent_path = root / RECENT_RAW_PATH
    if fetch or not recent_path.exists() or recent_path.stat().st_size == 0:
        text = fetch_recent_iem_csv(date(2026, 4, 16), date(2026, 4, 28))
        if text and text.startswith("station,valid,"):
            recent_path.parent.mkdir(parents=True, exist_ok=True)
            recent_path.write_text(text, encoding="utf-8")

    primary_daily = build_ltac_daily_tmax(root / LTAC_RAW_PATH)
    repaired_daily = build_ltac_daily_tmax(
        root / LTAC_RAW_PATH,
        supplemental_paths=[root / path for path in LTAC_SUPPLEMENTAL_RAW_PATHS],
    )
    refresh_summary = refresh_ankara_settlement(root)
    casebook = build_casebook(root)
    write_casebook(root / MISMATCH_CASEBOOK_PATH, casebook)
    write_repair_report(root, primary_daily, repaired_daily, refresh_summary, recent_path, casebook)
    return {
        "primary_dates": len(primary_daily),
        "repaired_dates": len(repaired_daily),
        "added_dates": sorted(set(repaired_daily) - set(primary_daily)),
        "matches": refresh_summary.get("matches"),
        "comparable": refresh_summary.get("events_comparable"),
        "mismatches": refresh_summary.get("mismatches"),
        "casebook_rows": len(casebook),
    }


def fetch_recent_iem_csv(start: date, end: date) -> str:
    params: List[tuple[str, str]] = [
        ("station", STATION),
        ("data", "tmpf"),
        ("data", "dwpf"),
        ("data", "relh"),
        ("data", "drct"),
        ("data", "sknt"),
        ("data", "p01i"),
        ("data", "alti"),
        ("data", "vsby"),
        ("data", "skyc1"),
        ("data", "skyc2"),
        ("data", "skyc3"),
        ("data", "metar"),
        ("year1", str(start.year)),
        ("month1", str(start.month)),
        ("day1", str(start.day)),
        ("year2", str(end.year)),
        ("month2", str(end.month)),
        ("day2", str(end.day)),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("latlon", "yes"),
        ("elev", "yes"),
        ("missing", "M"),
        ("trace", "null"),
        ("direct", "no"),
        ("report_type", "1"),
        ("report_type", "2"),
    ]
    url = IEM_ASOS_URL + "?" + urlencode(params)
    return fetch_text(url, timeout=90, retries=1, retry_delay=1, source="AnkaraRecentArchiveRepair") or ""


def build_casebook(root: Path) -> List[Dict[str, Any]]:
    path = root / "reports/analysis/ankara_settlement_verification.csv"
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("match") == "no" or row.get("local_archive_status") == "missing_for_date":
                rows.append(
                    {
                        "date": row.get("date", ""),
                        "event_slug": row.get("event_slug", ""),
                        "our_tmax_ltac": row.get("our_tmax_ltac", ""),
                        "our_bucket": row.get("our_bucket", ""),
                        "market_bucket_won": row.get("market_bucket_won", ""),
                        "issue_type": "missing_local_archive"
                        if row.get("local_archive_status") == "missing_for_date"
                        else "bucket_mismatch",
                        "resolution_source": row.get("resolution_source", ""),
                        "next_action": "fetch_recent_ltac_iem_or_wu_closeout"
                        if row.get("local_archive_status") == "missing_for_date"
                        else "manual_station_bucket_review",
                    }
                )
    return rows


def write_casebook(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "date",
        "event_slug",
        "our_tmax_ltac",
        "our_bucket",
        "market_bucket_won",
        "issue_type",
        "resolution_source",
        "next_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_repair_report(
    root: Path,
    primary_daily: Dict[str, float],
    repaired_daily: Dict[str, float],
    refresh_summary: Dict[str, Any],
    recent_path: Path,
    casebook: Sequence[Dict[str, Any]],
) -> None:
    added = sorted(set(repaired_daily) - set(primary_daily))
    sample_lines = []
    for day in added[:14]:
        sample_lines.append(f"- `{day}`: `{repaired_daily[day]:.2f}C`")
    if not sample_lines:
        sample_lines.append("- No new local-date Tmax rows were added.")
    text = "\n".join(
        [
            "# Ankara Recent LTAC Archive Repair",
            "",
            "Scope: shadow supplemental archive for recent LTAC settlement reconstruction.",
            "",
            f"- Primary archive: `{LTAC_RAW_PATH}`.",
            f"- Supplemental recent file: `{recent_path.relative_to(root)}`.",
            f"- Primary daily dates: `{len(primary_daily)}`.",
            f"- Repaired daily dates: `{len(repaired_daily)}`.",
            f"- Added local dates: `{len(added)}`.",
            "",
            "Added / repaired Tmax sample:",
            "",
            *sample_lines,
            "",
            "Settlement after repair:",
            "",
            f"- Closed events: `{refresh_summary.get('events_closed')}`.",
            f"- Comparable rows: `{refresh_summary.get('events_comparable')}`.",
            f"- Matches: `{refresh_summary.get('matches')}`.",
            f"- Mismatches: `{refresh_summary.get('mismatches')}`.",
            f"- Readiness: `{refresh_summary.get('readiness')}`.",
            "",
            f"Casebook rows after repair: `{len(casebook)}`.",
            "",
            "Guardrail:",
            "",
            "- This repair file is supplemental and report-only.",
            "- It does not overwrite the primary historical LTAC archive.",
            "- It does not change live truth, thresholds, alerts, settlement contracts, Telegram routing, or auto-trading.",
        ]
    )
    (root / REPAIR_REPORT_PATH).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    import sys

    result = run_ankara_recent_archive_repair(Path("."), fetch="--fetch" in sys.argv)
    print(
        "Ankara recent archive repair: "
        f"primary_dates={result['primary_dates']} repaired_dates={result['repaired_dates']} "
        f"matches={result['matches']}/{result['comparable']} mismatches={result['mismatches']} "
        f"casebook={result['casebook_rows']}"
    )
