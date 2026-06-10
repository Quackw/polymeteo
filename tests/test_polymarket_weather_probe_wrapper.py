from __future__ import annotations

import pytest

import market.polymarket_weather_probe as old_probe
import scripts.research.polymarket_weather_probe as new_probe


def test_old_polymarket_weather_probe_path_wraps_relocated_main() -> None:
    assert old_probe.main is new_probe.main


def test_polymarket_weather_probe_help_is_local(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["polymarket_weather_probe.py", "--help"])

    with pytest.raises(SystemExit) as exc:
        new_probe.main()

    assert exc.value.code == 0
    assert "Fetch Polymarket weather event odds" in capsys.readouterr().out
