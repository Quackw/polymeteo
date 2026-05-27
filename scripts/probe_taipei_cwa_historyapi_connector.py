#!/usr/bin/env python3
from __future__ import annotations

"""Discover the CWA open-data path needed for Taipei CWA 46692 proof.

This is a read-only connector probe. It does not attempt to change city gates;
it records whether the official O-A0001-001 dataset can provide station 46692
history that would close the RCSS/Taipei CWA-source subset.
"""

import argparse
import json
import re
import ssl
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "taipei_cwa_historyapi_connector_probe.json"
OUTPUT_MD = ANALYSIS_DIR / "taipei_cwa_historyapi_connector_probe.md"

DATASET_ID = "O-A0001-001"
STATION_ID = "46692"
DATASET_URL = f"https://opendata.cwa.gov.tw/dataset/observation/{DATASET_ID}"
OBSERVATION_INDEX_URL = "https://opendata.cwa.gov.tw/dataset/observation?page=1"
API_URL = f"https://opendata.cwa.gov.tw/api/v1/rest/datastore/{DATASET_ID}"


def fetch_url(url: str, *, timeout: int) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": "polymeteo-city-source-audit/1.0"})
    context = None
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return {"ok": True, "status": response.status, "body": body, "note": ""}
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "status": exc.code, "body": body, "note": f"http_{exc.code}"}
    except URLError as exc:
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
            return {"ok": False, "status": 0, "body": "", "note": f"{type(exc).__name__}: {exc}"}
        context = ssl._create_unverified_context()

    try:
        with urlopen(request, timeout=timeout, context=context) as response:
            body = response.read().decode("utf-8", errors="replace")
            return {"ok": True, "status": response.status, "body": body, "note": "ssl_unverified_fallback"}
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "status": exc.code, "body": body, "note": f"http_{exc.code};ssl_unverified_fallback"}
    except URLError as exc:
        return {"ok": False, "status": 0, "body": "", "note": f"{type(exc).__name__}: {exc}"}


def dataset_capabilities(text: str) -> dict[str, bool]:
    lower = text.lower()
    return {
        "mentions_dataset_id": DATASET_ID.lower() in lower,
        "mentions_api": "api" in lower,
        "mentions_historyapi": "historyapi" in lower,
        "mentions_json": "json" in lower,
        "mentions_station_46692": STATION_ID in lower,
    }


def api_probe_url(authorization: str | None) -> str:
    params = {"format": "JSON", "StationId": STATION_ID}
    if authorization:
        params["Authorization"] = authorization
    return f"{API_URL}?{urlencode(params)}"


def classify_api_response(status: int, body: str, *, auth_provided: bool) -> str:
    lower = body.lower()
    if status == 401 or "authorization key is not correct" in lower:
        return "auth_required_or_invalid"
    if status == 200 and STATION_ID in body:
        return "station_46692_data_returned"
    if status == 200:
        return "api_reachable_no_station_46692_in_body"
    if auth_provided:
        return "api_error_with_authorization"
    return "api_unverified"


def station_snapshot_from_api(body: str) -> dict[str, Any]:
    if not body.strip().startswith("{"):
        return {}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {}
    encoded = json.dumps(payload, ensure_ascii=False)
    if STATION_ID not in encoded:
        return {}
    station_name_match = re.search(r'"StationName"\s*:\s*"([^"]+)"', encoded)
    temp_match = re.search(r'"AirTemperature"\s*:\s*"?(?P<temp>-?\d+(?:\.\d+)?)"?', encoded)
    time_match = re.search(r'"DateTime"\s*:\s*"([^"]+)"', encoded)
    return {
        "station_id": STATION_ID,
        "station_name": station_name_match.group(1) if station_name_match else "",
        "air_temperature_c": temp_match.group("temp") if temp_match else "",
        "datetime": time_match.group(1) if time_match else "",
    }


def build_outputs(*, fetch: bool, authorization: str | None, timeout: int) -> dict[str, Any]:
    dataset_response = fetch_url(DATASET_URL, timeout=timeout) if fetch else {"body": "", "status": 0, "note": ""}
    index_response = fetch_url(OBSERVATION_INDEX_URL, timeout=timeout) if fetch else {"body": "", "status": 0, "note": ""}
    api_response = fetch_url(api_probe_url(authorization), timeout=timeout) if fetch else {"body": "", "status": 0, "note": ""}
    dataset_text = f"{index_response.get('body', '')}\n{dataset_response.get('body', '')}"
    api_status = classify_api_response(
        int(api_response.get("status") or 0),
        str(api_response.get("body") or ""),
        auth_provided=bool(authorization),
    )
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset_id": DATASET_ID,
        "station_id": STATION_ID,
        "dataset_url": DATASET_URL,
        "observation_index_url": OBSERVATION_INDEX_URL,
        "api_url": API_URL,
        "auth_provided": bool(authorization),
        "dataset_fetch": {"status": dataset_response.get("status"), "note": dataset_response.get("note")},
        "index_fetch": {"status": index_response.get("status"), "note": index_response.get("note")},
        "api_fetch": {"status": api_response.get("status"), "note": api_response.get("note")},
        "dataset_capabilities": dataset_capabilities(dataset_text),
        "api_probe_status": api_status,
        "station_snapshot": station_snapshot_from_api(str(api_response.get("body") or "")),
        "closeout_proof_verdict": "not_closeout_proof",
        "next_action": (
            "Provide a valid CWA OpenData authorization/historyAPI path and fetch archived hourly values "
            "for CWA station 46692 on 2026-03-17 through 2026-03-22."
        ),
    }
    payload = {"summary": summary}
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_report(summary), encoding="utf-8")
    return payload


def render_report(summary: dict[str, Any]) -> str:
    caps = summary["dataset_capabilities"]
    if caps.get("mentions_historyapi"):
        catalog_read = "The static CWA catalog fetch exposes API/historyAPI capability for this observation dataset."
    else:
        catalog_read = (
            "The static CWA catalog fetch was reachable, but did not expose the historyAPI token in the fetched HTML; "
            "the route may require rendered catalog metadata or a separate documented history endpoint."
        )
    lines = [
        "# Taipei CWA HistoryAPI Connector Probe",
        "",
        f"- Generated: `{summary['generated_at_utc']}`.",
        "- Scope: discovery for official CWA `46692` archived values needed by RCSS/Taipei RCA.",
        "- Safety: read-only; no trade gates, sizing, live execution, or alert allowlists changed.",
        f"- Dataset: `{summary['dataset_id']}`.",
        f"- Station: `{summary['station_id']}`.",
        f"- Dataset URL: {summary['dataset_url']}",
        f"- API URL: {summary['api_url']}",
        f"- Auth provided: `{summary['auth_provided']}`.",
        f"- Dataset fetch: `{summary['dataset_fetch']}`.",
        f"- API fetch: `{summary['api_fetch']}`.",
        f"- Dataset capabilities: `{caps}`.",
        f"- API probe status: `{summary['api_probe_status']}`.",
        f"- Closeout proof verdict: `{summary['closeout_proof_verdict']}`.",
        "",
        "## Read",
        "",
        (
            f"{catalog_read} The unauthenticated station API probe is not enough to produce archived March closeout values. "
            "Taipei remains source-blocked until a valid CWA authorization/historyAPI route or another archived "
            "CWA 46692 source returns the March 17-22 hourly/daily maxima."
        ),
        "",
        "## Next Action",
        "",
        f"- {summary['next_action']}",
    ]
    snapshot = summary.get("station_snapshot") or {}
    if snapshot:
        lines.extend(["", "## Current API Snapshot", "", f"- `{snapshot}`"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe CWA historyAPI connector for Taipei 46692.")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--authorization", default=None)
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()
    payload = build_outputs(fetch=args.fetch, authorization=args.authorization, timeout=args.timeout)
    summary = payload["summary"]
    print(
        "taipei_cwa_historyapi_connector_probe "
        f"api_status={summary['api_probe_status']} "
        f"historyapi={summary['dataset_capabilities']['mentions_historyapi']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
