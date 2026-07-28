from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
    truth_row,
)

def test_bucket_hold_watch_does_not_open_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["base_paper_permission"] == "paper_observation_candidate"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_watch"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_bucket_hold_late_timing_stays_blocked_in_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="late_hold",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_observation_candidate"
    assert row["base_paper_permission"] == "paper_observation_candidate"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_strong"
    assert row["paper_timing_label"] == "late_hold"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_city_quarantine_overrides_supported_permission(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=31,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["policy_overrides"]["city_quarantine:HKO"] == 1


def test_city_quarantine_takes_precedence_over_strategy_shadow_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EDDM",
                city="Munich",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:EDDM"


def test_city_quarantine_still_applies_to_bucket_hold_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=32,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="HKO",
                primary_bucket=32,
                candidate_next_bucket=32,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"


def test_truth_lookup_prefers_matching_local_date_before_latest_icao_snapshot(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-04", truth_bucket=82, detected_at_utc="2026-06-05T00:00:00+00:00"),
            truth_row(local_date="2026-06-05", truth_bucket=83, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] == 82
    assert row["paper_outcome"] == "paper_win"


def test_truth_lookup_does_not_close_with_other_local_date(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-05", truth_bucket=82, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None


def test_preflip_lookup_prefers_matching_local_date_before_city_fallback(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                local_date="2026-06-04",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            ),
            preflip_row(
                icao="LTFM",
                local_date="2026-06-05",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["market_already_moved"]},
            ),
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_permission"] == "paper_sim_weather_supported"


def test_lineage_classifies_non_trade_missing_strategy_bucket_as_diagnostic() -> None:
    summary = sim.lineage_summary(
        [
            {
                "icao": "EDDM",
                "local_date": "2026-06-10",
                "strategy": "thermal_observation",
                "side": "WAIT",
                "strategy_bucket": None,
                "paper_case_history_key": "EDDM|2026-06-10|thermal_observation|WAIT|",
                "preflip_bucket_used_source": "primary_fallback",
                "preflip_bucket_link_status": "missing_strategy_bucket",
                "candidate_bucket_source": "primary_fallback",
                "truth_source": None,
            },
            {
                "icao": "KBKF",
                "local_date": "2026-06-10",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": None,
                "paper_case_history_key": "KBKF|2026-06-10|printed_bucket_market_lag_v2|YES|",
                "preflip_bucket_used_source": "runner_next",
                "preflip_bucket_link_status": "candidate_aligned",
                "candidate_bucket_source": "runner_next",
                "truth_source": None,
            },
        ],
        run_today=date(2026, 6, 10),
    )

    assert summary["missing_strategy_bucket_by_class"] == {
        "strategy_bucket_missing_non_trade_diagnostic": 1,
        "strategy_bucket_missing_trade_gap": 1,
    }
    assert summary["joinable_rows"] == 1
    assert summary["unjoinable_rows"] == 1


def test_strategy_bucket_for_diagnostic_recovers_trade_bucket_from_preflip_link() -> None:
    bucket, source = sim.strategy_bucket_for_diagnostic(
        {"strategy_bucket": None},
        side="YES",
        preflip_link={
            "preflip_bucket_used_for_link": 90,
            "preflip_bucket_link_status": "candidate_aligned",
        },
    )

    assert bucket == 90
    assert source == "recovered_from_preflip:candidate_aligned"
