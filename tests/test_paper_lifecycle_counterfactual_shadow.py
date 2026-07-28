from __future__ import annotations

import json

import pytest

from scripts.paper_lifecycle_counterfactual_shadow import run


COHORT = "prospective:degree-transition:2026-07-24"


def write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def leg(token):
    return {
        "token_id": token,
        "side": "YES",
        "ask": 0.25,
        "ask_depth_usd": 10,
        "fee_usd": 0.01,
        "levels_complete": True,
        "book_hash": f"book-{token}",
    }


def test_wires_one_isolated_prospective_cohort_without_money_claim(tmp_path):
    commands = tmp_path / "commands.jsonl"
    write_jsonl(
        commands,
        [
            {
                "cohort_id": COHORT,
                "sample_kind": "prospective",
                "event": "open",
                "at_utc": "2026-07-24T10:00:00Z",
                "signal_id": "actual",
                "city": "UUWW",
                "local_date": "2026-07-24",
                "allocation_usd": 1,
                "legs": [leg("yes22")],
            },
            {
                "cohort_id": COHORT,
                "sample_kind": "prospective",
                "event": "close_official",
                "at_utc": "2026-07-24T23:00:00Z",
                "city": "UUWW",
                "local_date": "2026-07-24",
                "settlements": {"yes22": 1},
                "official_result_confirmed": True,
                "local_day_finished": True,
            },
        ],
    )
    counterfactual = tmp_path / "counterfactual.jsonl"
    write_jsonl(
        counterfactual,
        [
            {
                "cohort_id": COHORT,
                "sample_kind": "prospective",
                "signal_id": "actual",
                "exposure_episode_id": "UUWW|2026-07-24|1",
                "actual_selected": True,
                "executable": True,
                "normalized_pnl_usd": 2.99,
            },
            {
                "cohort_id": COHORT,
                "sample_kind": "prospective",
                "signal_id": "alternative",
                "exposure_episode_id": "UUWW|2026-07-24|1",
                "actual_selected": False,
                "executable": True,
                "normalized_pnl_usd": -1.0,
            },
        ],
    )
    report = run(
        lifecycle_commands=commands,
        counterfactual_rows=counterfactual,
        output=tmp_path / "report.json",
        cohort_id=COHORT,
        sample_kind="prospective",
    )
    assert report["financial_claims_ready"] is False
    assert report["sample_kind"] == "prospective"
    assert report["lifecycle"]["active_positions"] == []
    assert report["lifecycle"]["events"][-1]["event"] == "position_closed_official"
    assert report["grouped_counterfactual"]["episodes_scored"] == 1
    assert report["grouped_counterfactual"]["missed_usd"] == 0
    assert report["safety"]["orders_sent"] is False


@pytest.mark.parametrize(
    ("bad_field", "bad_value", "message"),
    [
        ("cohort_id", "historical:other", "mixed or missing cohort_id"),
        (
            "sample_kind",
            "historical",
            "historical and prospective rows must not be mixed",
        ),
    ],
)
def test_rejects_mixed_cohort_or_sample_kind(
    tmp_path, bad_field, bad_value, message
):
    commands = tmp_path / "commands.jsonl"
    command = {
        "cohort_id": COHORT,
        "sample_kind": "prospective",
        "event": "open",
        "at_utc": "2026-07-24T10:00:00Z",
        "signal_id": "actual",
        "city": "UUWW",
        "local_date": "2026-07-24",
        "allocation_usd": 0,
        "legs": [leg("yes22")],
    }
    command[bad_field] = bad_value
    write_jsonl(commands, [command])
    counterfactual = tmp_path / "counterfactual.jsonl"
    write_jsonl(counterfactual, [])
    with pytest.raises(ValueError, match=message):
        run(
            lifecycle_commands=commands,
            counterfactual_rows=counterfactual,
            output=tmp_path / "report.json",
            cohort_id=COHORT,
            sample_kind="prospective",
        )
