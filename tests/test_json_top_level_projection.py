import json

from core.json_top_level_projection import read_top_level_projection


def test_projection_skips_large_nested_member_without_changing_selected(tmp_path):
    payload = {
        "opportunities": {"x": {"text": "brace } and quote \\\" stay data"}},
        "heating_epoch_store": {str(i): {"history": [i] * 100} for i in range(500)},
        "safety": {"paper_only": True},
        "count": 12,
    }
    path = tmp_path / "state.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert read_top_level_projection(path, ("opportunities", "safety")) == {
        "opportunities": payload["opportunities"],
        "safety": payload["safety"],
    }


def test_projection_handles_selected_primitives_and_arrays(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(
        '{"skip":null,"flag":true,"items":[1,{"x":"[}]"}],"tail":"ok"}',
        encoding="utf-8",
    )

    assert read_top_level_projection(path, ("flag", "items", "tail")) == {
        "flag": True,
        "items": [1, {"x": "[}]"}],
        "tail": "ok",
    }
