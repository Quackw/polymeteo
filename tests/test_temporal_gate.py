import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from core.time_oracle import TimeOracle
from analysis.project_threshold_policy import temporal_trading_window_open


class TemporalGateTimeTravelTests(unittest.TestCase):
    def _utc(self, hour, minute=0):
        return datetime(2026, 5, 3, hour, minute, tzinfo=timezone.utc)

    def _gate_at(self, icao, hour, minute=0):
        with patch.object(TimeOracle, "now_utc", return_value=self._utc(hour, minute)):
            return TimeOracle.temporal_gate(icao)

    def test_madrid_0900_cest_is_pre_market_watch(self):
        gate = self._gate_at("LEMD", 7, 0)

        self.assertFalse(gate["passed"])
        self.assertEqual(gate["status"], "WATCH")
        self.assertEqual(gate["phase"], "PRE_MARKET")
        self.assertEqual(gate["local_time"].strftime("%H:%M"), "09:00")

    def test_madrid_1500_cest_is_open(self):
        gate = self._gate_at("LEMD", 13, 0)

        self.assertTrue(gate["passed"])
        self.assertEqual(gate["status"], "OPEN")
        self.assertEqual(gate["phase"], "SNIPER_WINDOW")
        self.assertEqual(gate["local_time"].strftime("%H:%M"), "15:00")

    def test_madrid_1800_cest_is_blocked(self):
        gate = self._gate_at("LEMD", 16, 0)

        self.assertFalse(gate["passed"])
        self.assertEqual(gate["status"], "BLOCKED")
        self.assertEqual(gate["reason"], "BLOCKED (Temporal Gate)")
        self.assertEqual(gate["local_time"].strftime("%H:%M"), "18:00")

    def test_london_open_while_tokyo_blocked_at_1130_utc(self):
        with patch.object(TimeOracle, "now_utc", return_value=self._utc(11, 30)):
            london = TimeOracle.temporal_gate("EGLC")
            tokyo = TimeOracle.temporal_gate("RJTT")

        self.assertTrue(london["passed"])
        self.assertEqual(london["local_time"].strftime("%H:%M"), "12:30")
        self.assertFalse(tokyo["passed"])
        self.assertEqual(tokyo["local_time"].strftime("%H:%M"), "20:30")

    def test_tokyo_early_decision_window_opens_at_0700_jst(self):
        gate = self._gate_at("RJTT", 22, 30)

        self.assertTrue(gate["passed"])
        self.assertEqual(gate["status"], "OPEN")
        self.assertEqual(gate["phase"], "SNIPER_WINDOW")
        self.assertEqual(gate["local_time"].strftime("%H:%M"), "07:30")

    def test_shanghai_early_decision_window_opens_at_0700_cst(self):
        gate = self._gate_at("ZSPD", 23, 30)

        self.assertTrue(gate["passed"])
        self.assertEqual(gate["status"], "OPEN")
        self.assertEqual(gate["phase"], "SNIPER_WINDOW")
        self.assertEqual(gate["local_time"].strftime("%H:%M"), "07:30")

    def test_policy_gate_uses_time_oracle_when_icao_is_available(self):
        day_state_info = {
            "state": "STALLING",
            "closeout_mode": False,
            "temperature_phase": "morning_build",
            "time_of_day_phase": "morning",
        }
        with patch.object(TimeOracle, "now_utc", return_value=self._utc(12, 0)):
            self.assertTrue(temporal_trading_window_open(day_state_info, icao="LEMD"))
        with patch.object(TimeOracle, "now_utc", return_value=self._utc(7, 0)):
            self.assertFalse(temporal_trading_window_open(day_state_info, icao="LEMD"))


if __name__ == "__main__":
    unittest.main()
