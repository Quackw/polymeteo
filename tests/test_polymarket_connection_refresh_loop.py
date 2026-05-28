from __future__ import annotations

from pathlib import Path

from scripts.polymarket_connection_refresh_loop import run_cycle


def test_refresh_loop_runs_topology_before_hub(tmp_path: Path) -> None:
    calls: list[str] = []

    def topology_runner() -> dict:
        calls.append("topology")
        return {
            "summary": {
                "listing_discovery_failed": False,
                "visible_page_status": "ok",
            }
        }

    def hub_runner() -> dict:
        calls.append("hub")
        return {
            "health": {
                "status": "ok",
                "issues": [],
                "quote_rows": 4,
                "open_child_markets": 2,
                "topology_age_sec": 12.0,
            }
        }

    payload = run_cycle(
        topology_runner=topology_runner,
        hub_runner=hub_runner,
        output_json=tmp_path / "loop.json",
        output_md=tmp_path / "loop.md",
        log_path=tmp_path / "loop.log",
    )

    assert calls == ["topology", "hub"]
    assert payload["status"] == "ok"
    assert payload["hub_health"]["quote_rows"] == 4
    assert (tmp_path / "loop.json").exists()
    assert (tmp_path / "loop.md").exists()
    assert (tmp_path / "loop.log").exists()


def test_refresh_loop_still_runs_hub_after_topology_failure(tmp_path: Path) -> None:
    calls: list[str] = []

    def topology_runner() -> dict:
        calls.append("topology")
        raise RuntimeError("network down")

    def hub_runner() -> dict:
        calls.append("hub")
        return {
            "health": {
                "status": "degraded",
                "issues": ["using_last_good_quote_cache"],
                "quote_rows": 4,
                "open_child_markets": 2,
                "topology_age_sec": 999.0,
                "last_good_cache_used": True,
            }
        }

    payload = run_cycle(
        topology_runner=topology_runner,
        hub_runner=hub_runner,
        output_json=tmp_path / "loop.json",
        output_md=tmp_path / "loop.md",
        log_path=tmp_path / "loop.log",
    )

    assert calls == ["topology", "hub"]
    assert payload["status"] == "degraded"
    assert payload["topology_status"] == "failed"
    assert payload["hub_health"]["last_good_cache_used"] is True
