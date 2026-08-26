import os
import unittest

from project_paths import DATA_DIR, DOCS_DIR, LOGS_DIR, RUNTIME_DIR, data_file
from core.project_runtime import (
    PROJECT_ALERTS_KILL_SWITCH,
    TELEGRAM_OUTBOUND_KILL_SWITCH,
    project_alerts_enabled,
    telegram_message_block_reason,
    telegram_outbound_enabled,
)


class ProjectPathsTests(unittest.TestCase):
    def setUp(self):
        self._telegram_kill_switch_was_enabled = TELEGRAM_OUTBOUND_KILL_SWITCH.exists()
        self._alerts_kill_switch_was_enabled = PROJECT_ALERTS_KILL_SWITCH.exists()
        TELEGRAM_OUTBOUND_KILL_SWITCH.unlink(missing_ok=True)
        PROJECT_ALERTS_KILL_SWITCH.unlink(missing_ok=True)

    def tearDown(self):
        TELEGRAM_OUTBOUND_KILL_SWITCH.unlink(missing_ok=True)
        if self._telegram_kill_switch_was_enabled:
            TELEGRAM_OUTBOUND_KILL_SWITCH.touch()
        PROJECT_ALERTS_KILL_SWITCH.unlink(missing_ok=True)
        if self._alerts_kill_switch_was_enabled:
            PROJECT_ALERTS_KILL_SWITCH.touch()

    def test_runtime_directories_exist(self):
        self.assertTrue(DATA_DIR.exists())
        self.assertTrue(DOCS_DIR.exists())
        self.assertTrue(LOGS_DIR.exists())
        self.assertTrue(RUNTIME_DIR.exists())

    def test_data_file_prefers_project_path_for_new_files(self):
        target = data_file("unit_test_sample.json")
        self.assertEqual(target.parent, DATA_DIR)

    def test_legacy_temperature_step_alerts_are_blocked_before_telegram(self):
        old_value = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "true"
        try:
            reason = telegram_message_block_reason(
                "sendMessage",
                {"text": "🌡 [Мадрид] Температура изменилась!\n📈 Текущая: 15.0°C"},
            )
        finally:
            if old_value is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_value

        self.assertIsNotNone(reason)
        self.assertIn("legacy_alert", reason)

    def test_regular_station_cards_are_not_blocked(self):
        old_value = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "true"
        try:
            reason = telegram_message_block_reason(
                "sendMessage",
                {"text": "Madrid 🇪🇸 (LEMD)\n📊 ТОРГОВЫЙ СИГНАЛ\n• Цель рынка: ≥19.0°C"},
            )
        finally:
            if old_value is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_value

        self.assertIsNone(reason)

    def test_unified_tg_is_disabled_by_default(self):
        old_outbound = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        old_unified = os.environ.get("POLYMETEO_UNIFIED_TG_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "true"
        os.environ.pop("POLYMETEO_UNIFIED_TG_ENABLED", None)
        try:
            reason = telegram_message_block_reason(
                "sendMessage",
                {"text": "Старая runtime-карточка"},
                source="UnifiedTG",
            )
        finally:
            if old_outbound is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_outbound
            if old_unified is None:
                os.environ.pop("POLYMETEO_UNIFIED_TG_ENABLED", None)
            else:
                os.environ["POLYMETEO_UNIFIED_TG_ENABLED"] = old_unified

        self.assertEqual(reason, "unified_tg_disabled")

    def test_weather_brain_preflip_tg_is_not_blocked_by_unified_gate(self):
        old_outbound = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        old_unified = os.environ.get("POLYMETEO_UNIFIED_TG_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "true"
        os.environ.pop("POLYMETEO_UNIFIED_TG_ENABLED", None)
        try:
            reason = telegram_message_block_reason(
                "sendMessage",
                {"text": "🧠 <b>Погодный сигнал</b>"},
                source="WeatherBrainPreFlipTG",
            )
        finally:
            if old_outbound is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_outbound
            if old_unified is None:
                os.environ.pop("POLYMETEO_UNIFIED_TG_ENABLED", None)
            else:
                os.environ["POLYMETEO_UNIFIED_TG_ENABLED"] = old_unified

        self.assertIsNone(reason)

    def test_telegram_outbound_mute_blocks_all_outbound_methods(self):
        old_value = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "false"
        try:
            methods = ("sendMessage", "editMessageText", "sendPhoto", "answerCallbackQuery")
            reasons = [
                telegram_message_block_reason(method, {"text": "Madrid 🇪🇸 (LEMD)\nкарточка"})
                for method in methods
            ]
        finally:
            if old_value is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_value

        self.assertEqual(reasons, ["telegram_outbound_disabled"] * 4)

    def test_telegram_outbound_mute_does_not_block_polling(self):
        old_value = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "false"
        try:
            reason = telegram_message_block_reason("getUpdates", {})
        finally:
            if old_value is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_value

        self.assertIsNone(reason)

    def test_telegram_outbound_kill_switch_overrides_env(self):
        old_value = os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED")
        os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = "true"
        TELEGRAM_OUTBOUND_KILL_SWITCH.touch()
        try:
            self.assertFalse(telegram_outbound_enabled())
            self.assertEqual(
                telegram_message_block_reason("sendMessage", {"text": "Madrid card"}),
                "telegram_outbound_disabled",
            )
        finally:
            TELEGRAM_OUTBOUND_KILL_SWITCH.unlink(missing_ok=True)
            if old_value is None:
                os.environ.pop("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", None)
            else:
                os.environ["POLYMETEO_TELEGRAM_OUTBOUND_ENABLED"] = old_value

    def test_project_alerts_kill_switch_overrides_env(self):
        old_value = os.environ.get("POLYMETEO_ALERTS_ENABLED")
        os.environ["POLYMETEO_ALERTS_ENABLED"] = "true"
        PROJECT_ALERTS_KILL_SWITCH.touch()
        try:
            self.assertFalse(project_alerts_enabled())
        finally:
            PROJECT_ALERTS_KILL_SWITCH.unlink(missing_ok=True)
            if old_value is None:
                os.environ.pop("POLYMETEO_ALERTS_ENABLED", None)
            else:
                os.environ["POLYMETEO_ALERTS_ENABLED"] = old_value

    def test_project_alerts_mute_env_disables_alert_pipelines(self):
        old_value = os.environ.get("POLYMETEO_ALERTS_MUTE")
        os.environ["POLYMETEO_ALERTS_MUTE"] = "true"
        try:
            self.assertFalse(project_alerts_enabled())
        finally:
            if old_value is None:
                os.environ.pop("POLYMETEO_ALERTS_MUTE", None)
            else:
                os.environ["POLYMETEO_ALERTS_MUTE"] = old_value


if __name__ == "__main__":
    unittest.main()
