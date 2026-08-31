import json
from datetime import datetime
from pathlib import Path

import pytest

pd = pytest.importorskip("pandas")

from scripts.ltac_publish_expected_outputs_surface import (
    append_publish_history,
    clear_stale_today_outputs,
    clear_today_forecast_outputs,
    merge_today_status_with_ingest,
    publish_temperature_output_contract,
    write_inference_status_only,
    write_live_status_only,
    write_ltac_published_surface,
)


class DummyRollingRow:
    def __init__(self, current_obs_local: str):
        # The real rolling builder retains the source's pandas timestamp.
        self._row = {"current_obs_local": pd.Timestamp(current_obs_local)}

    @property
    def iloc(self):
        class _ILoc:
            def __init__(self, row):
                self._row = row

            def __getitem__(self, _idx):
                return self._row

        return _ILoc(self._row)


class DummyOperationalForecast:
    def __init__(self):
        self.live_context = {"latest_obs_temp_c": 24.5}
        self.final_forecast_c = 30.4
        self.checkpoint_model = "ridge"
        self.rolling_row = DummyRollingRow("2026-06-11T14:00:00+00:00")
        self.confidence = "medium"
        self.interval_low_c = 29.0
        self.interval_high_c = 31.0


def test_write_surface_and_append_history(tmp_path: Path):
    canonical_path = tmp_path / "canonical.json"
    legacy_path = tmp_path / "legacy.json"
    history_path = tmp_path / "history.csv"
    report_path = tmp_path / "latest.md"
    live_today_view_path = tmp_path / "today.csv"
    live_features_path = tmp_path / "features.csv"

    def build_surface(payload, **kwargs):
        return {
            "surface_name": "ltac",
            "surface_version": "1",
            "forecast_date": payload.get("forecast_date"),
            "generated_at": "gen",
            "published_at": "pub",
            "station_id": "LTAC",
            "status": payload.get("status", "success"),
            "canonical_state": "ok",
            "publish_status": "published",
            "publish_eligible": True,
            "live_data_status": "fresh",
            "supporting_artifacts": {"source_payload_kind": kwargs["source_payload_kind"], "canonical_surface_path": str(canonical_path)},
            "source_freshness": {"validation_reasons": ["ok"], "today_rows": 5},
            "model_identity": {"model_name": "ridge"},
            "live_context": {"latest_obs_local": "2026-06-11T14:00:00+00:00"},
            "current_temperature_nowcast": 24.5,
            "predicted_daily_temperature": 30.4,
            "target_name": "daily_temperature_forecast",
        }

    payload = {"forecast_date": "2026-06-11", "status": "success"}
    surface = write_ltac_published_surface(
        payload,
        published_at=datetime(2026, 6, 11, 14, 0),
        source_payload_kind="unit_test",
        build_canonical_ltac_surface=build_surface,
        canonical_path=canonical_path,
        legacy_payload_path=legacy_path,
        report_path=report_path,
        direct_today_result_path=lambda _dt: tmp_path / "direct.json",
        live_today_view_path=live_today_view_path,
        live_features_path=live_features_path,
    )

    assert canonical_path.exists()
    assert legacy_path.exists()
    assert surface["surface_name"] == "ltac"

    append_publish_history(surface, publish_history_path=history_path)
    append_publish_history(surface, publish_history_path=history_path)
    history = pd.read_csv(history_path)
    assert len(history) == 1
    assert history.loc[0, "source_payload_kind"] == "unit_test"


def test_clear_and_merge_status_helpers(tmp_path: Path):
    today_view = tmp_path / "today.csv"
    features = tmp_path / "features.csv"
    ingest = tmp_path / "ingest.json"
    today_view.write_text("x", encoding="utf-8")
    features.write_text("x", encoding="utf-8")

    clear_stale_today_outputs(
        live_today_view_path=today_view,
        live_features_path=features,
    )
    assert not today_view.exists()
    assert not features.exists()

    features.write_text("x", encoding="utf-8")
    clear_today_forecast_outputs(live_features_path=features)
    assert not features.exists()

    ingest.write_text(
        json.dumps(
            {
                "today_data_status": "stale",
                "today_validation_reasons": ["old"],
                "today_validation_checks": {"obs": "stale"},
                "today_quarantine_staging_path": "/tmp/q.csv",
                "quarantine_mode": True,
                "fetch_failure_kind": "timeout",
            }
        ),
        encoding="utf-8",
    )
    merged = merge_today_status_with_ingest({"status": "stale"}, live_ingest_status_path=ingest)
    assert merged["reasons"] == ["old"]
    assert merged["quarantine_mode"] is True


def test_publish_temperature_output_contract_for_operational_result():
    result = DummyOperationalForecast()
    out = publish_temperature_output_contract(
        result,
        datetime(2026, 6, 11, 14, 0),
        operational_forecast_type=DummyOperationalForecast,
        target_name="daily_temperature_forecast",
        training_target_column="tmax_c",
        hour_result_output_contract=lambda _result, _ts: {"status": "fallback"},
    )
    assert out["predicted_daily_temperature"] == 30.4
    assert out["model_name"] == "ridge"
    assert out["forecast_date"] == "2026-06-11"
    assert out["input_observation_cutoff"] == "2026-06-11T14:00:00+00:00"


def test_status_only_writers_write_markdown_and_call_surface(tmp_path: Path):
    latest_forecast = tmp_path / "latest_forecast.md"
    ingest = tmp_path / "ingest.json"
    canonical = tmp_path / "canonical.json"
    today_view = tmp_path / "today.csv"
    features = tmp_path / "features.csv"

    seen = {"live": 0, "inference": 0, "history": 0}

    def write_surface(payload, *, published_at, source_payload_kind):
        assert payload
        assert published_at
        seen["live" if source_payload_kind == "status_only_live_validation" else "inference"] += 1
        return {"payload_kind": source_payload_kind}

    def append_history(_surface):
        seen["history"] += 1

    write_live_status_only(
        {"status": "missing"},
        datetime(2026, 6, 11, 13, 0),
        live_ingest_status_path=ingest,
        live_today_view_path=today_view,
        live_features_path=features,
        target_name="daily_temperature_forecast",
        training_target_column="tmax_c",
        build_live_status_only_payload=lambda *_args, **_kwargs: ({"status": "missing"}, "blocked"),
        live_status_only_markdown_lines=lambda *_args, **_kwargs: ["live status"],
        write_surface=write_surface,
        append_history=append_history,
        canonical_result_path=canonical,
        latest_forecast_markdown_path=latest_forecast,
    )

    write_inference_status_only(
        "blocked",
        "reason",
        datetime(2026, 6, 11, 13, 5),
        audit_trail={"a": 1},
        artifact_path="/tmp/artifact.pkl",
        live_features_path=features,
        target_name="daily_temperature_forecast",
        training_target_column="tmax_c",
        build_inference_status_only_payload=lambda *_args, **_kwargs: {"status": "blocked"},
        inference_status_only_markdown_lines=lambda *_args, **_kwargs: ["inference status"],
        write_surface=write_surface,
        append_history=append_history,
        canonical_result_path=canonical,
        latest_forecast_markdown_path=latest_forecast,
    )

    assert seen["live"] == 1
    assert seen["inference"] == 1
    assert seen["history"] == 2
    assert latest_forecast.read_text(encoding="utf-8") == "inference status\n"
