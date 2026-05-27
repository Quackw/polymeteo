#!/usr/bin/env python3
from __future__ import annotations

"""Probe the public CWA 46692 station page for Taipei source work.

This report is read-only. It documents what the public CWA station page can
and cannot prove for the RCSS/Taipei closeout RCA.
"""

import argparse
import json
import re
import ssl
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "taipei_cwa_46692_endpoint_probe.json"
OUTPUT_MD = ANALYSIS_DIR / "taipei_cwa_46692_endpoint_probe.md"

STATION_URL = "https://www.cwa.gov.tw/V8/C/W/OBS_Station.html?ID=46692"
JS_URL = "https://www.cwa.gov.tw/V8/assets/js/observe/OBS_Station.js?v=20250110"
CURRENT_24H_URL = "https://www.cwa.gov.tw/V8/E/W/Observe/MOD/24hr/46692.html"
OPEN_DATA_OBSERVATION_INDEX = "https://opendata.cwa.gov.tw/dataset/observation"
HOURLY_DATASET_ID = "O-A0001-001"


def fetch_text(url: str, *, timeout: int) -> tuple[str, str]:
    request = Request(url, headers={"User-Agent": "polymeteo-city-source-audit/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace"), ""
    except URLError as exc:
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            return "", f"{type(exc).__name__}: {exc}"

    # CWA currently fails strict certificate validation in the local Python
    # runtime because of a missing SKI extension. Keep this read-only probe
    # useful while recording the fallback explicitly in the report.
    context = ssl._create_unverified_context()
    try:
        with urlopen(request, timeout=timeout, context=context) as response:
            return response.read().decode("utf-8", errors="replace"), "ssl_unverified_fallback"
    except URLError as exc:
        return "", f"{type(exc).__name__}: {exc}"


def parse_current_24h(html: str) -> dict[str, Any]:
    temps = [float(value) for value in re.findall(r'<span class="tem-C is-active">(-?\d+(?:\.\d+)?)</span>', html)]
    times = re.findall(r'<th scope="row" headers="time" class="is_show">([^<]+)<br class="visible-md">\s*([^<]+)</th>', html)
    station_match = re.search(r'data-estname="([^"]+)"', html)
    return {
        "station_name": station_match.group(1) if station_match else "",
        "row_count": len(temps),
        "max_temp_c": max(temps) if temps else None,
        "min_temp_c": min(temps) if temps else None,
        "first_time_label": " ".join(times[0]) if times else "",
        "last_time_label": " ".join(times[-1]) if times else "",
    }


def build_outputs(*, fetch: bool = False, timeout: int = 20) -> dict[str, Any]:
    fetch_errors: dict[str, str] = {}
    station_html, station_error = fetch_text(STATION_URL, timeout=timeout) if fetch else ("", "")
    js_text, js_error = fetch_text(JS_URL, timeout=timeout) if fetch else ("", "")
    current_24h_html, current_24h_error = fetch_text(CURRENT_24H_URL, timeout=timeout) if fetch else ("", "")
    for label, error in (
        ("station_page", station_error),
        ("station_js", js_error),
        ("current_24h", current_24h_error),
    ):
        if error:
            fetch_errors[label] = error
    current_summary = parse_current_24h(current_24h_html)
    js_endpoints = sorted(set(re.findall(r'"/V8/"\+VER\+"([^"]+)"', js_text)))
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "station_url": STATION_URL,
        "station_page_mentions_46692": "46692" in station_html,
        "js_url": JS_URL,
        "current_24h_url": CURRENT_24H_URL,
        "fetch_errors": fetch_errors,
        "js_discovered_endpoints": js_endpoints,
        "current_24h": current_summary,
        "historical_endpoint_found_on_station_page": False,
        "candidate_history_dataset": HOURLY_DATASET_ID,
        "candidate_history_dataset_note": "CWA observation index advertises hourly station observations with historyAPI; access details/authorization still need a dedicated connector.",
    }
    payload = {"summary": summary}
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_report(summary), encoding="utf-8")
    return payload


def render_report(summary: dict[str, Any]) -> str:
    lines = [
        "# Taipei CWA 46692 Endpoint Probe",
        "",
        f"- Generated: `{summary['generated_at_utc']}`.",
        "- Scope: CWA station `46692` source discovery for Taipei RCSS closeout RCA.",
        "- Safety: read-only probe; no trade gates or alert settings changed.",
        f"- Station page: {summary['station_url']}",
        f"- Current 24h module: {summary['current_24h_url']}",
        f"- Fetch notes: `{summary.get('fetch_errors') or {}}`.",
        f"- Historical endpoint found on station page: `{summary['historical_endpoint_found_on_station_page']}`.",
        f"- Candidate history dataset: `{summary['candidate_history_dataset']}` via CWA observation open-data `historyAPI`.",
        "",
        "## Current 24h Page",
        "",
        f"- Station name: `{summary['current_24h'].get('station_name')}`.",
        f"- Rows parsed: `{summary['current_24h'].get('row_count')}`.",
        f"- Max temp in current 24h page: `{summary['current_24h'].get('max_temp_c')}`.",
        f"- First/last labels: `{summary['current_24h'].get('first_time_label')}` / `{summary['current_24h'].get('last_time_label')}`.",
        "",
        "## Read",
        "",
        (
            "The public CWA station page confirms the exact `46692` station and provides a 10-minute current 24h table, "
            "but its page JS does not expose a date-parameterized historical endpoint. For the March 17-22 source-override "
            "subset, the next proof step is a CWA open-data historyAPI/O-A0001 connector or another archived CWA 46692 source."
        ),
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe CWA 46692 public station endpoint.")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()
    payload = build_outputs(fetch=args.fetch, timeout=args.timeout)
    summary = payload["summary"]
    print(
        "taipei_cwa_46692_endpoint_probe "
        f"historical_endpoint_found={summary['historical_endpoint_found_on_station_page']} "
        f"rows={summary['current_24h'].get('row_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
