from __future__ import annotations

import json
from pathlib import Path

from scripts import board_io


def test_read_json_returns_mapping_and_fallback(tmp_path: Path) -> None:
    valid = tmp_path / "valid.json"
    invalid = tmp_path / "invalid.json"
    valid.write_text(json.dumps({"rows": [{"icao": "NZWN"}]}), encoding="utf-8")
    invalid.write_text("{", encoding="utf-8")

    assert board_io.read_json(valid)["rows"][0]["icao"] == "NZWN"
    assert board_io.read_json(invalid) == {}
    assert board_io.read_json(tmp_path / "missing.json", default={"ok": True}) == {"ok": True}


def test_safe_float_rejects_bad_and_non_finite_values() -> None:
    assert board_io.safe_float("12.5") == 12.5
    assert board_io.safe_float("bad", default=1.0) == 1.0
    assert board_io.safe_float(float("nan"), default=None) is None


def test_write_outputs_writes_json_md_and_csv(tmp_path: Path) -> None:
    payload = {"summary": {"rows": 1}, "rows": [{"icao": "KDAL", "value": 2, "extra": "ignored"}]}
    output_json = tmp_path / "board.json"
    output_md = tmp_path / "board.md"
    output_csv = tmp_path / "board.csv"

    board_io.write_outputs(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        render_markdown=lambda item: f"# Rows {item['summary']['rows']}\n",
        csv_fieldnames=["icao", "value"],
    )

    assert json.loads(output_json.read_text(encoding="utf-8"))["rows"][0]["icao"] == "KDAL"
    assert output_md.read_text(encoding="utf-8") == "# Rows 1\n"
    assert output_csv.read_text(encoding="utf-8").splitlines() == ["icao,value", "KDAL,2"]
