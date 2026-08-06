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


def test_json_disappearing_during_scan_is_deferred_not_corrupt(tmp_path, monkeypatch):
    path = tmp_path / "transient.json"
    path.write_text("{}", encoding="utf-8")
    original_open = Path.open

    def disappearing_open(self, *args, **kwargs):
        if self == path:
            self.unlink()
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disappearing_open)
    bad, skipped = MODULE.check_json_files(tmp_path, tmp_path)

    assert bad == []
    assert skipped == [
        {"path": "transient.json", "reason": "transient_file_disappeared"}
    ]


def test_cumulative_json_budget_is_explicitly_deferred(tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    first.write_text("{}", encoding="utf-8")
    second.write_text("{}", encoding="utf-8")
    original = MODULE.MAX_FAST_JSON_TOTAL_BYTES
    MODULE.MAX_FAST_JSON_TOTAL_BYTES = 2
    try:
        bad, skipped = MODULE.check_json_files(tmp_path, tmp_path)
    finally:
        MODULE.MAX_FAST_JSON_TOTAL_BYTES = original
    assert bad == []
    assert len(skipped) == 1
    assert skipped[0]["reason"] == "fast_json_budget_deferred"


def test_payload_reports_full_deferred_counts_by_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(MODULE, "run_date", lambda: "2026-08-06")
    monkeypatch.setattr(
        MODULE,
        "check_json_files",
        lambda out, root: (
            [],
            [
                {"path": f"outputs/{index}.json", "reason": "fast_json_budget_deferred"}
                for index in range(105)
            ],
        ),
    )
    monkeypatch.setattr(MODULE, "check_csv_files", lambda out, root: ([], []))
    monkeypatch.setattr(MODULE, "check_python_compile", lambda root: [])
    monkeypatch.setattr(
        MODULE,
        "current_board",
        lambda date, out: {"hardening_status": "warn"},
    )

    payload = MODULE.build_payload(tmp_path, tmp_path)

    assert payload["status"] == "warn"
    assert payload["deferred_artifact_count"] == 105
    assert payload["deferred_artifact_reasons"] == {
        "fast_json_budget_deferred": 105,
    }
    assert len(payload["deferred_large_artifacts"]) == 100
