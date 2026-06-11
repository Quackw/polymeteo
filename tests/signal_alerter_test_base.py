import argparse
from pathlib import Path

from scripts import signal_alerter


def _station_payload(
    *,
    raw,
    temp,
    phase="morning",
    dew_point=None,
    wind_kt=None,
    cloud=None,
):
    metar = {
        "raw": raw,
        "temp_c": temp,
    }
    if dew_point is not None:
        metar["dew_point_c"] = dew_point
    if wind_kt is not None:
        metar["wind_kt"] = wind_kt
    if cloud is not None:
        metar["cloud_cover_category"] = cloud
    return {
        "last_good_metar": metar,
        "last_good_metar_at": "2026-04-30T10:25:00+00:00",
        "last_day_state_info": {
            "state": "STALLING",
            "time_of_day_phase": phase,
        },
    }


class SignalAlerterTestBase:
    def setUp(self):
        self._original_source_disagreement_event = signal_alerter._source_disagreement_event
        self._original_temporal_gate = signal_alerter.TimeOracle.temporal_gate
        signal_alerter._source_disagreement_event = lambda *_args, **_kwargs: None
        signal_alerter.TimeOracle.temporal_gate = lambda *_args, **_kwargs: {"passed": True, "status": "OPEN"}

    def tearDown(self):
        signal_alerter._source_disagreement_event = self._original_source_disagreement_event
        signal_alerter.TimeOracle.temporal_gate = self._original_temporal_gate

    def _args(self, root: Path):
        return argparse.Namespace(
            day_state=root / "day_state.json",
            state_file=root / "signal_alerter_state.json",
            interval_sec=300,
            once=True,
            dry_run=True,
            alert_on_first_seen=False,
            icaos=["EGLC"],
            token="",
            chat_id="",
            noaa_timeout_sec=0.0,
            thermal_velocity_threshold=1.5,
            signals_file=root / "polytrade_signals.json",
        )

