import json
from pathlib import Path

from scripts import weather_brain_pre_flip_alert_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, brain=None, gap=None, heat=None, weather=None, profile=None, evidence=None, strategy=None, core_market=None) -> dict:
    brain_p = tmp_path / "brain.json"
    gap_p = tmp_path / "gap.json"
    heat_p = tmp_path / "heat.json"
    weather_p = tmp_path / "weather.json"
    profile_p = tmp_path / "profile.json"
    pre_p = tmp_path / "pre.json"
    matrix_p = tmp_path / "matrix.json"
    watch_p = tmp_path / "watch.json"
    core_market_p = tmp_path / "core_market.json"
    strategy_p = tmp_path / "strategy.json"
    write_json(brain_p, {"rows": brain or []})
    write_json(gap_p, {"rows": gap or []})
    write_json(heat_p, {"rows": heat or []})
    write_json(weather_p, {"rows": weather or []})
    write_json(profile_p, {"rows": profile or []})
    write_json(pre_p, {"rows": evidence or []})
    write_json(matrix_p, {"rows": []})
    write_json(watch_p, {"rows": []})
    write_json(
        core_market_p,
        {
            "rows": core_market
            if core_market is not None
            else [
                {
                    "icao": "KORD",
                    "local_date": "2026-06-04",
                    "bucket": 82,
                    "target": "next",
                    "market_yes_price": 0.42,
                    "market_no_price": 0.58,
                    "core_probability": 0.27,
                    "market_verdict": "market_watching_candidate",
                    "event_url": "https://polymarket.com/event/chicago-test",
                    "market_unit": "F",
                    "quote_timestamp_utc": "2026-06-04T12:00:00+00:00",
                }
            ]
        },
    )
    write_json(strategy_p, {"rows": strategy or []})
    return board.build_payload(
        brain_json=brain_p,
        gap_json=gap_p,
        heating_json=heat_p,
        weather_json=weather_p,
        profile_json=profile_p,
        pre_helicopter_json=pre_p,
        helicopter_matrix_json=matrix_p,
        watch_evidence_json=watch_p,
        core_market_json=core_market_p,
        strategy_alignment_json=strategy_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "KORD",
        "city": "Chicago",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_uncertain",
        "primary_bucket": 81,
        "runner_up_buckets": [
            {"bucket": 82, "probability": 0.27, "roles": ["next_threshold"], "support": ["heating_path_threshold"]},
            {"bucket": 80, "probability": 0.14, "roles": ["neighbor_noise"], "support": ["surface_shape"]},
        ],
        "confidence": 35,
    }
    row.update(overrides)
    return row
