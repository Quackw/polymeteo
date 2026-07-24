import fcntl
import importlib.util
from pathlib import Path


MODULE_PATH = (
    Path(__file__).parents[1]
    / "deploy"
    / "bin"
    / "run_serialized_weather_analysis.py"
)
SPEC = importlib.util.spec_from_file_location("serialized_weather_analysis", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_busy_lock_is_deferred_instead_of_raising(tmp_path):
    lock_path = tmp_path / "analysis.lock"
    with lock_path.open("a+") as holder, lock_path.open("a+") as contender:
        fcntl.flock(holder.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert MODULE.acquire(contender, 0) is None


def test_task_status_does_not_overwrite_other_task(tmp_path, monkeypatch):
    monkeypatch.setattr(MODULE, "STATUS_DIR", tmp_path / "per-task")
    monkeypatch.setattr(MODULE, "STATUS", tmp_path / "latest.json")

    MODULE.write_status("asia_flip", {"task": "asia_flip", "status": "deferred"})
    MODULE.write_status("us_range", {"task": "us_range", "status": "ok"})

    assert '"task": "asia_flip"' in (
        tmp_path / "per-task" / "asia_flip.json"
    ).read_text()
    assert '"task": "us_range"' in (
        tmp_path / "per-task" / "us_range.json"
    ).read_text()
    assert '"task": "us_range"' in (tmp_path / "latest.json").read_text()


def test_causal_task_only_runs_its_own_two_reports():
    assert MODULE.TASKS["causal"] == (
        ("work/build_causal_candidate_journal.py",),
        ("work/build_cheap_exact_yes_cohort.py",),
    )
