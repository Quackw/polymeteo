from __future__ import annotations

import sys

import pytest

from work import check_weather_active_code_syntax


def run_check(monkeypatch: pytest.MonkeyPatch, root) -> None:
    monkeypatch.setattr(sys, "argv", ["check", "--root", str(root)])
    check_weather_active_code_syntax.main()


def test_appledouble_python_sidecar_is_not_treated_as_source(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "valid.py").write_text("value = 1\n", encoding="utf-8")
    (work / "._valid.py").write_bytes(b"\x00\x05\x16\x07\xa3")

    run_check(monkeypatch, tmp_path)

    assert "Active code syntax check ok: 1 files" in capsys.readouterr().out


def test_real_python_file_with_invalid_encoding_still_fails_closed(
    tmp_path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "bad.py").write_bytes(b"value = '\xa3'\n")

    with pytest.raises(SystemExit, match="invalid UTF-8"):
        run_check(monkeypatch, tmp_path)
