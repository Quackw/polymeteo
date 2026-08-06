import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "work/compact_weatherbuck_v2_state.py"
SPEC = importlib.util.spec_from_file_location("compact_weatherbuck_v2_state", PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def state() -> dict:
    observations = [
        {
            "captured_at_utc": f"2026-08-06T05:{minute:02d}:00+00:00",
            "rotation_attempted": minute % 2 == 0,
            "scenario": "HEATING",
            "ladder": [{"role": "CURRENT", "payload": list(range(50))}],
        }
        for minute in range(20)
    ]
    return {
        "cases": {
            "case": {
                "status": "SETTLED",
                "settlement_evidence": {"official": True},
                "dynamic_rotation_lane": {
                    "observations": observations,
                    "replacements": [{"id": "replacement-1"}],
                },
            }
        },
        "dynamic_heating_cases": {},
        "observed_cases": {
            "case": {
                "entry_legs": [{
                    "rank": 1,
                    "bucket": "31",
                    "token_id": "yes-31",
                    "large_unused_payload": list(range(100)),
                }]
            }
        },
    }


def test_dry_run_does_not_write_state(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    original = state()
    path.write_text(json.dumps(original), encoding="utf-8")

    result = MODULE.compact_file(path, apply=False)

    assert result["status"] == "ready_to_apply"
    assert result["after_bytes"] < result["before_bytes"]
    assert json.loads(path.read_text()) == original


def test_apply_keeps_critical_evidence_and_writes_backup(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    backup = tmp_path / "state.before.json"
    original = state()
    path.write_text(json.dumps(original), encoding="utf-8")

    result = MODULE.compact_file(path, apply=True, backup_path=backup)
    compacted = json.loads(path.read_text())

    assert result["status"] == "applied"
    assert json.loads(backup.read_text()) == original
    archive = result["observation_archive"]
    assert archive["status"] == "archived"
    archived_rows = [
        json.loads(line)
        for line in Path(archive["path"]).read_text(encoding="utf-8").splitlines()
    ]
    assert len(archived_rows) == 16
    assert archived_rows[0]["observation"]["ladder"]
    assert compacted["cases"]["case"]["settlement_evidence"] == {"official": True}
    assert compacted["cases"]["case"]["dynamic_rotation_lane"]["replacements"] == [
        {"id": "replacement-1"}
    ]
    assert len(compacted["cases"]["case"]["dynamic_rotation_lane"]["observations"]) == 4
    assert "entry_legs" not in compacted["observed_cases"]["case"]
