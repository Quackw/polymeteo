from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import urllib.error
from datetime import date, datetime, timezone
from pathlib import Path


PATH = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "fetch_hko_official_temperature.py"
)
SPEC = importlib.util.spec_from_file_location("hko_official", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


REGIONAL = """
<pre>
Latest readings recorded at 15:00 Hong Kong Time 1 August 2026
Chek Lap Kok                   28.2       76        30.5 / 25.8
HK Observatory                 27.3       89        28.9 / 25.5
</pre>
"""


def vhhh(temp: float = 30.5) -> list[dict]:
    return [{
        "icaoId": "VHHH",
        "reportTime": "2026-08-01T07:00:00Z",
        "temp": temp,
        "dewp": 25,
        "wdir": 150,
        "wspd": 8,
        "wxString": "SHRA",
        "cover": "BKN",
        "rawOb": "VHHH 010700Z 15008KT SHRA BKN020 30/25 Q1006",
    }]


def test_current_month_404_keeps_live_hko_and_vhhh_separate() -> None:
    def text_fetcher(url: str, **_kwargs):
        if "dailyExtract" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return REGIONAL

    def json_fetcher(url: str, **_kwargs):
        return vhhh() if "aviationweather" in url else {"_fetch_error": "fixture"}

    snapshot = MODULE.collect_snapshot(
        date(2026, 8, 1),
        text_fetcher=text_fetcher,
        json_fetcher=json_fetcher,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
    )

    assert snapshot["settlement_source_status"] == "verified_live_provisional"
    assert snapshot["live_source_status"] == "live_provisional_available"
    assert snapshot["final_source_status"] == "final_not_published"
    assert snapshot["hko_current_temp_c"] == 27.3
    assert snapshot["hko_running_daily_max_c"] == 28.9
    assert snapshot["market_bucket"] == 28
    assert snapshot["vhhh_current_temp_c"] == 30.5
    assert snapshot["aviation_context"]["decision_influence"] is False
    assert snapshot["source_errors"] == {}


def test_running_max_never_decreases_for_same_hko_date() -> None:
    previous = {
        "date": "2026-08-01",
        "hko_running_daily_max_c": 29.2,
        "vhhh_running_daily_max_c": 31.0,
    }
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 1),
        regional_html=REGIONAL,
        daily_extract_json=None,
        final_source_status="final_not_published",
        previous_snapshot=previous,
        vhhh_metar_json=vhhh(29.0),
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
    )

    assert snapshot["hko_running_daily_max_c"] == 29.2
    assert snapshot["vhhh_running_daily_max_c"] == 31.0
    assert snapshot["market_bucket"] == 29


def test_final_daily_extract_overrides_provisional_value() -> None:
    final_payload = json.dumps({
        "stn": {"data": [{"month": 8, "dayData": [["1", "27.2", "28.9"]]}]}
    })
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 1),
        regional_html=REGIONAL,
        daily_extract_json=final_payload,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(),
        now=datetime(2026, 8, 2, 1, 0, tzinfo=timezone.utc),
    )

    assert snapshot["settlement_source_status"] == "verified_final"
    assert snapshot["final_source_status"] == "final_published"
    assert snapshot["hko_final_daily_max_c"] == 28.9
    assert snapshot["market_bucket"] == 28


def test_atomic_latest_and_append_only_archive(tmp_path: Path) -> None:
    payload = {"schema_version": MODULE.SCHEMA_VERSION, "date": "2026-08-01"}
    latest = tmp_path / "latest.json"
    archive = tmp_path / "archive" / "snapshots_2026-08-01.jsonl"

    MODULE.atomic_json(latest, payload)
    MODULE.append_archive(archive, payload)
    MODULE.append_archive(archive, {**payload, "cycle": 2})

    assert json.loads(latest.read_text(encoding="utf-8")) == payload
    assert len(archive.read_text(encoding="utf-8").splitlines()) == 2
    assert not list(tmp_path.glob(".latest.json.*"))


def test_hko_collector_cli_starts_outside_repository(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--archive-dir" in result.stdout
