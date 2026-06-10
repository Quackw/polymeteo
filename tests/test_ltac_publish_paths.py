from __future__ import annotations

from datetime import datetime

from scripts import ltac_publish_paths as paths


def test_path_status_splits_present_and_missing_relative_paths(tmp_path) -> None:
    (tmp_path / "data" / "live").mkdir(parents=True)
    (tmp_path / "data" / "live" / "latest_forecast_input.json").write_text("{}", encoding="utf-8")

    present, missing = paths.path_status(
        [
            "data/live/latest_forecast_input.json",
            "data/live/current_day_features.csv",
        ],
        root=tmp_path,
    )

    assert present == ["data/live/latest_forecast_input.json"]
    assert missing == ["data/live/current_day_features.csv"]


def test_publish_path_helpers_use_stable_ltac_contract_names() -> None:
    local_dt = datetime(2026, 6, 10, 15, 30)

    assert paths.direct_today_result_path(local_dt).name == "ltac_today_nowcast_2026-06-10.json"
    assert paths.checkpoint_artifact_path(14).name == "ltac_model_14.pkl"


def test_file_sha256_returns_none_for_missing_and_hash_for_file(tmp_path) -> None:
    target = tmp_path / "payload.txt"
    target.write_text("ltac\n", encoding="utf-8")

    assert paths.file_sha256(tmp_path / "missing.txt") is None
    assert paths.file_sha256(target) == "762e356357f2c939a69e004ceeb15cd199ea056f7f697096c0f029bd68e8874d"
