import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import polymeteo_unified as pm

class BotCharacterizationTestBase:
    def setUp(self):
        self.original_functions = {}
        self._patch("register_chat_id", lambda chat_id: None)
        self._patch("answer_callback", lambda callback_id, text="": None)
        self.original_sleep = pm.time.sleep
        pm.time.sleep = lambda *_args, **_kwargs: None

    def tearDown(self):
        for name, original in self.original_functions.items():
            setattr(pm, name, original)
        pm.time.sleep = self.original_sleep

    def _patch(self, name, replacement):
        self.original_functions.setdefault(name, getattr(pm, name))
        setattr(pm, name, replacement)
