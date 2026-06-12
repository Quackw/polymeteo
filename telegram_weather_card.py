"""Compatibility module alias for Telegram weather card helpers."""

import sys

from core import telegram_weather_card as _impl

sys.modules[__name__] = _impl
