from __future__ import annotations

from scripts import vps_health_board as board


def test_parse_meminfo_computes_memory_and_swap_usage() -> None:
    mem = board.parse_meminfo(
        "\n".join(
            [
                "MemTotal:        2048000 kB",
                "MemAvailable:   1024000 kB",
                "SwapTotal:       512000 kB",
                "SwapFree:        256000 kB",
            ]
        )
    )

    assert mem["mem_total_mib"] == 2000.0
    assert mem["mem_available_mib"] == 1000.0
    assert mem["mem_used_mib"] == 1000.0
    assert mem["swap_used_mib"] == 250.0


def test_threshold_classification_for_low_memory() -> None:
    assert board.classify_threshold(100, warn=350, critical=150, higher_bad=False) == "critical"
    assert board.classify_threshold(250, warn=350, critical=150, higher_bad=False) == "warning"
    assert board.classify_threshold(900, warn=350, critical=150, higher_bad=False) == "ok"


def test_threshold_classification_for_disk() -> None:
    assert board.classify_threshold(95, warn=80, critical=90) == "critical"
    assert board.classify_threshold(85, warn=80, critical=90) == "warning"
    assert board.classify_threshold(44, warn=80, critical=90) == "ok"
