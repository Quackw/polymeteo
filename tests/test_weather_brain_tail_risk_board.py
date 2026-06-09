import json
from pathlib import Path

from scripts import weather_brain_tail_risk_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def edge_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "edge_status": "study_only",
        "warning_flags": "far_above_observed_max;thin_tail_contract",
        "truth_finality": "confirmed",
        "yes_resolved": False,
        "edge_pct": 17.7,
        "local_date": "2026-05-28",
        "bucket_c": 24,
    }
    row.update(overrides)
    return row


def yes_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "yes_lr_state": "YES_BLOCKED",
        "flags": ["far_above_observed_max", "thin_tail_contract"],
        "caution": ["far_above_observed_max", "thin_tail_contract"],
    }
    row.update(overrides)
    return row


def herbie_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "danger_flags": ["far_above_observed_max"],
        "warning_flags": "far_above_observed_max",
        "severity": "high",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, edge_rows=None, yes_rows=None, herbie_rows=None) -> dict:
    edge_p = tmp_path / "edge.json"
    yes_p = tmp_path / "yes.json"
    herbie_p = tmp_path / "herbie.json"
    write_json(edge_p, {"rows": edge_rows or []})
    write_json(yes_p, {"rows": yes_rows or []})
    write_json(herbie_p, {"rows": herbie_rows or []})
    return board.build_payload(
        edge_scoreboard_json=edge_p,
        yes_ladder_json=yes_p,
        herbie_risk_json=herbie_p,
        generated_at_utc="2026-06-07T08:00:00+00:00",
    )


def by_icao(payload: dict, icao: str) -> dict:
    return next(row for row in payload["rows"] if row["icao"] == icao)


def test_confirmed_tail_city_stays_blocked(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        edge_rows=[
            edge_row(),
            edge_row(bucket_c=25, edge_pct=21.0, yes_resolved=False, warning_flags="far_above_observed_max"),
            edge_row(bucket_c=23, edge_pct=11.6, yes_resolved=True, warning_flags="thin_tail_contract"),
        ],
        yes_rows=[yes_row()],
        herbie_rows=[herbie_row()],
    )

    row = by_icao(payload, "LLBG")
    assert row["risk_state"] == "confirmed_tail_heavy_keep_blocked"
    assert row["dominant_tail_flag"] == "far_above_observed_max"
    assert row["repair_action"] == "tighten_observed_max_tail_gate"
    assert row["confirmed_tail_rows"] == 3
    assert row["confirmed_tail_misses"] == 2
    assert row["confirmed_tail_hits"] == 1
    assert row["yes_blocked_tail_rows"] == 1
    assert row["herbie_high_risk_rows"] == 1
    assert row["keep_blocked"] is True
    assert row["requires_better_confirmed_only_hit_rate"] is True


def test_provisional_tail_city_stays_study_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        edge_rows=[
            edge_row(
                icao="EDDM",
                city="Munich",
                truth_finality="provisional",
                warning_flags="against_strong_market_leader;far_above_observed_max;thin_tail_contract",
                yes_resolved=False,
            ),
            edge_row(
                icao="EDDM",
                city="Munich",
                truth_finality="provisional",
                bucket_c=26,
                edge_pct=16.8,
                warning_flags="against_strong_market_leader;far_above_observed_max;thin_tail_contract",
                yes_resolved=False,
            ),
            edge_row(
                icao="EDDM",
                city="Munich",
                truth_finality="pending",
                bucket_c=27,
                edge_pct=17.3,
                warning_flags="against_strong_market_leader;far_above_observed_max;thin_tail_contract",
                yes_resolved=False,
            ),
        ],
        yes_rows=[
            yes_row(
                icao="EDDM",
                city="Munich",
                flags=["against_strong_market_leader", "far_above_observed_max", "thin_tail_contract"],
                caution=["against_strong_market_leader", "far_above_observed_max", "thin_tail_contract"],
            )
        ],
        herbie_rows=[herbie_row(icao="EDDM", city="Munich", danger_flags=["far_above_observed_max"], warning_flags="far_above_observed_max", severity="medium")],
    )

    row = by_icao(payload, "EDDM")
    assert row["risk_state"] == "provisional_tail_risk_keep_study_only"
    assert row["dominant_tail_flag"] == "far_above_observed_max"
    assert row["repair_action"] == "tighten_observed_max_tail_gate"
    assert row["confirmed_tail_rows"] == 0
    assert row["provisional_tail_rows"] == 2
    assert row["pending_tail_rows"] == 1
    assert row["keep_blocked"] is False
    assert row["keep_study_only"] is True


def test_summary_lists_blocked_and_study_only_icaos(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        edge_rows=[
            edge_row(),
            edge_row(icao="EDDM", city="Munich", truth_finality="provisional", warning_flags="thin_tail_contract", yes_resolved=False),
        ],
        yes_rows=[
            yes_row(),
            yes_row(icao="EDDM", city="Munich", flags=["thin_tail_contract"], caution=["thin_tail_contract"]),
        ],
    )

    summary = payload["summary"]
    assert "LLBG" in summary["must_remain_blocked_icaos"]
    assert "EDDM" in summary["must_remain_blocked_icaos"]
    assert "LLBG" in summary["confirmed_tail_heavy_icaos"]
    assert "EDDM" in summary["study_only_tail_icaos"]
