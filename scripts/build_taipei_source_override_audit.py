#!/usr/bin/env python3
from __future__ import annotations

"""Audit Taipei early-market settlement source overrides.

The report is read-only. It verifies whether the March 17-April 3 Taipei
mismatch cluster used the same RCSS/WU source as the later Taipei onboarding
assumption or an explicit Polymarket source override.
"""

import argparse
import csv
import html
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MISMATCH_CSV = ANALYSIS_DIR / "taipei_mismatch_rca.csv"
MARKET_HISTORY_CSV = ANALYSIS_DIR / "taipei_market_history_refresh.csv"
CACHE_DIR = ANALYSIS_DIR / "taipei_source_override_pages"

OUTPUT_CSV = ANALYSIS_DIR / "taipei_source_override_audit.csv"
OUTPUT_JSON = ANALYSIS_DIR / "taipei_source_override_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "taipei_source_override_audit.md"

POLYMARKET_EVENT_URL = "https://polymarket.com/event/{slug}"
SOURCE_FIELDS = [
    "local_date",
    "event_slug",
    "winning_slug",
    "event_url",
    "market_winning_bucket",
    "wu_web_v1_bucket_c",
    "iem_bucket_c",
    "market_vs_wu_delta_c",
    "cached_page_present",
    "source_family",
    "source_url",
    "precision",
    "override_verdict",
    "notes",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def market_rows_by_date(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("contract_date_iso") or ""): row for row in rows if row.get("contract_date_iso")}


def page_cache_path(slug: str) -> Path:
    return CACHE_DIR / f"{slug}.html"


def event_slug_from_winning_slug(slug: str) -> str:
    return re.sub(r"-(?:neg-)?\d+cor(?:higher|below)$|-(?:neg-)?\d+c$", "", slug)


def fetch_page(slug: str, *, timeout: int) -> tuple[Path, str]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    url = POLYMARKET_EVENT_URL.format(slug=slug)
    request = Request(url, headers={"User-Agent": "polymeteo-city-source-audit/1.0"})
    path = page_cache_path(slug)
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        return path, f"http_{exc.code}"
    except URLError as exc:
        return path, f"url_error:{exc.reason}"
    except TimeoutError:
        return path, "timeout"
    path.write_text(body, encoding="utf-8")
    return path, "ok"


def normalized_page_text(raw_html: str) -> str:
    text = html.unescape(raw_html)
    text = text.replace("\\n", "\n").replace("\\u0026", "&")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def source_family_from_text(text: str) -> tuple[str, str, str, str]:
    lower = text.lower()
    source_url = ""
    if "cwa.gov.tw" in lower:
        match = re.search(r"https://www\.cwa\.gov\.tw/V8/C/W/OBS_Station\.html\?ID=46692", text)
        source_url = match.group(0) if match else "https://www.cwa.gov.tw/V8/C/W/OBS_Station.html?ID=46692"
    elif "wunderground.com/history/daily" in lower:
        match = re.search(r"https://www\.wunderground\.com/history/daily/[^\s\"<]+", text)
        source_url = match.group(0) if match else ""

    if "central weather administration" in lower and "id=46692" in lower:
        family = "cwa_46692_taipei"
    elif "wunderground" in lower and "rcss" in lower:
        family = "wu_rcss"
    elif "wunderground" in lower:
        family = "wunderground_other"
    else:
        family = "unknown"

    if "one decimal place" in lower:
        precision = "celsius_one_decimal"
    elif "whole degrees celsius" in lower or "whole-degree celsius" in lower:
        precision = "whole_degree_celsius"
    else:
        precision = "unknown"

    if family == "cwa_46692_taipei":
        notes = "Polymarket page specifies Taipei CWA station 46692, not WU/RCSS."
    elif family == "wu_rcss":
        notes = "Polymarket page specifies WU/RCSS."
    else:
        notes = "No usable settlement source text found in cached page."
    return family, source_url, precision, notes


def build_rows(*, fetch: bool = False, timeout: int = 20) -> list[dict[str, Any]]:
    mismatch_rows = read_csv(MISMATCH_CSV)
    history_by_date = market_rows_by_date(read_csv(MARKET_HISTORY_CSV))
    rows: list[dict[str, Any]] = []
    for mismatch in mismatch_rows:
        local_date = str(mismatch.get("local_date") or "")
        history = history_by_date.get(local_date, {})
        winning_slug = str(history.get("winning_slug") or "")
        event_slug = event_slug_from_winning_slug(winning_slug) if winning_slug else ""
        page_path = page_cache_path(event_slug) if event_slug else Path()
        fetch_status = "not_requested"
        if fetch and event_slug:
            page_path, fetch_status = fetch_page(event_slug, timeout=timeout)
        page_present = bool(event_slug and page_path.exists() and page_path.stat().st_size > 0)
        family = source_url = precision = notes = ""
        if page_present:
            family, source_url, precision, notes = source_family_from_text(
                normalized_page_text(page_path.read_text(encoding="utf-8", errors="replace"))
            )
        else:
            family = "missing_cached_page"
            precision = "unknown"
            notes = f"Fetch the Polymarket event page to verify the source; status={fetch_status}."
        if family == "cwa_46692_taipei":
            verdict = "source_override_confirmed"
        elif family == "wu_rcss":
            verdict = "no_override_wu_rcss"
        else:
            verdict = "source_override_unverified"
        rows.append(
            {
                "local_date": local_date,
                "event_slug": event_slug,
                "winning_slug": winning_slug,
                "event_url": POLYMARKET_EVENT_URL.format(slug=event_slug) if event_slug else "",
                "market_winning_bucket": mismatch.get("market_winning_bucket", ""),
                "wu_web_v1_bucket_c": mismatch.get("wu_web_v1_bucket_c", ""),
                "iem_bucket_c": mismatch.get("iem_bucket_c", ""),
                "market_vs_wu_delta_c": mismatch.get("market_vs_wu_delta_c", ""),
                "cached_page_present": str(page_present).lower(),
                "source_family": family,
                "source_url": source_url,
                "precision": precision,
                "override_verdict": verdict,
                "notes": notes,
            }
        )
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    verdicts = Counter(str(row.get("override_verdict") or "") for row in rows)
    source_families = Counter(str(row.get("source_family") or "") for row in rows)
    cwa_rows = sum(1 for row in rows if row.get("source_family") == "cwa_46692_taipei")
    wu_rows = sum(1 for row in rows if row.get("source_family") == "wu_rcss")
    if rows and cwa_rows == len(rows):
        cluster_verdict = "source_override_confirmed_for_all_mismatches"
        recommended_status = "move_from_hard_source_block_to_cwa_source_track"
    elif cwa_rows:
        cluster_verdict = "source_override_confirmed_for_cached_subset"
        recommended_status = "keep_blocked_until_all_pages_or_cwa_values_confirmed"
    elif wu_rows:
        cluster_verdict = "no_override_found_wu_rcss_conflict_remains"
        recommended_status = "keep_hard_source_block"
    else:
        cluster_verdict = "source_override_unverified"
        recommended_status = "keep_hard_source_block"
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": len(rows),
        "verdict_counts": dict(sorted(verdicts.items())),
        "source_family_counts": dict(sorted(source_families.items())),
        "cluster_verdict": cluster_verdict,
        "recommended_status": recommended_status,
    }


def render_report(summary: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str:
    lines = [
        "# Taipei Source Override Audit",
        "",
        f"- Generated: `{summary['generated_at_utc']}`.",
        "- Scope: RCSS March 17-April 3 mismatch cluster only.",
        "- Safety: read-only evidence report; no trade gates, alert allowlists, or sizing changed.",
        f"- Source families: `{summary['source_family_counts']}`.",
        f"- Verdict counts: `{summary['verdict_counts']}`.",
        f"- Cluster verdict: `{summary['cluster_verdict']}`.",
        f"- Recommended status: `{summary['recommended_status']}`.",
        "",
        "## Interpretation",
        "",
        (
            "WU-Web and RCSS IEM/ASOS agree on the mismatch dates. "
            "If the event pages specify CWA station `46692` with one-decimal Celsius precision, "
            "the market did not use the RCSS/WU closeout source assumed by the first Taipei onboarding pass."
        ),
        "",
        "## Rows",
        "",
        "| Date | Market | WU | IEM | Source family | Precision | Verdict |",
        "| --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('local_date')}` | `{row.get('market_winning_bucket')}` | "
            f"`{row.get('wu_web_v1_bucket_c')}` | `{row.get('iem_bucket_c')}` | "
            f"`{row.get('source_family')}` | `{row.get('precision')}` | `{row.get('override_verdict')}` |"
        )
    lines.extend(["", "## Source URLs", ""])
    seen: set[str] = set()
    for row in rows:
        source_url = str(row.get("source_url") or "")
        if source_url and source_url not in seen:
            seen.add(source_url)
            lines.append(f"- {source_url}")
    lines.extend(
        [
            "",
            "## Next Step",
            "",
            (
                "Do not promote Taipei as a WU/RCSS city. If all early mismatch pages confirm "
                "CWA `46692`, create a separate CWA-source closeout track and compare market buckets "
                "against archived CWA 0.1C hourly/daily readings."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


def build_outputs(*, fetch: bool = False, timeout: int = 20) -> dict[str, Any]:
    rows = build_rows(fetch=fetch, timeout=timeout)
    summary = summarize(rows)
    payload = {
        "summary": summary,
        "rows": rows,
        "source_paths": {
            "mismatch_rca": str(MISMATCH_CSV),
            "market_history": str(MARKET_HISTORY_CSV),
            "page_cache_dir": str(CACHE_DIR),
        },
    }
    write_csv(OUTPUT_CSV, rows, SOURCE_FIELDS)
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(summary, rows), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Taipei source override audit.")
    parser.add_argument("--fetch", action="store_true", help="Fetch Polymarket event pages before parsing.")
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()
    payload = build_outputs(fetch=args.fetch, timeout=args.timeout)
    summary = payload["summary"]
    print(
        "taipei_source_override_audit "
        f"cluster_verdict={summary['cluster_verdict']} "
        f"recommended_status={summary['recommended_status']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
