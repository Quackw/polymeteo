from __future__ import annotations

from pathlib import Path

from scripts import script_split_review as review


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_top_level_symbols_include_constants_functions_and_calls(tmp_path: Path) -> None:
    write(
        tmp_path / "scripts" / "candidate.py",
        "\n".join(
            [
                "OUTPUT_JSON = 'out.json'",
                "def read_json(path):",
                "    return json.loads(path.read_text())",
                "def build_payload():",
                "    return read_json('x')",
                "class LocalThing:",
                "    pass",
            ]
        ),
    )

    _, _, tree = review.read_source(tmp_path, "scripts/candidate.py")
    symbols = {symbol.name: symbol for symbol in review.top_level_symbols(tree)}

    assert symbols["OUTPUT_JSON"].kind == "constant"
    assert symbols["read_json"].kind == "function"
    assert "loads" in symbols["read_json"].calls
    assert symbols["build_payload"].public is True
    assert symbols["LocalThing"].kind == "class"


def test_group_for_maps_weather_brain_style_owners() -> None:
    assert review.group_for(
        review.ScriptSymbol("OUTPUT_JSON", "constant", 1, 1, 1, True, ""),
        "scripts/weather_brain_source_reliability_drilldown_board.py",
    )[0] == "path_and_contract_constants"
    assert review.group_for(
        review.ScriptSymbol("read_json", "function", 1, 2, 2, True, ""),
        "scripts/weather_brain_source_reliability_drilldown_board.py",
    )[0] == "shared_io_and_parsing_helpers"
    assert review.group_for(
        review.ScriptSymbol("observed_source_split_detail", "function", 1, 100, 100, True, ""),
        "scripts/weather_brain_source_reliability_drilldown_board.py",
    )[0] == "source_split_evidence_journal"
    assert review.group_for(
        review.ScriptSymbol("nowcast_repair_detail", "function", 1, 100, 100, True, ""),
        "scripts/weather_brain_source_reliability_drilldown_board.py",
    )[0] == "repair_detail_classifiers"
    assert review.group_for(
        review.ScriptSymbol("build_payload", "function", 1, 100, 100, True, ""),
        "scripts/weather_brain_source_reliability_drilldown_board.py",
    )[0] == "payload_builder"


def test_build_split_review_groups_large_script(tmp_path: Path) -> None:
    write(
        tmp_path / "scripts" / "candidate.py",
        "\n".join(
            [
                "import json",
                "OUTPUT_JSON = 'out.json'",
                "def read_json(path):",
                "    return json.loads(path.read_text())",
                "def observed_source_split_detail(row):",
                *["    x = 1" for _ in range(review.LONG_SYMBOL_LINES)],
                "    return x",
                "def build_payload():",
                "    return {'ok': True}",
                "def write_outputs(payload):",
                "    return None",
            ]
        ),
    )

    payload = review.build_split_review(tmp_path, script_path="scripts/candidate.py")
    groups = {row["group"]: row for row in payload["groups"]}

    assert payload["read_only"] is True
    assert payload["summary"]["symbols"] == 5
    assert payload["summary"]["long_symbol_rows"] == 1
    assert "json" in payload["summary"]["imports"]
    assert groups["path_and_contract_constants"]["symbol_count"] == 1
    assert groups["source_split_evidence_journal"]["long_symbols"] == 1
    assert groups["payload_builder"]["symbol_count"] == 1
    assert groups["cli_and_output_orchestration"]["symbol_count"] == 1


def test_write_outputs_uses_script_slug(tmp_path: Path) -> None:
    payload = {
        "script_path": "scripts/candidate.py",
        "read_only": True,
        "loc": 10,
        "summary": {
            "symbols": 1,
            "public_symbols": 1,
            "groups": 1,
            "long_symbol_rows": 0,
            "by_phase": {"phase_3_manual_review": 1},
            "imports": [],
            "next_action": "review",
        },
        "groups": [
            {
                "group": "manual_review_residual",
                "target_path_hint": "scripts/boards/candidate_manual_review.py",
                "migration_phase": "phase_3_manual_review",
                "rationale": "review",
                "symbol_count": 1,
                "public_symbols": 1,
                "long_symbols": 0,
                "line_start": 1,
                "line_end": 2,
                "symbols": "unknown_helper",
            }
        ],
        "long_symbols": [],
    }

    review.write_outputs(payload, output_dir=tmp_path)

    assert (tmp_path / "script_split_review_scripts_candidate_py.json").exists()
    assert (tmp_path / "script_split_review_scripts_candidate_py.csv").exists()
    assert (tmp_path / "script_split_review_scripts_candidate_py.md").exists()
