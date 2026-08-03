import importlib.util
import json
import os
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "build_weather_project_integrity_audit.py"
SPEC = importlib.util.spec_from_file_location("build_weather_project_integrity_audit", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def test_large_json_is_deferred_and_never_labelled_verified(tmp_path):
    path = tmp_path / "large.json"
    path.write_text("{}", encoding="utf-8")
    original = MODULE.MAX_FAST_JSON_BYTES
    MODULE.MAX_FAST_JSON_BYTES = 1
    try:
        bad, skipped = MODULE.check_json_files(tmp_path, tmp_path)
    finally:
        MODULE.MAX_FAST_JSON_BYTES = original
    assert bad == []
    assert skipped == [{"path": "large.json", "size": 2, "reason": "large_json_deferred"}]


def test_malformed_active_json_is_critical(tmp_path):
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    bad, skipped = MODULE.check_json_files(tmp_path, tmp_path)
    assert skipped == []
    assert bad[0]["path"] == "broken.json"


def test_old_json_is_outside_fast_scope(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"ok": True}), encoding="utf-8")
    os.utime(path, (1, 1))
    bad, skipped = MODULE.check_json_files(tmp_path, tmp_path)
    assert bad == []
    assert skipped == []
