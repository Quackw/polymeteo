from __future__ import annotations

import json

from core.strategy_row_normalization import (
    normalize_bucket_c,
    normalize_local_date,
    normalize_timestamp_utc,
    normalized_contract_key,
)
from forecast.today_strategy_desk import desk_context_for
from trading.project_micro_live_entries import parse_micro_entry_text
from scripts.polymeteo_2_0_anti_bad_yes_performance import confidence
from scripts.polymeteo_2_0_daily_shortlist import build_rows as build_daily_shortlist_rows
from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
from scripts.polymeteo_2_0_herbie_bias_matrix import classify_bias
from scripts.polymeteo_2_0_micro_live_replay import (
    close_entry_rows as close_micro_live_rows,
    summarize as summarize_micro_live_rows,
    trade_pnl,
)
from scripts.polymeteo_2_0_no_avoid_closeout import (
    build_quality_summary as build_no_avoid_closeout_quality_summary,
    build_closeout_rows,
    closeout_index,
    summarize,
)
from scripts.polymeteo_2_0_no_avoid_replay import enrich_rows
from scripts.polymeteo_2_0_no_case_studies import build_case_studies
from scripts.polymeteo_2_0_no_avoid_regime_repetition import (
    build_rows as build_no_avoid_regime_rows,
    summarize as summarize_no_avoid_regime_rows,
)
from scripts.polymeteo_2_0_historical_no_avoid_miner import (
    attach_t_window_context as attach_historical_no_avoid_t_window,
    mine_snapshot_candidates,
    select_best_candidates,
)
from scripts.polymeteo_2_0_historical_no_avoid_validation import (
    apply_context_rules,
    build_rulebook as build_historical_no_avoid_rulebook,
    split_rows_by_date as split_historical_no_avoid_rows_by_date,
    summarize_validation as summarize_historical_no_avoid_validation,
)
from scripts.polymeteo_2_0_no_avoid_candidate_history import merge_history
from scripts.polymeteo_2_0_no_strategy_replay import no_profit, replay_rows, t_window_index
from scripts.polymeteo_2_0_strategy_risk_consistency import build_checks
from scripts.polymeteo_2_0_strategy_risk_nightly import Step, run_strategy_risk_nightly
from scripts.polymeteo_2_0_today_desk_replay import close_replay_rows, merge_history as merge_today_desk_history, normalize_today_rows
from scripts.polymeteo_2_0_today_strategy_desk import build_rows as build_today_desk_rows


def test_anti_bad_yes_confidence() -> None:
    assert confidence(saved=4, wrong=0, total=4) == "high"
    assert confidence(saved=2, wrong=1, total=3) == "medium"
    assert confidence(saved=0, wrong=2, total=2) == "low"
    assert confidence(saved=1, wrong=0, total=6) == "medium"


def test_herbie_bias_classification() -> None:
    assert classify_bias(6, -1.5, 2.0) == ("under", "use_with_bias_correction")
    assert classify_bias(2, -1.5, 2.0) == ("unstable", "reference_only")
    assert classify_bias(8, 0.2, 1.0) == ("ok", "full")


def test_no_case_study_explains_closed_no_win() -> None:
    rows = build_case_studies(
        closeout_rows=[
            {
                "action": "NO_candidate_shadow",
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "closeout_available": True,
                "no_outcome": "NO_win_real",
                "short_reason": "рынок переоценил YES",
                "market_probability": 0.37,
                "no_price": 0.63,
                "edge_pct": -20,
                "weather_fact_max_c": 15.2,
                "weather_fact_bucket_c": 15,
                "settlement_yes": False,
            }
        ],
        replay_rows=[
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "entry_no_price": 0.63,
                "pnl_per_100": 58.73,
                "window_type": "T_minus_6h",
                "regime": "boundary_or_source_trap",
            }
        ],
        bias_rows=[
            {
                "icao": "LEMD",
                "trust_use": "use_with_bias_correction",
                "bias_label": "under",
            }
        ],
    )

    assert rows[0]["final_outcome"] == "NO_win_real"
    assert "правильной стороной" in rows[0]["lesson"]
    assert rows[0]["replay"]["pnl_per_100"] == 58.73


def test_candidate_history_is_append_only_and_updates_seen_count() -> None:
    rows, stats = merge_history(
        [],
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "action": "NO_candidate_shadow",
                "market_probability": 0.37,
            }
        ],
        seen_at_utc="2026-05-10T00:00:00+00:00",
    )
    assert stats["inserted"] == 1
    assert rows[0]["seen_count"] == 1

    rows, stats = merge_history(
        rows,
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 16,
                "action": "NO_candidate_shadow",
                "market_probability": 0.41,
            },
            {
                "icao": "LEMD",
                "local_date": "2026-05-09",
                "bucket_c": 15,
                "action": "NO_candidate_shadow",
                "market_probability": 0.19,
            },
        ],
        seen_at_utc="2026-05-10T01:00:00+00:00",
    )
    assert stats["updated"] == 1
    assert stats["inserted"] == 1
    assert len(rows) == 2
    updated = [row for row in rows if row["bucket_c"] == 16][0]
    assert updated["seen_count"] == 2
    assert updated["market_probability"] == 0.41


def test_no_avoid_replay_uses_closeout_settlement() -> None:
    rows = enrich_rows(
        [
            {
                "action": "NO_candidate_shadow",
                "icao": "LEMD",
                "local_date": "2026-05-10",
                "bucket_c": 19,
                "no_price": 0.58,
                "closeout_available": True,
                "settlement_yes": False,
                "truth_finality": "pending",
            }
        ]
    )

    assert rows[0]["confirmed_final"] is True
    assert rows[0]["yes_resolved"] is False
    assert rows[0]["no_won"] is True
    assert rows[0]["no_pnl_usd_per_100"] == 72.41


def test_no_avoid_replay_respects_closeout_pending_over_snapshot_confirmed() -> None:
    rows = enrich_rows(
        [
            {
                "action": "avoid_yes",
                "icao": "LLBG",
                "local_date": "2026-05-11",
                "bucket_c": 29,
                "closeout_available": False,
                "settlement_yes": None,
                "truth_finality": "confirmed",
                "yes_resolved": False,
                "avoid_effect": "pending",
            }
        ]
    )

    assert rows[0]["confirmed_final"] is False
    assert rows[0]["yes_resolved"] is None
    assert rows[0]["no_won"] is None


def test_closeout_coverage_excludes_not_due_contracts() -> None:
    summary = summarize(
        [
            {
                "icao": "LEMD",
                "local_date": "2026-05-10",
                "bucket_c": 19,
                "action": "NO_candidate_shadow",
                "closeout_available": True,
            },
            {
                "icao": "RJTT",
                "local_date": "2026-05-11",
                "bucket_c": 24,
                "action": "NO_candidate_shadow",
                "closeout_available": False,
            },
        ],
        reference_date="2026-05-11",
    )

    assert summary["closeout_coverage"] == 0.5
    assert summary["eligible_closeout_coverage"] == 1.0
    assert summary["eligible_unique_contracts"] == 1
    assert summary["not_due_unique_contracts"] == 1
    assert summary["missing_eligible_unique_contracts"] == 0


def test_strategy_risk_nightly_continues_after_step_failure(tmp_path) -> None:
    def ok_step() -> dict:
        return {"summary": {"rows": 2}}

    def bad_step() -> dict:
        raise RuntimeError("temporary blocker")

    payload = run_strategy_risk_nightly(
        steps=[
            Step("ok_first", ok_step),
            Step("blocked_middle", bad_step),
            Step("ok_last", ok_step),
        ],
        output_json=tmp_path / "nightly.json",
        output_md=tmp_path / "nightly.md",
        continue_on_error=True,
    )

    assert payload["summary"]["status"] == "partial"
    assert payload["summary"]["ok"] == 2
    assert payload["summary"]["errors"] == 1
    assert payload["summary"]["failed_steps"] == ["blocked_middle"]
    assert [row["step"] for row in payload["steps"]] == ["ok_first", "blocked_middle", "ok_last"]
    assert (tmp_path / "nightly.json").exists()
    assert "temporary blocker" in (tmp_path / "nightly.md").read_text(encoding="utf-8")


def test_strategy_risk_consistency_detects_cross_report_mismatch() -> None:
    ok = build_checks(
        closeout={
            "summary": {
                "by_avoid_effect": {"saved": 3, "wrong": 1, "neutral": 2},
                "by_no_outcome": {"NO_win_real": 4, "NO_lose": 0},
            }
        },
        replay={"summary": {"avoid_branch": {"saved_yes_losses": 3, "missed_yes_winners": 1, "neutral": 2}}},
        anti_bad_yes={"summary": {"saved": 3, "wrong": 1, "neutral": 2}},
        no_replay={"summary": {"by_outcome": {"NO_win_real": 4, "NO_lose": 0}}},
    )
    assert ok["status"] == "ok"

    mismatch = build_checks(
        closeout={
            "summary": {
                "by_avoid_effect": {"saved": 4, "wrong": 1, "neutral": 2},
                "by_no_outcome": {"NO_win_real": 4, "NO_lose": 0},
            }
        },
        replay={"summary": {"avoid_branch": {"saved_yes_losses": 3, "missed_yes_winners": 1, "neutral": 2}}},
        anti_bad_yes={"summary": {"saved": 3, "wrong": 1, "neutral": 2}},
        no_replay={"summary": {"by_outcome": {"NO_win_real": 4, "NO_lose": 0}}},
    )
    assert mismatch["status"] == "mismatch"
    assert mismatch["failed_count"] == 1
    assert mismatch["failed_checks"][0]["check"] == "avoid_saved_closeout_vs_anti_bad_yes"


def test_today_strategy_desk_prioritizes_pending_no_candidates() -> None:
    rows = build_today_desk_rows(
        cases=[
            {
                "status": "closed",
                "final_outcome": "NO_win_real",
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-10",
                "bucket_c": 20,
            },
            {
                "status": "pending",
                "final_outcome": "pending",
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-11",
                "bucket_c": 27,
                "what_market_said": {
                    "yes_probability": 0.33,
                    "no_price": 0.67,
                    "edge_pct": -29.7,
                },
                "model_context": {"model_disagreement_status": "soft_disagreement"},
                "why_model_no": "рынок держит верхний бакет без подтверждения",
            },
        ],
        radar_rows=[
            {
                "icao": "ZSPD",
                "city_status": "search_no",
                "trust_level": "medium",
                "no_wins": 1,
                "no_losses": 0,
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["icao"] == "ZSPD"
    assert rows[0]["priority"] == "high"
    assert rows[0]["desk_action"] == "NO review first"
    assert rows[0]["battle_side"] == "NO"


def test_today_strategy_desk_builds_no_micro_probe_from_dry_run() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "city_status": "wait",
                "trust_level": "medium",
            }
        ],
        dry_run_rows=[
            {
                "city": "Amsterdam",
                "confidence": 70,
                "contract_label": "13",
                "edge_pct": -0.32,
                "icao": "EHAM",
                "market_prob": 0.59,
                "odds_status": "live_quotes",
                "our_prob": 0.27,
                "preview_blocking_gates": "policy_missing",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["icao"] == "EHAM"
    assert rows[0]["battle_side"] == "NO"
    assert rows[0]["desk_action"] == "NO micro-probe"
    assert rows[0]["no_price"] == 0.41
    assert rows[0]["priority"] == "high"


def test_today_strategy_desk_blocks_probe_on_stale_source_gate() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[],
        dry_run_rows=[
            {
                "city": "Amsterdam",
                "confidence": 80,
                "contract_label": "13",
                "edge_pct": -0.32,
                "icao": "EHAM",
                "market_prob": 0.59,
                "odds_status": "live_quotes",
                "our_prob": 0.27,
                "preview_blocking_gates": "freshness_gate",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert rows == []


def test_today_strategy_desk_builds_yes_lr_micro_probe_from_dry_run() -> None:
    rows = build_today_desk_rows(
        cases=[],
        radar_rows=[],
        dry_run_rows=[
            {
                "city": "Warsaw",
                "confidence": 60,
                "contract_label": "20",
                "edge_pct": 0.2914,
                "icao": "EPWA",
                "market_prob": 0.0215,
                "odds_status": "live_quotes",
                "our_prob": 0.313,
                "preview_blocking_gates": "policy_missing",
                "resolution_guard_blocked": False,
                "source_quality_grade": "B",
                "target_local_date": "2026-05-14",
                "temperature_truth_status": "proxy_only_open_day",
                "timestamp_utc": "2026-05-14T12:00:00Z",
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["battle_side"] == "YES"
    assert rows[0]["desk_action"] == "YES LR micro-probe"
    assert rows[0]["strategy_code"] == "YES_LR"
    assert rows[0]["yes_lr_state"] == "YES_HOT"
    assert rows[0]["priority"] == "high"


def test_daily_shortlist_run_writes_outputs(tmp_path) -> None:
    empty_payload = {"rows": []}
    input_paths = {
        "today_desk_json": tmp_path / "desk.json",
        "city_radar_json": tmp_path / "radar.json",
        "validation_json": tmp_path / "validation.json",
        "anti_bad_yes_json": tmp_path / "anti_bad_yes.json",
        "yes_lr_json": tmp_path / "yes_lr.json",
        "all_city_no_probe_json": tmp_path / "all_city_no_probe.json",
        "edge_radar_regime_json": tmp_path / "edge_regime.json",
        "edge_radar_watchlist_json": tmp_path / "edge_watchlist.json",
        "thermal_core_candidates_json": tmp_path / "thermal_candidates.json",
        "thermal_core_live_review_json": tmp_path / "thermal_review.json",
        "thermal_core_live_corridor_json": tmp_path / "thermal_corridor.json",
    }
    for path in input_paths.values():
        path.write_text(json.dumps(empty_payload), encoding="utf-8")
    output_json = tmp_path / "out" / "daily_shortlist.json"
    output_md = tmp_path / "out" / "daily_shortlist.md"

    payload = run_daily_shortlist(
        **input_paths,
        feature_log_jsonl=tmp_path / "feature_log.jsonl",
        day_state_json=tmp_path / "day_state.json",
        output_json=output_json,
        output_md=output_md,
    )

    assert payload["summary"]["rows"] == 0
    assert json.loads(output_json.read_text(encoding="utf-8"))["mode"] == "shadow_only"
    assert "# Polymeteo 2.0 Daily Shortlist" in output_md.read_text(encoding="utf-8")


def test_today_strategy_desk_context_reads_best_bucket(tmp_path) -> None:
    desk_json = tmp_path / "desk.json"
    desk_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZSPD",
                        "local_date": "2026-05-11",
                        "bucket_c": 27,
                        "battle_side": "NO",
                        "battle_label": "NO",
                        "priority": "high",
                        "desk_action": "NO review first",
                        "priority_score": 36.7,
                        "yes_probability": 0.33,
                        "no_price": 0.67,
                        "edge_pct": -29.7,
                        "watch_instruction": "edge -29.7pp против YES",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    context = desk_context_for("ZSPD", "2026-05-11", target_bucket=27, desk_json=desk_json)

    assert context is not None
    assert context["available"] is True
    assert context["battle_side"] == "NO"
    assert context["bucket_c"] == 27
    assert context["priority"] == "high"


def test_today_desk_replay_closes_no_and_calculates_pnl() -> None:
    today_rows = normalize_today_rows(
        [
            {
                "icao": "LEMD",
                "city": "Madrid",
                "local_date": "2026-05-09",
                "bucket_c": 20,
                "battle_side": "NO",
                "battle_label": "NO",
                "priority": "high",
                "yes_probability": 0.35,
                "no_price": 0.65,
                "edge_pct": -20.0,
            }
        ],
        seen_at_utc="2026-05-09T12:00:00+00:00",
    )
    history, stats = merge_today_desk_history([], today_rows)

    rows = close_replay_rows(
        history,
        closeouts=closeout_index(
            [
                {
                    "icao": "LEMD",
                    "date_local": "2026-05-09",
                    "day_max": 19.1,
                    "has_day_max": True,
                    "audit_status": "finalized",
                    "timestamp_utc": "2026-05-09T22:00:00+00:00",
                }
            ]
        ),
        reference_date="2026-05-11",
    )

    assert stats["inserted"] == 1
    assert rows[0]["settlement_yes"] is False
    assert rows[0]["desk_no_outcome"] == "NO_win_real"
    assert rows[0]["pnl_per_100"] == 53.85


def test_today_desk_replay_keeps_current_day_pending() -> None:
    today_rows = normalize_today_rows(
        [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "local_date": "2026-05-11",
                "bucket_c": 27,
                "battle_side": "NO",
                "priority": "high",
                "no_price": 0.67,
                "edge_pct": -30.0,
            }
        ],
        seen_at_utc="2026-05-11T08:00:00+00:00",
    )

    rows = close_replay_rows(today_rows, closeouts={}, reference_date="2026-05-11")

    assert rows[0]["settlement_yes"] is None
    assert rows[0]["desk_no_outcome"] == "pending"
    assert rows[0]["pnl_per_100"] is None


def test_micro_entry_command_parser_accepts_price_styles() -> None:
    parsed, error = parse_micro_entry_text("/entry ZSPD 19 NO 94c 2 2026-05-08")

    assert error is None
    assert parsed["city_token"] == "ZSPD"
    assert parsed["bucket_c"] == 19.0
    assert parsed["side"] == "NO"
    assert parsed["price"] == 0.94
    assert parsed["stake_usd"] == 2.0
    assert parsed["local_date"] == "2026-05-08"


def test_micro_live_replay_scores_yes_and_no_entries() -> None:
    closeouts = closeout_index(
        [
            {
                "icao": "ZSPD",
                "date_local": "2026-05-08",
                "day_max": 19.2,
                "has_day_max": True,
                "audit_status": "finalized",
                "timestamp_utc": "2026-05-08T22:00:00+00:00",
            }
        ]
    )
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-08T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 19,
                "side": "YES",
                "price": 0.5,
                "stake_usd": 2,
            },
            {
                "timestamp_utc": "2026-05-08T08:10:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
            },
        ],
        closeouts=closeouts,
        reference_date="2026-05-11",
    )
    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")

    assert rows[0]["micro_outcome"] == "YES_win"
    assert rows[0]["pnl_usd"] == 2.0
    assert rows[1]["micro_outcome"] == "NO_win"
    assert rows[1]["pnl_usd"] == 1.08
    assert summary["closed"] == 2
    assert summary["total_pnl_usd"] == 3.08
    assert summary["open_entries"] == []
    assert len(summary["recent_closed_entries"]) == 2
    assert summary["recent_closed_entries"][0]["micro_outcome"] == "YES_win"


def test_micro_live_replay_keeps_current_day_pending() -> None:
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-11T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-11",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
            }
        ],
        closeouts={},
        reference_date="2026-05-11",
    )

    assert rows[0]["micro_outcome"] == "pending"
    assert rows[0]["pnl_usd"] is None
    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")
    assert summary["pending"] == 1
    assert summary["open_entries"][0]["status"] == "pending"
    assert trade_pnl("NO", 0.65, 2, False) == 1.08


def test_micro_live_replay_splits_real_live_pnl() -> None:
    closeouts = closeout_index(
        [
            {
                "icao": "ZSPD",
                "date_local": "2026-05-08",
                "day_max": 19.2,
                "has_day_max": True,
                "audit_status": "finalized",
            }
        ]
    )
    rows = close_micro_live_rows(
        [
            {
                "timestamp_utc": "2026-05-08T08:00:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 19,
                "side": "NO",
                "price": 0.5,
                "stake_usd": 2,
                "real_polymarket_order_sent": True,
                "polymarket_order_status": "filled",
                "execution_status": "live_submitted",
            },
            {
                "timestamp_utc": "2026-05-08T08:10:00+00:00",
                "icao": "ZSPD",
                "local_date": "2026-05-08",
                "bucket_c": 20,
                "side": "NO",
                "price": 0.65,
                "stake_usd": 2,
                "paper_execution": True,
                "real_polymarket_order_sent": False,
            },
        ],
        closeouts=closeouts,
        reference_date="2026-05-11",
    )

    summary = summarize_micro_live_rows(rows, reference_date="2026-05-11")

    assert summary["closed"] == 2
    assert summary["real_live"]["entries"] == 1
    assert summary["real_live"]["closed"] == 1
    assert summary["real_live"]["filled"] == 1
    assert summary["real_live"]["total_pnl_usd"] == -2
