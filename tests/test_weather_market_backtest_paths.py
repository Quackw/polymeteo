import os
from unittest import TestCase
from unittest.mock import patch

from analysis import weather_market_backtest


class WeatherMarketBacktestPathTests(TestCase):
    def test_default_db_path_uses_local_workspace_without_override(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                weather_market_backtest.default_db_path(),
                weather_market_backtest.DEFAULT_LOCAL_DB_PATH,
            )

    def test_default_db_path_allows_external_override(self) -> None:
        with patch.dict(os.environ, {"POLYMARKET_BACKTEST_DB": "~/poly/polymarket.sqlite"}):
            self.assertEqual(
                str(weather_market_backtest.default_db_path()),
                str(weather_market_backtest.Path("~/poly/polymarket.sqlite").expanduser()),
            )
