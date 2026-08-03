import importlib.util
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "deploy" / "bin" / "publish_executor_state.py"
SPEC = importlib.util.spec_from_file_location("publish_executor_state", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def test_weather_truth_comes_from_current_runtime_release():
    runtime = Path("/runtime/current")
    shared = Path("/shared")
    assert MODULE.source_path(
        "data/day_state.json", runtime_root=runtime, shared_root=shared
    ) == runtime / "data/day_state.json"
    assert MODULE.source_path(
        "runtime/polymeteo_minute_state.json", runtime_root=runtime, shared_root=shared
    ) == runtime / "runtime/polymeteo_minute_state.json"


def test_market_topology_remains_owned_by_shared_collector_root():
    runtime = Path("/runtime/current")
    shared = Path("/shared")
    assert MODULE.source_path(
        "data/polymarket_connection_quote_cache.json",
        runtime_root=runtime,
        shared_root=shared,
    ) == shared / "data/polymarket_connection_quote_cache.json"
