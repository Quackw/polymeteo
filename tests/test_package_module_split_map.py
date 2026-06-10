from __future__ import annotations

from pathlib import Path

from scripts import package_module_split_map as split_map


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_owner_for_maps_known_paris_dual_groups() -> None:
    assert split_map.owner_for({"name": "write_paris_dual_readiness_outputs"})[0] == "orchestration_outputs"
    assert split_map.owner_for({"name": "PARIS_TMAX_DAILY_SERIES_PATH"})[0] == "path_contract_constants"
    assert split_map.owner_for({"name": "build_tmax_settlement_router"})[0] == "tmax_settlement_and_bucket_router"
    assert split_map.owner_for({"name": "render_dual_readiness_passport"})[0] == "report_renderers"
    assert split_map.owner_for({"name": "render_tmax_bucket_mapping"})[0] == "report_renderers"
    assert split_map.owner_for({"name": "build_readiness_matrix"})[0] == "readiness_matrix_and_passport"
    assert split_map.owner_for({"name": "tmin_model_metrics"})[0] == "tmin_archive_and_calibration"
    assert split_map.owner_for({"name": "unknown_helper"})[0] == "manual_review_residual"


def test_build_split_map_groups_symbols(tmp_path: Path) -> None:
    write(
        tmp_path / "legacy" / "candidate.py",
        "\n".join(
            [
                "PARIS_TMAX_DAILY_SERIES_PATH = 'x'",
                "def write_paris_dual_readiness_outputs():",
                "    return None",
                "def build_tmax_settlement_router():",
                "    return []",
                "def render_dual_readiness_passport():",
                "    return ''",
                "def build_readiness_matrix():",
                "    return []",
                "def unknown_helper():",
                "    return True",
            ]
        ),
    )

    payload = split_map.build_split_map("legacy/candidate.py", root=tmp_path)
    groups = {row["group"]: row for row in payload["groups"]}

    assert payload["summary"]["symbols"] == 6
    assert groups["path_contract_constants"]["symbol_count"] == 1
    assert groups["orchestration_outputs"]["symbol_count"] == 1
    assert groups["tmax_settlement_and_bucket_router"]["symbol_count"] == 1
    assert groups["report_renderers"]["symbol_count"] == 1
    assert groups["readiness_matrix_and_passport"]["symbol_count"] == 1
    assert groups["manual_review_residual"]["symbol_count"] == 1


def test_write_outputs_uses_split_map_slug(tmp_path: Path) -> None:
    payload = {
        "module_path": "legacy/candidate.py",
        "read_only": True,
        "summary": {
            "groups": 1,
            "symbols": 1,
            "public_symbols": 1,
            "by_phase": {"phase_3_manual_review": 1},
            "next_action": "review",
        },
        "groups": [
            {
                "group": "manual_review_residual",
                "target_path": "legacy/candidate/manual_review.py",
                "migration_phase": "phase_3_manual_review",
                "rationale": "review",
                "symbol_count": 1,
                "public_symbols": 1,
                "line_start": 1,
                "line_end": 2,
                "symbols": "unknown_helper",
            }
        ],
    }

    split_map.write_outputs(payload, output_dir=tmp_path)

    assert (tmp_path / "package_module_split_map_legacy_candidate.json").exists()
    assert (tmp_path / "package_module_split_map_legacy_candidate.csv").exists()
    assert (tmp_path / "package_module_split_map_legacy_candidate.md").exists()
