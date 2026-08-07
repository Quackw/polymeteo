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

REGIONAL_HKA_HOTTER_THAN_VHHH = """
<pre>
Latest readings recorded at 15:00 Hong Kong Time 1 August 2026
Chek Lap Kok                   34.4       61        34.4 / 27.8
HK Observatory                 33.3       68        33.8 / 27.5
</pre>
"""


def regional_at(*, timestamp: str, current: float, maximum: float, minimum: float) -> str:
    return f"""
    <pre>
    Latest readings recorded at {timestamp} Hong Kong Time 2 August 2026
    Chek Lap Kok                   26.0       90        30.5 / 25.8
    HK Observatory                 {current}       94        {maximum} / {minimum}
    </pre>
    """


def vhhh(
    temp: float = 30.5,
    *,
    report_time: str = "2026-08-01T07:00:00Z",
) -> list[dict]:
    return [{
        "icaoId": "VHHH",
        "reportTime": report_time,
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


def test_vhhh_running_max_does_not_inherit_hotter_hka_regional_value() -> None:
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 1),
        regional_html=REGIONAL_HKA_HOTTER_THAN_VHHH,
        daily_extract_json=None,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(34.0),
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
    )

    assert snapshot["hko_running_daily_max_c"] == 33.8
    assert snapshot["market_bucket"] == 33
    assert snapshot["vhhh_current_temp_c"] == 34.0
    assert snapshot["vhhh_running_daily_max_c"] == 34.0
    assert snapshot["vhhh_date_aligned"] is True
    assert snapshot["schema_version"] == "hko_official_temperature_v5"
    assert snapshot["collector_version"] == "hko_source_roles_v5"
    assert snapshot["vhhh_running_max_contract_version"] == (
        "vhhh_metar_only_running_max_v1"
    )
    assert snapshot["hka_regional_current_temp_c"] == 34.4
    assert snapshot["hka_regional_daily_max_c"] == 34.4
    assert snapshot["hko_vhhh_running_max_delta_c"] == -0.2


def test_legacy_contaminated_vhhh_high_water_is_retained_but_not_inherited() -> None:
    previous = {
        "date": "2026-08-01",
        "vhhh_running_daily_max_c": 34.4,
        "vhhh_observation_derived_daily_max_c": 34.4,
        "vhhh_source_day_epoch_status": "confirmed_after_reported_max_changed",
        "vhhh_source_day_epoch_confirmed": True,
    }
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 1),
        regional_html=REGIONAL_HKA_HOTTER_THAN_VHHH,
        daily_extract_json=None,
        final_source_status="final_not_published",
        previous_snapshot=previous,
        vhhh_metar_json=vhhh(34.0),
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
    )

    assert snapshot["vhhh_running_daily_max_c"] == 34.0
    evidence = snapshot["vhhh_legacy_contamination_evidence"]
    assert evidence["status"] == "retained_not_inherited"
    assert evidence["previous_contract_version"] is None
    assert evidence["previous_values"]["vhhh_running_daily_max_c"] == 34.4
    assert evidence["decision_influence"] is False

    next_snapshot = MODULE.build_snapshot(
        date(2026, 8, 1),
        regional_html=REGIONAL_HKA_HOTTER_THAN_VHHH,
        daily_extract_json=None,
        final_source_status="final_not_published",
        previous_snapshot=snapshot,
        vhhh_metar_json=vhhh(33.9),
        now=datetime(2026, 8, 1, 7, 10, tzinfo=timezone.utc),
    )
    assert next_snapshot["vhhh_running_daily_max_c"] == 34.0
    assert next_snapshot["vhhh_legacy_contamination_evidence"] == evidence


def test_wrong_local_day_vhhh_is_retained_but_does_not_seed_running_max() -> None:
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:10", current=25.9, maximum=28.9, minimum=25.8
        ),
        daily_extract_json=None,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(
            27.0, report_time="2026-08-01T15:00:00Z"
        ),
        now=datetime(2026, 8, 1, 16, 22, tzinfo=timezone.utc),
    )

    assert snapshot["vhhh_current_temp_c"] == 27.0
    assert snapshot["aviation_context"]["temp_c"] == 27.0
    assert snapshot["vhhh_observation_local_date"] == "2026-08-01"
    assert snapshot["vhhh_date_aligned"] is False
    assert snapshot["aviation_context"]["date_aligned"] is False
    assert snapshot["vhhh_running_daily_max_c"] is None
    assert snapshot["hko_vhhh_delta_c"] is None


def test_missing_daily_extract_day_uses_official_monthly_report() -> None:
    daily = json.dumps({
        "stn": {"data": [{"month": 7, "dayData": [["30", "26.9", "28.8"]]}]}
    })
    monthly = """
    <html><head><title>Extract July 2026</title></head><body>
    <table><tr><td>Station</td><td>Hong Kong Observatory</td></tr>
    <tr><td id="d31" headers="date">31</td>
    <td headers="pp d32">1009.5</td><td headers="tma d32">27.6</td>
    <td headers="tme d32">26.0</td><td headers="tmi d32">23.9</td>
    <td headers="dp d32">24.5</td><td headers="rh d32">92</td>
    <td headers="ca d32">93</td><td headers="rf d32">70.9</td></tr>
    </table></body></html>
    """

    def text_fetcher(url: str, **_kwargs):
        if "dailyExtract" in url:
            return daily
        if "metob202607" in url:
            return monthly
        return REGIONAL

    snapshot = MODULE.collect_snapshot(
        date(2026, 7, 31),
        text_fetcher=text_fetcher,
        json_fetcher=lambda *_args, **_kwargs: {"_fetch_error": "fixture"},
        now=datetime(2026, 8, 4, 5, 0, tzinfo=timezone.utc),
    )

    assert snapshot["settlement_source_status"] == "verified_final"
    assert snapshot["final_source_status"] == (
        "final_published_from_monthly_report_fallback"
    )
    assert snapshot["hko_final_daily_max_c"] == 27.6
    assert snapshot["market_bucket"] == 27
    assert snapshot["final_source_family"] == (
        "hko_monthly_meteorological_report"
    )
    assert snapshot["final_source_contract_version"] == (
        "hko_final_sources_v2_monthly_fallback"
    )
    assert len(snapshot["final_source_payload_sha256"]) == 64
    assert snapshot["final_source_detail"]["mean_cloud_amount_pct"] == 93.0
    assert snapshot["final_source_detail"]["total_rainfall_mm"] == 70.9


def test_running_max_never_decreases_for_same_hko_date() -> None:
    previous = {
        "date": "2026-08-01",
        "hko_running_daily_max_c": 29.2,
        "vhhh_running_daily_max_c": 31.0,
        "vhhh_running_max_contract_version": "vhhh_metar_only_running_max_v1",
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


def test_midnight_stale_reported_max_does_not_seed_new_hko_day() -> None:
    first = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:00", current=25.8, maximum=28.9, minimum=25.2
        ),
        daily_extract_json=None,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(27.0),
        now=datetime(2026, 8, 1, 16, 12, tzinfo=timezone.utc),
    )
    second = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:10", current=25.9, maximum=28.9, minimum=25.8
        ),
        daily_extract_json=None,
        final_source_status="final_not_published",
        previous_snapshot=first,
        vhhh_metar_json=vhhh(27.0),
        now=datetime(2026, 8, 1, 16, 22, tzinfo=timezone.utc),
    )

    assert first["hko_reported_running_daily_max_c"] == 28.9
    assert first["hko_running_daily_max_c"] == 25.8
    assert first["hko_source_day_epoch_status"] == (
        "rollover_unconfirmed_raw_retained"
    )
    assert second["hko_running_daily_max_c"] == 25.9
    assert second["hko_rollover_baseline_reported_max_c"] == 28.9
    assert second["hko_source_day_epoch_confirmed"] is False
    assert second["market_bucket"] == 25


def test_changed_reported_max_confirms_new_hko_source_day_epoch() -> None:
    previous = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:00", current=25.8, maximum=28.9, minimum=25.2
        ),
        daily_extract_json=None,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(27.0),
        now=datetime(2026, 8, 1, 16, 12, tzinfo=timezone.utc),
    )
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:10", current=26.0, maximum=26.0, minimum=25.8
        ),
        daily_extract_json=None,
        final_source_status="final_not_published",
        previous_snapshot=previous,
        vhhh_metar_json=vhhh(27.0),
        now=datetime(2026, 8, 1, 16, 22, tzinfo=timezone.utc),
    )

    assert snapshot["hko_running_daily_max_c"] == 26.0
    assert snapshot["hko_source_day_epoch_confirmed"] is True
    assert snapshot["hko_source_day_epoch_status"] == (
        "confirmed_after_reported_max_changed"
    )
    assert snapshot["market_bucket"] == 26


def test_final_hko_value_remains_separate_from_provisional_rollover_state() -> None:
    final_payload = json.dumps({
        "stn": {"data": [{"month": 8, "dayData": [["2", "25.1", "26.8"]]}]}
    })
    snapshot = MODULE.build_snapshot(
        date(2026, 8, 2),
        regional_html=regional_at(
            timestamp="00:10", current=25.9, maximum=28.9, minimum=25.8
        ),
        daily_extract_json=final_payload,
        final_source_status="final_not_published",
        vhhh_metar_json=vhhh(27.0),
        now=datetime(2026, 8, 3, 1, 0, tzinfo=timezone.utc),
    )

    assert snapshot["hko_reported_running_daily_max_c"] == 28.9
    assert snapshot["hko_running_daily_max_c"] == 25.9
    assert snapshot["hko_final_daily_max_c"] == 26.8
    assert snapshot["daily_max_c"] == 26.8
    assert snapshot["market_bucket"] == 26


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
