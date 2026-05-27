from __future__ import annotations

from scripts.probe_taipei_cwa_historyapi_connector import (
    classify_api_response,
    dataset_capabilities,
    station_snapshot_from_api,
)


def test_dataset_capabilities_detects_historyapi_dataset_and_station() -> None:
    text = "JSON XML API historyAPI | O-A0001-001 | station 46692"

    caps = dataset_capabilities(text)

    assert caps["mentions_dataset_id"] is True
    assert caps["mentions_api"] is True
    assert caps["mentions_historyapi"] is True
    assert caps["mentions_json"] is True
    assert caps["mentions_station_46692"] is True


def test_classify_api_response_marks_missing_authorization() -> None:
    assert (
        classify_api_response(401, "401 Forbidden: Authorization key is not correct.", auth_provided=False)
        == "auth_required_or_invalid"
    )


def test_station_snapshot_from_api_extracts_minimal_current_station_fields() -> None:
    body = """
    {
      "records": {
        "Station": [{
          "StationId": "46692",
          "StationName": "Taipei",
          "ObsTime": {"DateTime": "2026-05-27T14:00:00+08:00"},
          "WeatherElement": {"AirTemperature": "38.2"}
        }]
      }
    }
    """

    snapshot = station_snapshot_from_api(body)

    assert snapshot["station_id"] == "46692"
    assert snapshot["station_name"] == "Taipei"
    assert snapshot["air_temperature_c"] == "38.2"
    assert snapshot["datetime"] == "2026-05-27T14:00:00+08:00"
