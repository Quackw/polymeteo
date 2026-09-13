from __future__ import annotations

import json
from pathlib import Path

from scripts.post_peak_upper_no_timing_price_v1 import build_report, run


def quote(
    *,
    token: str = "no30",
    bucket: str = "30",
    captured: str,
    ask: float | None,
    bid: float | None = 0.40,
    fully_filled: bool = True,
) -> dict:
    shares = round(1.0 / ask, 6) if ask else 0.0
    return {
        "present": True,
        "status": "two_sided" if ask is not None and bid is not None else "bid_only",
        "token_id": token,
        "bucket_label": bucket,
        "bucket_interval_c": {"low": float(bucket), "high": float(bucket) + 1.0},
        "captured_at_utc": captured,
        "best_ask": ask,
        "best_bid": bid,
        "ask_depth_usd": 20.0 if ask is not None else 0.0,
        "bid_depth_usd": 20.0 if bid is not None else 0.0,
        "spread": round(ask - bid, 4) if ask is not None and bid is not None else None,
        "fill_1usd": {
            "fully_filled": fully_filled and ask is not None,
            "avg_price": ask if fully_filled else None,
            "shares": shares if fully_filled else 0.0,
            "cost_usd": 1.0 if fully_filled else 0.0,
        },
        "bids_top": [{"price": bid, "size": 10.0}] if bid is not None else [],
    }


def event(
    at: str,
    *,
    observer_status: str,
    phase: str,
    verdict: str,
    ask: float | None,
    bid: float | None = 0.40,
    running_max_c: float = 29.9,
    official_final_c: float | None = None,
    token: str = "no30",
    bucket: str = "30",
    fully_filled: bool = True,
) -> dict:
    observed = observer_status == "OBSERVED"
    return {
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-08-26",
        "decision_at_utc": at,
        "captured_at_utc": at,
        "market_unit": "C",
        "bucket_rule": "exact_integer_celsius",
        "event_slug": "highest-temperature-in-hong-kong-on-august-26-2026",
        "source_status": "complete",
        "timing_evidence": {
            "status": "causal_available",
            "phase": phase,
            "fifth_layer_verdict": verdict,
            "minutes_to_peak": {"p90": -8 if observed else 2},
        },
        "weather": {
            "source": "hko_regional_weather_running_max",
            "source_status": "verified_live_provisional",
            "source_observed_at_utc": at,
            "current_temp_c": 28.6,
            "running_daily_max_c": running_max_c,
            "official_final_c": official_final_c,
        },
        "ladder_roles": {
            "higher_step_1_no": quote(
                token=token,
                bucket=bucket,
                captured=at,
                ask=ask,
                bid=bid,
                fully_filled=fully_filled,
            )
        },
        "strategy_observations": {
            "POST_PEAK_UPPER_NO": {
                "status": observer_status,
                "reasons": [] if observed else ["post_peak_cooling_not_confirmed"],
                "candidate": {
                    "monetary_shadow_contract": {
                        "strategy_risk_diagnostics": {
                            "status": "NO_EVIDENCE",
                            "late_cross_probability_status": "NO_EVIDENCE",
                            "reason": "post_peak_next_degree_cross_probability_not_calibrated",
                        }
                    }
                }
                if observed
                else None,
            }
        },
    }


def generation(generation_id: str, rows: list[dict]) -> dict:
    return {
        "capture_generation_id": generation_id,
        "events": rows,
        "safety": {"paper_only": True, "orders_sent": False},
    }


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )


def test_report_links_pre_confirmation_price_to_post_peak_and_settlement(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    write_jsonl(
        journal,
        [
            generation(
                "g1",
                [
                    event(
                        "2026-08-26T08:35:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.42,
                    )
                ],
            ),
            generation(
                "g2",
                [
                    event(
                        "2026-08-26T08:45:00+00:00",
                        observer_status="OBSERVED",
                        phase="AFTER_EXPECTED_WINDOW",
                        verdict="COOLING_STARTED",
                        ask=0.90,
                        bid=0.88,
                    )
                ],
            ),
            generation(
                "g3",
                [
                    event(
                        "2026-08-26T08:50:00+00:00",
                        observer_status="OBSERVED",
                        phase="AFTER_EXPECTED_WINDOW",
                        verdict="COOLING_STARTED",
                        ask=0.97,
                        bid=0.95,
                    )
                ],
            ),
            generation(
                "g4",
                [
                    event(
                        "2026-08-26T08:55:00+00:00",
                        observer_status="OBSERVED",
                        phase="AFTER_EXPECTED_WINDOW",
                        verdict="COOLING_STARTED",
                        ask=None,
                        bid=0.99,
                        running_max_c=30.0,
                        official_final_c=29.9,
                        fully_filled=False,
                    )
                ],
            ),
        ],
    )

    payload, state = build_report(
        paths=[journal],
        settlements={
            "no30": {
                "payout": 1.0,
                "settled_at_utc": "2026-08-27T00:00:00+00:00",
                "evidence": "polymarket_resolved_token_outcome",
            }
        },
        generated_at_utc="2026-08-27T01:00:00+00:00",
    )

    assert payload["summary"]["cases"] == 1
    assert payload["summary"]["confirmed_cases"] == 1
    assert payload["summary"]["cases_with_executable_pre_confirmation_quote"] == 1
    assert payload["summary"]["cases_with_reversible_pre_confirmation_quote"] == 1
    row = payload["rows"][0]
    assert row["best_pre_confirmation_entry_price"] == 0.42
    assert row["confirmation_entry_price"] == 0.90
    assert row["confirmation_price_change"] == 0.48
    assert row["confirmation_delay_from_best_entry_minutes"] == 10.0
    assert row["price_outcome"] == "repriced_up_before_safe_confirmation"
    assert row["milestones"]["5"]["quote"]["entry_price"] == 0.97
    assert row["milestones"]["10"]["quote"]["status"] == "bid_only"
    assert row["late_cross_observed_after_confirmation"] is True
    assert row["official_final_c"] == 29.9
    assert row["settlement_outcome"] == "NO_WIN"
    assert payload["policy"]["positions_created"] == 0
    assert payload["policy"]["strategy_pnl_computed"] is False
    assert state["safety"]["orders_sent"] is False


def test_run_is_incremental_and_does_not_duplicate_generations(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    write_jsonl(
        journal,
        [
            generation(
                "g1",
                [
                    event(
                        "2026-08-26T08:35:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.42,
                    )
                ],
            )
        ],
    )
    state = tmp_path / "state.json"
    output_json = tmp_path / "latest.json"
    output_md = tmp_path / "latest.md"
    settlement = tmp_path / "pair_market_settlement_cache.json"
    settlement.write_text("{}\n", encoding="utf-8")

    first = run(
        journals=[journal],
        state_path=state,
        output_json=output_json,
        output_md=output_md,
        settlement_cache=settlement,
    )
    second = run(
        journals=[journal],
        state_path=state,
        output_json=output_json,
        output_md=output_md,
        settlement_cache=settlement,
    )

    assert first["summary"]["source"]["generations_read_this_run"] == 1
    assert second["summary"]["source"]["generations_read_this_run"] == 0
    assert second["summary"]["source"]["generations_seen_total"] == 1
    assert second["summary"]["cases"] == 1
    assert "observer-only" in output_md.read_text(encoding="utf-8")


def test_missing_ask_at_confirmation_is_reported_without_inference(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    write_jsonl(
        journal,
        [
            generation(
                "g1",
                [
                    event(
                        "2026-08-26T08:35:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.20,
                    )
                ],
            ),
            generation(
                "g2",
                [
                    event(
                        "2026-08-26T08:45:00+00:00",
                        observer_status="OBSERVED",
                        phase="AFTER_EXPECTED_WINDOW",
                        verdict="COOLING_STARTED",
                        ask=None,
                        bid=0.99,
                        fully_filled=False,
                    )
                ],
            ),
        ],
    )

    payload, _ = build_report(paths=[journal], generated_at_utc="2026-08-26T09:00:00+00:00")
    row = payload["rows"][0]
    assert row["price_outcome"] == "ask_disappeared_or_not_executable_at_confirmation"
    assert row["confirmation_entry_price"] is None
    assert payload["policy"]["missing_evidence_inferred"] is False


def test_forward_bootstrap_starts_at_current_eof_without_historical_rescan(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    old = generation(
        "old-generation",
        [
            event(
                "2026-08-26T08:00:00+00:00",
                observer_status="NO_EVIDENCE",
                phase="EXPECTED_PEAK_WINDOW",
                verdict="HEATING_LIMITED",
                ask=0.10,
            )
        ],
    )
    write_jsonl(journal, [old])
    bootstrap = tmp_path / "latest.json"
    bootstrap.write_text(
        json.dumps(
            generation(
                "bootstrap-generation",
                [
                    event(
                        "2026-08-26T08:35:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.42,
                    )
                ],
            )
        ),
        encoding="utf-8",
    )
    state = tmp_path / "state.json"
    settlement = tmp_path / "pair_market_settlement_cache.json"
    settlement.write_text("{}\n", encoding="utf-8")

    first = run(
        journals=[journal],
        state_path=state,
        output_json=tmp_path / "latest_report.json",
        output_md=tmp_path / "latest_report.md",
        settlement_cache=settlement,
        bootstrap_board=bootstrap,
        start_at_end_if_new=True,
    )

    assert first["summary"]["source"]["generations_read_this_run"] == 1
    assert first["summary"]["source"]["generations_bootstrapped_this_run"] == 1
    assert first["rows"][0]["best_pre_confirmation_entry_price"] == 0.42
    assert "old-generation" not in json.loads(state.read_text())["seen_generation_ids"]

    with journal.open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                generation(
                    "new-generation",
                    [
                        event(
                            "2026-08-26T08:45:00+00:00",
                            observer_status="OBSERVED",
                            phase="AFTER_EXPECTED_WINDOW",
                            verdict="COOLING_STARTED",
                            ask=0.90,
                            bid=0.88,
                        )
                    ],
                ),
                separators=(",", ":"),
            )
            + "\n"
        )
    second = run(
        journals=[journal],
        state_path=state,
        output_json=tmp_path / "latest_report.json",
        output_md=tmp_path / "latest_report.md",
        settlement_cache=settlement,
        bootstrap_board=bootstrap,
        start_at_end_if_new=True,
    )

    assert second["summary"]["source"]["generations_read_this_run"] == 1
    assert second["summary"]["source"]["generations_bootstrapped_this_run"] == 0
    assert second["summary"]["confirmed_cases"] == 1


def test_target_rotation_creates_separate_cases(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    write_jsonl(
        journal,
        [
            generation(
                "g1",
                [
                    event(
                        "2026-08-26T08:35:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.42,
                    )
                ],
            ),
            generation(
                "g2",
                [
                    event(
                        "2026-08-26T08:40:00+00:00",
                        observer_status="NO_EVIDENCE",
                        phase="EXPECTED_PEAK_WINDOW",
                        verdict="HEATING_LIMITED",
                        ask=0.30,
                        token="no31",
                        bucket="31",
                        running_max_c=30.0,
                    )
                ],
            ),
        ],
    )

    payload, _ = build_report(paths=[journal], generated_at_utc="2026-08-26T09:00:00+00:00")
    assert payload["summary"]["cases"] == 2
    assert {row["token_id"] for row in payload["rows"]} == {"no30", "no31"}


def test_partial_jsonl_generation_waits_until_writer_completes_it(tmp_path: Path) -> None:
    journal = tmp_path / "airport_degree_transition_2026-08-26.jsonl"
    first_generation = generation(
        "g1",
        [
            event(
                "2026-08-26T08:35:00+00:00",
                observer_status="NO_EVIDENCE",
                phase="EXPECTED_PEAK_WINDOW",
                verdict="HEATING_LIMITED",
                ask=0.42,
            )
        ],
    )
    second_generation = generation(
        "g2",
        [
            event(
                "2026-08-26T08:45:00+00:00",
                observer_status="OBSERVED",
                phase="AFTER_EXPECTED_WINDOW",
                verdict="COOLING_STARTED",
                ask=0.90,
                bid=0.88,
            )
        ],
    )
    encoded_second = json.dumps(second_generation, separators=(",", ":"))
    split = len(encoded_second) // 2
    journal.write_text(
        json.dumps(first_generation, separators=(",", ":"))
        + "\n"
        + encoded_second[:split],
        encoding="utf-8",
    )

    first, state = build_report(paths=[journal])
    assert first["summary"]["source"]["generations_read_this_run"] == 1
    assert first["summary"]["confirmed_cases"] == 0

    with journal.open("a", encoding="utf-8") as stream:
        stream.write(encoded_second[split:] + "\n")
    second, _ = build_report(paths=[journal], prior_state=state)
    assert second["summary"]["source"]["generations_read_this_run"] == 1
    assert second["summary"]["confirmed_cases"] == 1
