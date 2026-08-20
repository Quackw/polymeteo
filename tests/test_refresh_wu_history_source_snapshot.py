import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "refresh_wu_history_source_snapshot.py"
SPEC = importlib.util.spec_from_file_location("wu_source_producer", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_validate_cache_preserves_missing_rows_as_statuses():
    summary = MODULE.validate_cache({
        "cities": {
            "SAEZ": {
                "target_local_date": "2026-08-01",
                "confirm_status": "current_day_summary_open",
                "source_confirmed_intraday": True,
            },
            "EGLC": {
                "target_local_date": "2026-08-02",
                "confirm_status": "row_missing",
                "source_confirmed_intraday": False,
            },
        }
    })

    assert summary["stations"] == 2
    assert summary["statuses"] == {
        "current_day_summary_open": 1,
        "row_missing": 1,
    }
    assert summary["source_confirmed_intraday"] == 1


def test_atomic_publish_leaves_no_temporary_file(tmp_path):
    path = tmp_path / "wu.json"
    MODULE.atomic_json(path, {"cities": {"SAEZ": {}}})

    assert json.loads(path.read_text(encoding="utf-8"))["cities"] == {
        "SAEZ": {}
    }
    assert not list(tmp_path.glob(".wu.json.*"))


def test_producer_cli_starts_from_tmp(tmp_path):
    result = subprocess.run(
        [sys.executable, str(PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--executor-root" in result.stdout
    assert "--output" in result.stdout


def test_normalize_cache_refetches_fahrenheit_in_native_market_units(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({
                "validTimeLocal": ["2026-08-05T07:00:00-0700"],
                "validTimeUtc": [1785938400],
                "temperatureMax": [70.0],
                "temperatureMin": [55.0],
            }).encode()

    class Source:
        WU_HISTORY_API_KEY = "secret"
        WU_HISTORY_API_URL = "https://example.test/history"

        @staticmethod
        def build_wu_history_confirm_entry(
            station, config, payload, *, target_local_date, now_utc
        ):
            assert station == "KSFO"
            assert target_local_date == "2026-08-05"
            return {
                "icao": station,
                "target_local_date": target_local_date,
                "source_summary_max_c": payload["temperatureMax"][0],
                "source_summary_min_c": payload["temperatureMin"][0],
                "confirm_status": "finalized_confirmed",
                "finalized": True,
            }

    observed_urls = []

    def open_url(url, timeout):
        observed_urls.append(url)
        return Response()

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", open_url)
    rows = MODULE.normalize_cache_market_units(
        {"KSFO": {
            "target_local_date": "2026-08-05",
            "source_summary_max_c": 22.0,
            "confirm_status": "finalized_confirmed",
        }},
        {"KSFO": {"tz": "America/Los_Angeles"}},
        Source(),
    )

    assert "units=e" in observed_urls[0]
    assert rows["KSFO"]["source_summary_unit"] == "F"
    assert rows["KSFO"]["source_summary_max_market_unit"] == 70.0
    assert round(rows["KSFO"]["source_summary_max_c"], 6) == 21.111111
    assert rows["KSFO"]["native_market_unit_preserved"] is True


def test_native_fetch_failure_keeps_metric_observation_but_denies_false_final(
    monkeypatch,
):
    class Source:
        WU_HISTORY_API_KEY = "secret"
        WU_HISTORY_API_URL = "https://example.test/history"

    def fail(*args, **kwargs):
        raise OSError("source unavailable")

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", fail)
    rows = MODULE.normalize_cache_market_units(
        {"KSFO": {
            "target_local_date": "2026-08-05",
            "source_summary_max_c": 22.0,
            "source_summary_min_c": 13.0,
            "source_summary_bucket": 22,
            "confirm_status": "finalized_confirmed",
            "finalized": True,
        }},
        {"KSFO": {"tz": "America/Los_Angeles"}},
        Source(),
    )

    row = rows["KSFO"]
    assert row["fallback_metric_source_summary_max_c"] == 22.0
    assert row["source_summary_max_c"] is None
    assert row["source_summary_max_market_unit"] is None
    assert row["finalized"] is False
    assert row["confirm_status"] == "native_market_unit_fetch_failed"
    assert row["native_market_unit_preserved"] is False


def test_closing_history_captures_d1_d2_and_skips_finalized_station(monkeypatch, tmp_path):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"{}"

    class Source:
        WU_HISTORY_API_KEY = "secret"
        WU_HISTORY_API_URL = "https://example.test/history"

        @staticmethod
        def build_wu_history_confirm_entry(
            station, config, payload, *, target_local_date, now_utc
        ):
            return {
                "icao": station,
                "target_local_date": target_local_date,
                "source_summary_max_c": 21.0,
                "source_summary_min_c": 12.0,
                "source_summary_bucket": 21,
                "confirm_status": "finalized_confirmed",
                "source_confirmed_intraday": True,
                "finalized": True,
            }

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", lambda *a, **k: Response())
    state = tmp_path / "closing_state.json"
    journal = tmp_path / "closing_journal.jsonl"
    now = datetime(2026, 8, 20, 12, 0, tzinfo=timezone.utc)

    result = MODULE.refresh_closing_history(
        stations={"EGLC": {"tz": "Europe/London"}},
        source=Source(),
        state_path=state,
        journal_path=journal,
        limit=12,
        now_utc=now,
    )

    assert result["failure_count"] == 0
    assert result["selected_station_count"] == 1
    assert result["station_days"]["EGLC|2026-08-19"]["finalized"] is True
    assert result["station_days"]["EGLC|2026-08-18"]["finalized"] is True
    assert result["station_days"]["EGLC|2026-08-19"]["decision_influence"] is False
    assert len(journal.read_text().splitlines()) == 2

    second = MODULE.refresh_closing_history(
        stations={"EGLC": {"tz": "Europe/London"}},
        source=Source(),
        state_path=state,
        journal_path=journal,
        limit=12,
        now_utc=now,
    )
    assert second["selected_station_count"] == 0
    assert len(journal.read_text().splitlines()) == 2
