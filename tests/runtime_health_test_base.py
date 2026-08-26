import copy
from collections import deque

import polymeteo_unified as pm
import core.project_runtime as pr


class RuntimeHealthTestBase:
    def setUp(self):
        self.orig_network_health = dict(pr._network_health)
        self.orig_last_log = dict(pr._last_log_by_key)
        self.orig_recent_update_ids = deque(pm.bot_state.get("recent_update_ids", deque()), maxlen=500)
        self.orig_recent_update_id_set = set(pm.bot_state.get("recent_update_id_set", set()))
        self.orig_recent_callback_ids = deque(pm.bot_state.get("recent_callback_ids", deque()), maxlen=500)
        self.orig_recent_callback_id_set = set(pm.bot_state.get("recent_callback_id_set", set()))
        self.orig_recent_callback_actions = dict(pm.bot_state.get("recent_callback_actions", {}))
        self.station_icao = "EHAM"
        self.orig_station_state = {
            "day_max": pm.state[self.station_icao].get("day_max"),
            "day_max_time_local": pm.state[self.station_icao].get("day_max_time_local"),
            "day_max_hour_local": pm.state[self.station_icao].get("day_max_hour_local"),
            "day_max_time_unknown": pm.state[self.station_icao].get("day_max_time_unknown"),
            "day_state_date": pm.state[self.station_icao].get("day_state_date"),
            "predicted_max": pm.state[self.station_icao].get("predicted_max"),
            "forecast_decision": copy.deepcopy(pm.state[self.station_icao].get("forecast_decision")),
            "confidence": pm.state[self.station_icao].get("confidence"),
            "last_taf_info": copy.deepcopy(pm.state[self.station_icao].get("last_taf_info")),
            "last_source_qc_info": copy.deepcopy(pm.state[self.station_icao].get("last_source_qc_info")),
            "last_source_reliability_info": copy.deepcopy(pm.state[self.station_icao].get("last_source_reliability_info")),
            "model_max_avg": pm.state[self.station_icao].get("model_max_avg"),
            "model_max_range": copy.deepcopy(pm.state[self.station_icao].get("model_max_range")),
            "model_maxes": copy.deepcopy(pm.state[self.station_icao].get("model_maxes")),
            "model_maxes_tomorrow": copy.deepcopy(pm.state[self.station_icao].get("model_maxes_tomorrow")),
            "model_maxes_by_day": copy.deepcopy(pm.state[self.station_icao].get("model_maxes_by_day")),
            "model_cycle_updated_at": pm.state[self.station_icao].get("model_cycle_updated_at"),
            "last_temperature_contract": copy.deepcopy(pm.state[self.station_icao].get("last_temperature_contract")),
            "last_metar": copy.deepcopy(pm.state[self.station_icao].get("last_metar")),
            "stats_log": copy.deepcopy(pm.state[self.station_icao].get("stats_log")),
            "verification_counters": copy.deepcopy(pm.state[self.station_icao].get("verification_counters")),
            "last_verification_row_id": pm.state[self.station_icao].get("last_verification_row_id"),
            "last_verification_date": pm.state[self.station_icao].get("last_verification_date"),
            "alerted": set(pm.state[self.station_icao].get("alerted", set())),
            "_last_used_taf_tx": pm.state[self.station_icao].get("_last_used_taf_tx"),
            "last_boundary_risk_info": pm.state[self.station_icao].get("last_boundary_risk_info"),
            "last_signal_snapshot": pm.state[self.station_icao].get("last_signal_snapshot"),
            "best_signal_snapshot": pm.state[self.station_icao].get("best_signal_snapshot"),
            "decision_timeline": list(pm.state[self.station_icao].get("decision_timeline", [])),
        }
        try:
            self.orig_offset_file = pm.TELEGRAM_OFFSET_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_offset_file = None
        try:
            self.orig_day_state_file = pm.DAY_STATE_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_file = None
        try:
            self.orig_day_state_floor_file = pm.DAY_STATE_FLOOR_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_floor_file = None
        try:
            self.orig_day_state_regression_audit_file = pm.DAY_STATE_REGRESSION_AUDIT_FILE.read_text(encoding="utf-8")
        except Exception:
            self.orig_day_state_regression_audit_file = None
        pr._network_health.clear()
        pr._last_log_by_key.clear()
        pm.bot_state["recent_update_ids"] = deque(maxlen=500)
        pm.bot_state["recent_update_id_set"] = set()
        pm.bot_state["recent_callback_ids"] = deque(maxlen=500)
        pm.bot_state["recent_callback_id_set"] = set()
        pm.bot_state["recent_callback_actions"] = {}

    def tearDown(self):
        pr._network_health.clear()
        pr._network_health.update(self.orig_network_health)
        pr._last_log_by_key.clear()
        pr._last_log_by_key.update(self.orig_last_log)
        pm.bot_state["recent_update_ids"] = deque(self.orig_recent_update_ids, maxlen=500)
        pm.bot_state["recent_update_id_set"] = set(self.orig_recent_update_id_set)
        pm.bot_state["recent_callback_ids"] = deque(self.orig_recent_callback_ids, maxlen=500)
        pm.bot_state["recent_callback_id_set"] = set(self.orig_recent_callback_id_set)
        pm.bot_state["recent_callback_actions"] = dict(self.orig_recent_callback_actions)
        for key, value in self.orig_station_state.items():
            if key == "alerted":
                pm.state[self.station_icao][key] = set(value)
            elif key == "decision_timeline":
                pm.state[self.station_icao][key] = list(value)
            else:
                pm.state[self.station_icao][key] = value
        if self.orig_offset_file is None:
            try:
                pm.TELEGRAM_OFFSET_FILE.unlink()
            except Exception:
                pass
        else:
            pm.TELEGRAM_OFFSET_FILE.write_text(self.orig_offset_file, encoding="utf-8")
        if self.orig_day_state_file is None:
            try:
                pm.DAY_STATE_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_FILE.write_text(self.orig_day_state_file, encoding="utf-8")
        if self.orig_day_state_floor_file is None:
            try:
                pm.DAY_STATE_FLOOR_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_FLOOR_FILE.write_text(self.orig_day_state_floor_file, encoding="utf-8")
        if self.orig_day_state_regression_audit_file is None:
            try:
                pm.DAY_STATE_REGRESSION_AUDIT_FILE.unlink()
            except Exception:
                pass
        else:
            pm.DAY_STATE_REGRESSION_AUDIT_FILE.write_text(self.orig_day_state_regression_audit_file, encoding="utf-8")

