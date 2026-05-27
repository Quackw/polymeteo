from __future__ import annotations

from scripts import build_taipei_source_override_audit as audit


def test_source_family_detects_cwa_station_override() -> None:
    text = """
    The resolution source for this market will be information from the Taipei
    Central Weather Administration, available here:
    https://www.cwa.gov.tw/V8/C/W/OBS_Station.html?ID=46692.
    The resolution source measures temperatures in Celsius to one decimal place.
    """

    family, source_url, precision, notes = audit.source_family_from_text(text)

    assert family == "cwa_46692_taipei"
    assert source_url.endswith("ID=46692")
    assert precision == "celsius_one_decimal"
    assert "not WU/RCSS" in notes


def test_source_family_detects_wu_rcss_no_override() -> None:
    text = """
    The resolution source will be Wunderground daily history available at
    https://www.wunderground.com/history/daily/tw/taipei/RCSS.
    The source measures whole degrees Celsius.
    """

    family, source_url, precision, _notes = audit.source_family_from_text(text)

    assert family == "wu_rcss"
    assert "wunderground.com" in source_url
    assert precision == "whole_degree_celsius"


def test_summary_recommends_cwa_track_when_all_rows_are_cwa() -> None:
    summary = audit.summarize(
        [
            {"override_verdict": "source_override_confirmed", "source_family": "cwa_46692_taipei"},
            {"override_verdict": "source_override_confirmed", "source_family": "cwa_46692_taipei"},
        ]
    )

    assert summary["cluster_verdict"] == "source_override_confirmed_for_all_mismatches"
    assert summary["recommended_status"] == "move_from_hard_source_block_to_cwa_source_track"


def test_event_slug_from_winning_slug_strips_bucket_suffix() -> None:
    assert (
        audit.event_slug_from_winning_slug("highest-temperature-in-taipei-on-march-21-2026-22c")
        == "highest-temperature-in-taipei-on-march-21-2026"
    )
    assert (
        audit.event_slug_from_winning_slug("highest-temperature-in-taipei-on-march-26-2026-27corhigher")
        == "highest-temperature-in-taipei-on-march-26-2026"
    )
    assert (
        audit.event_slug_from_winning_slug("highest-temperature-in-taipei-on-march-29-2026-22corbelow")
        == "highest-temperature-in-taipei-on-march-29-2026"
    )
