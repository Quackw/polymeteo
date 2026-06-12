"""Compatibility wrapper for manual micro-live entry helpers."""

import sys

from project_paths import data_file


try:
    from trading import project_micro_live_entries as _impl
except ModuleNotFoundError:
    MICRO_LIVE_ENTRIES_JSONL = data_file("micro_live_entries.jsonl")
    SERVER_SAFE_COLLECTOR_ONLY = True

    def parse_micro_entry_text(_text):
        return None, "Команда недоступна в server_safe collector bundle."

    def format_micro_entry_help():
        return "Micro-live entry helpers недоступны в server_safe collector bundle."

    def format_micro_entry_confirmation(_row):
        return "Micro-live entry journal недоступен в server_safe collector bundle."

    def append_micro_entry(_row, *, path=MICRO_LIVE_ENTRIES_JSONL):
        return {
            "status": "disabled",
            "reason": "server_safe_collector_only",
            "path": str(path),
        }

    def entry_key(row):
        return "|".join(
            [
                str((row or {}).get("timestamp_utc") or ""),
                str((row or {}).get("icao") or "").upper(),
                str((row or {}).get("local_date") or ""),
                str((row or {}).get("bucket_c") or ""),
                str((row or {}).get("side") or "").upper(),
                str((row or {}).get("price") or ""),
            ]
        )

    __all__ = [
        "MICRO_LIVE_ENTRIES_JSONL",
        "SERVER_SAFE_COLLECTOR_ONLY",
        "append_micro_entry",
        "entry_key",
        "format_micro_entry_confirmation",
        "format_micro_entry_help",
        "parse_micro_entry_text",
    ]
else:
    sys.modules[__name__] = _impl
