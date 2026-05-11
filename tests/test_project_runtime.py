import os
import unittest

from project_paths import DATA_DIR, DOCS_DIR, LOGS_DIR, RUNTIME_DIR, data_file
from project_runtime import telegram_message_block_reason


class ProjectPathsTests(unittest.TestCase):
    def test_runtime_directories_exist(self):
        self.assertTrue(DATA_DIR.exists())
        self.assertTrue(DOCS_DIR.exists())
        self.assertTrue(LOGS_DIR.exists())
        self.assertTrue(RUNTIME_DIR.exists())

    def test_data_file_prefers_project_path_for_new_files(self):
        target = data_file("unit_test_sample.json")
        self.assertEqual(target.parent, DATA_DIR)

    def test_legacy_temperature_step_alerts_are_blocked_before_telegram(self):
        reason = telegram_message_block_reason(
            "sendMessage",
            {"text": "🌡 [Мадрид] Температура изменилась!\n📈 Текущая: 15.0°C"},
        )

        self.assertIsNotNone(reason)
        self.assertIn("legacy_alert", reason)

    def test_regular_station_cards_are_not_blocked(self):
        reason = telegram_message_block_reason(
            "sendMessage",
            {"text": "Madrid 🇪🇸 (LEMD)\n📊 ТОРГОВЫЙ СИГНАЛ\n• Цель рынка: ≥19.0°C"},
        )

        self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main()
