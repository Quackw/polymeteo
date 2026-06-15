from __future__ import annotations

from pathlib import Path

from scripts import package_module_inventory as inventory


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_tracked_package_modules_filters_supported_packages(tmp_path: Path) -> None:
    tracked = [
        "forecast/project_weather.py",
        "market/project_market.py",
        "scripts/tool.py",
        "project_root.py",
        "legacy/project_old.py",
        "experiments/project_exp.py",
    ]

    assert inventory.tracked_package_modules(tmp_path, tracked_files=tracked) == [
        "experiments/project_exp.py",
        "forecast/project_weather.py",
        "legacy/project_old.py",
        "market/project_market.py",
    ]


def test_import_reference_map_captures_common_import_forms(tmp_path: Path) -> None:
    write(tmp_path / "consumer.py", "import forecast.project_weather\nfrom market import project_market\n")
    refs = inventory.import_reference_map(tmp_path, ["consumer.py"])

    assert refs["forecast.project_weather"] == {"consumer.py"}
    assert refs["market.project_market"] == {"consumer.py"}


def test_path_reference_map_captures_string_entrypoints(tmp_path: Path) -> None:
    write(tmp_path / "runner.py", "run_script('market/polymarket_scanner.py')\n")
    write(tmp_path / "market" / "polymarket_scanner.py", "def main():\n    return 0\n")

    refs = inventory.path_reference_map(
        tmp_path,
        ["runner.py", "market/polymarket_scanner.py"],
        ["market/polymarket_scanner.py"],
    )

    assert refs["market/polymarket_scanner.py"] == {"runner.py"}


def test_path_reference_map_deduplicates_repeated_path_mentions(tmp_path: Path) -> None:
    write(
        tmp_path / "notes.md",
        "market/polymarket_scanner.py and again market/polymarket_scanner.py\nlegacy/old.py",
    )
    write(tmp_path / "market" / "polymarket_scanner.py", "def main():\n    return 0\n")
    write(tmp_path / "legacy" / "old.py", "def main():\n    return 0\n")

    refs = inventory.path_reference_map(
        tmp_path,
        ["notes.md", "market/polymarket_scanner.py", "legacy/old.py"],
        ["market/polymarket_scanner.py", "legacy/old.py"],
    )

    assert refs["market/polymarket_scanner.py"] == {"notes.md"}
    assert refs["legacy/old.py"] == {"notes.md"}


def test_risk_flags_and_recommended_actions() -> None:
    large = inventory.risk_flags_for(
        path="forecast/big.py",
        layer="active_forecast",
        loc=900,
        import_reference_count=2,
    )
    legacy_orphan = inventory.risk_flags_for(
        path="legacy/old.py",
        layer="legacy_implementation",
        loc=20,
        import_reference_count=0,
    )
    experiment_orphan = inventory.risk_flags_for(
        path="experiments/old_probe.py",
        layer="experiment_implementation",
        loc=20,
        import_reference_count=0,
    )
    parked = inventory.risk_flags_for(
        path="legacy/parked.py",
        layer="legacy_implementation",
        loc=20,
        import_reference_count=0,
        arch_tag="parked",
    )
    package_marker = inventory.risk_flags_for(
        path="legacy/pkg/__init__.py",
        layer="legacy_implementation",
        loc=1,
        import_reference_count=0,
    )
    path_referenced = inventory.risk_flags_for(
        path="market/tool.py",
        layer="active_market",
        loc=20,
        import_reference_count=0,
        path_reference_count=1,
    )

    assert large == ["large_module"]
    assert inventory.recommended_action_for(large, "active_forecast") == "review_large_module"
    assert legacy_orphan == ["no_import_references", "legacy_archive_candidate_review"]
    assert inventory.recommended_action_for(legacy_orphan, "legacy_implementation") == "review_legacy_archive_or_delete"
    assert experiment_orphan == ["no_import_references", "experiment_archive_candidate_review"]
    assert (
        inventory.recommended_action_for(experiment_orphan, "experiment_implementation")
        == "review_experiment_archive_or_delete"
    )
    assert parked == ["parked_module", "no_import_references"]
    assert inventory.recommended_action_for(parked, "legacy_implementation") == "keep_parked_module"
    assert package_marker == []
    assert inventory.recommended_action_for(package_marker, "legacy_implementation") == "keep_with_wrapper_context"
    assert path_referenced == ["path_referenced_entrypoint", "no_import_references"]
    assert inventory.recommended_action_for(path_referenced, "active_market") == "keep_path_referenced_entrypoint"


def test_build_inventory_summarizes_modules_and_references(tmp_path: Path) -> None:
    write(tmp_path / "forecast" / "used.py", "def run():\n    return 1\n")
    write(tmp_path / "legacy" / "old.py", "class Old:\n    pass\n")
    write(
        tmp_path / "legacy" / "parked.py",
        "# ARCH_TAG: parked\n# ARCH_ROLE: frozen compatibility surface.\nclass Parked:\n    pass\n",
    )
    write(tmp_path / "market" / "scanner.py", "def main():\n    return 0\n")
    write(tmp_path / "consumer.py", "from forecast import used\nrun_script('market/scanner.py')\n")

    payload = inventory.build_inventory(
        tmp_path,
        tracked_files=[
            "forecast/used.py",
            "legacy/old.py",
            "legacy/parked.py",
            "market/scanner.py",
            "consumer.py",
        ],
    )
    rows = {row["path"]: row for row in payload["rows"]}

    assert payload["summary"]["modules"] == 4
    assert rows["forecast/used.py"]["import_reference_count"] == 1
    assert rows["forecast/used.py"]["recommended_action"] == "keep_active"
    assert rows["legacy/old.py"]["recommended_action"] == "review_legacy_archive_or_delete"
    assert rows["legacy/parked.py"]["arch_tag"] == "parked"
    assert rows["legacy/parked.py"]["arch_role"] == "frozen compatibility surface."
    assert rows["legacy/parked.py"]["recommended_action"] == "keep_parked_module"
    assert rows["market/scanner.py"]["path_reference_count"] == 1
    assert rows["market/scanner.py"]["direct_path_referrers"] == "consumer.py"
    assert rows["market/scanner.py"]["recommended_action"] == "keep_path_referenced_entrypoint"


def test_build_inventory_honors_documented_large_module_exception(tmp_path: Path) -> None:
    write(tmp_path / "config" / "package_module_review_exceptions.json", """{
  "schema_version": 1,
  "exceptions": [
    {
      "path": "trading/big_bot.py",
      "review_state": "accepted_keep",
      "owner": "trading-runtime",
      "reason": "documented keep",
      "evidence": ["tests/test_big_bot.py"]
    }
  ]
}
""")
    write(tmp_path / "trading" / "big_bot.py", "\n".join("x = 1" for _ in range(1700)))
    write(tmp_path / "consumer.py", "import trading.big_bot\n")

    payload = inventory.build_inventory(
        tmp_path,
        tracked_files=[
            "trading/big_bot.py",
            "consumer.py",
            "config/package_module_review_exceptions.json",
        ],
    )
    rows = {row["path"]: row for row in payload["rows"]}

    assert rows["trading/big_bot.py"]["recommended_action"] == inventory.DOCUMENTED_EXCEPTION_ACTION
    assert "documented_review_exception" in rows["trading/big_bot.py"]["risk_flags"]
    assert payload["summary"]["documented_review_exceptions"] == ["trading/big_bot.py"]
