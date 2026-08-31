from __future__ import annotations

from pathlib import Path

from scripts import package_module_api_review as review


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_top_level_symbols_marks_exports_and_clusters(tmp_path: Path) -> None:
    tree = review.parse_tree(
        _fixture(
            tmp_path,
            "\n".join(
                [
                    "CONSTANT = 1",
                    "__all__ = ['build_card']",
                    "def build_card():",
                    "    return 'x'",
                    "def _helper():",
                    "    return 'hidden'",
                    "class Thing:",
                    "    pass",
                ]
            )
        )
    )

    rows = {row.name: row for row in review.top_level_symbols(tree)}

    assert rows["CONSTANT"].kind == "constant"
    assert rows["CONSTANT"].cluster == "constant"
    assert rows["build_card"].public is True
    assert rows["build_card"].cluster == "build"
    assert rows["_helper"].public is False
    assert rows["_helper"].cluster == "private"
    assert rows["Thing"].kind == "class"


def test_build_api_review_summarizes_importers(tmp_path: Path) -> None:
    write(
        tmp_path / "legacy" / "module.py",
        "\n".join(
            [
                "OUTPUT_PATH = 'x'",
                "def build_one():",
                "    return 1",
                "def render_two():",
                "    return 'two'",
            ]
        ),
    )
    write(tmp_path / "consumer.py", "from legacy import module\n")

    payload = review.build_api_review(tmp_path, module_path="legacy/module.py")

    assert payload["summary"]["symbols"] == 3
    assert payload["summary"]["public_symbols"] == 2
    assert payload["summary"]["by_cluster"] == {"build": 1, "constant": 1, "render": 1}
    assert payload["summary"]["direct_importers"] == ["consumer.py"]


def test_write_outputs_uses_module_slug(tmp_path: Path) -> None:
    payload = {
        "module_path": "legacy/module.py",
        "generated_at_utc": "2026-06-10T00:00:00+00:00",
        "read_only": True,
        "summary": {
            "symbols": 1,
            "public_symbols": 1,
            "large_symbols": 0,
            "by_kind": {"function": 1},
            "by_cluster": {"build": 1},
            "direct_importers": [],
            "next_action": "review",
        },
        "symbols": [
            {
                "name": "build_one",
                "kind": "function",
                "line_start": 1,
                "line_end": 2,
                "size_lines": 2,
                "public": True,
                "cluster": "build",
            }
        ],
    }

    review.write_outputs(payload, output_dir=tmp_path)

    assert (tmp_path / "package_module_api_review_legacy_module.json").exists()
    assert (tmp_path / "package_module_api_review_legacy_module.csv").exists()
    assert (tmp_path / "package_module_api_review_legacy_module.md").exists()


def _fixture(directory: Path, text: str) -> Path:
    path = directory / "package_module_api_review_fixture.py"
    path.write_text(text, encoding="utf-8")
    return path
