import json
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import pytest

import work.publish_paper_operator_digest as digest

EVALUATED_AT = datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def topology_payload(*, status: str = "PROVEN", broken_service: str | None = None) -> dict:
    units = []
    for service in sorted(digest.REQUIRED_SIGNAL_TOPOLOGY_SERVICES):
        units.append(
            {
                "service": service,
                "evidence_state": "NO_EVIDENCE" if service == broken_service else "PROVEN",
                "last_result": "success",
                "recent_kernel_oom_events_24h": 0,
                "entrypoint_identities": [{"canonical_state": "MATCH"}],
            }
        )
    return {
        "status": status,
        "generated_at_utc": "2026-08-08T10:01:00+00:00",
        "units": units,
    }


def configure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(digest, "OUT", tmp_path / "outputs")
    monkeypatch.setattr(digest, "STATE", tmp_path / "outputs/digest/state.json")
    monkeypatch.setattr(digest, "JOURNAL", tmp_path / "outputs/digest/journal.jsonl")
    monkeypatch.setattr(digest, "EVALUATION_JOURNAL", tmp_path / "outputs/digest/evaluations.jsonl")
    monkeypatch.setattr(digest, "DELIVERY_GUARD", tmp_path / "outputs/digest/delivery_guard.json")
    monkeypatch.setattr(digest, "ENV_FILE", tmp_path / "executor.env")
    monkeypatch.setenv("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "true")
    monkeypatch.setenv("POLYMETEO_OPERATOR_CHANNEL_MODE", "paper_model_signals_only")
    monkeypatch.setattr(digest, "now_utc", lambda: "2026-08-08T09:59:00+00:00")
    write(tmp_path / "outputs/source_aligned_v12_forward_score/latest.json", {"forward": {"cases": []}})
    write(tmp_path / "outputs/airport_degree_transition_shadow_v1/state.json", {"active_positions": {}, "closed_positions": {}})
    write(tmp_path / "outputs/operator_paper_portfolio_v1/state.json", {"active_positions": {}, "closed_positions": {}})
    write(tmp_path / "outputs/official_weather_closeouts/latest.json", {"passports": {}})
    write(tmp_path / "outputs/PAPER_EVIDENCE_HEALTH.json", {
        "overall_status": "NEEDS_EVIDENCE",
        "generated_at_utc": "2026-08-08T10:01:00+00:00",
        "checks": [],
    })
    write(tmp_path / "outputs/runtime_topology_audit/latest.json", topology_payload())
    write(tmp_path / "outputs/runtime_code_identity/latest.json", {"status": "PROVEN"})
    write(tmp_path / "outputs/project_paper_accounting/master.json", {"summary": {"by_lane": {"airport_degree_transition": {}}}})


def paper_candidate(*, ask: float = 0.01, high_price: bool = False) -> dict:
    selected_at = "2026-08-08T10:00:00+00:00"
    generation = "generation-1"
    if high_price:
        execution = {
            "entry_execution_status": "executable", "entry_rejection": None,
            "two_sided_book_status": "executable", "average_executable_ask": 0.999,
            "best_ask": 0.999, "best_bid": 0.997, "ask_depth_usd": 59.93,
            "bid_depth_usd": 6512.9, "spread": 0.002, "entry_fee_usd": 0.00005,
            "exit_fee_usd": 0.00015, "shares": 1.001001, "stake_usd": 1.0,
            "break_even_win_probability": 0.99905,
            "immediate_exit_pnl_usd": -0.002202,
            "immediate_bid_exit": {"fully_filled": True, "proceeds_usd": 0.997998},
        }
        probability, expected = 0.99999979, 0.00095079
    else:
        execution = {
            "entry_execution_status": "executable", "entry_rejection": None,
            "two_sided_book_status": "executable", "average_executable_ask": ask,
            "best_ask": ask, "best_bid": 0.004, "ask_depth_usd": 41029.95,
            "bid_depth_usd": 2.795, "spread": ask - 0.004, "entry_fee_usd": 0.0495,
            "exit_fee_usd": 0.01992, "shares": 100.0, "stake_usd": 1.0,
            "break_even_win_probability": 0.010495,
            "immediate_exit_pnl_usd": -0.66942,
            "immediate_bid_exit": {"fully_filled": True, "proceeds_usd": 0.4},
        }
        probability, expected = 0.03178524, 2.129024
    quote = {
        "status": "two_sided", "fetch_status": "ok", "captured_at_utc": selected_at,
        "capture_generation_id": generation, "best_ask": execution["best_ask"],
        "best_bid": execution["best_bid"], "ask_depth_usd": execution["ask_depth_usd"],
        "bid_depth_usd": execution["bid_depth_usd"], "spread": execution["spread"],
        "token_id": "token-wmkk-31-yes",
        "market_slug": "highest-temperature-test-31c",
        "bucket_interval_c": {"low": 30.5, "high": 31.5},
        "fill_1usd": {"fully_filled": True, "cost_usd": 1.0},
    }
    selected = {
        "role": "higher_step_2_yes", "side": "YES", "bucket_label": "31",
        "weather_probability": probability, "expected_settlement_pnl_usd": expected,
        "selection_formula": "normalized_source_weather_then_executable_economics",
        "decision_influence": False,
    }
    alternatives = {role: {} for role in digest.REQUIRED_ROLES}
    alternatives["higher_step_2_yes"] = {
        "role": "higher_step_2_yes", "side": "YES", "bucket_label": "31",
        "bucket_market_unit": 31,
        "weather_probability": probability, "expected_settlement_pnl_usd": expected,
        "execution": execution, "quote": quote,
    }
    evidence = {
        "capture_generation_id": generation, "all_observations_retained": True,
        "station": "WMKK", "local_date": "2026-08-08",
        "event_slug": "highest-temperature-test",
        "source_status": "complete",
        "source_integrity": {
            "status": "PROVEN", "monetary_status": "PROVEN", "source_status": "complete",
            "all_observations_retained": True, "source_age_minutes": 5.0,
            "max_source_age_minutes": 30.0,
        },
        "weather": {
            "source": "official_station_fast", "source_observed_at_utc": "2026-08-08T09:55:00+00:00",
            "operational_running_daily_max_c": 29.0,
        },
        "timing_passport": {"status": "causal_available"},
        "promotion_gate": {"status": "replay_ready", "reasons": []},
        "alternatives": alternatives,
    }
    evidence["evidence_sha256"] = digest.stable_hash(evidence)
    return {
        "station": "WMKK", "market_date": "2026-08-08", "selected_at_utc": selected_at,
        "capture_generation_id": generation, "event_slug": "highest-temperature-test",
        "event": {"single_monetary_shadow_selection": selected, "decision_evidence": evidence},
    }


def current_atomic_for(
    case: dict,
    *,
    captured_at: str = "2026-08-08T10:01:00+00:00",
    row_captured_at: str | None = None,
    status: str = "two_sided",
    running_max: float = 29.0,
) -> dict:
    event = case["event"]
    selected = event["single_monetary_shadow_selection"]
    evidence = event["decision_evidence"]
    alternative = evidence["alternatives"][selected["role"]]
    frozen_quote = alternative["quote"]
    execution = alternative["execution"]
    shares = execution["shares"]
    row = {
        "token_id": frozen_quote["token_id"],
        "side": selected["side"],
        "bucket_label": selected["bucket_label"],
        "bucket_market_unit": alternative["bucket_market_unit"],
        "event_slug": case["event_slug"],
        "market_slug": frozen_quote["market_slug"],
        "bucket_interval_c": frozen_quote["bucket_interval_c"],
        "capture_generation_id": "current-generation",
        "captured_at_utc": row_captured_at or captured_at,
        "fetch_status": "ok",
        "status": status,
        "best_ask": execution["best_ask"],
        "best_bid": execution["best_bid"],
        "ask_depth_usd": execution["ask_depth_usd"],
        "bid_depth_usd": execution["bid_depth_usd"],
        "spread": execution["spread"],
        "min_tick": 0.001,
        "order_min_size": 1.0,
        "fill_1usd": {
            "fully_filled": True,
            "cost_usd": 1.0,
            "shares": shares,
            "avg_price": execution["average_executable_ask"],
        },
        "asks_top": [
            {"price": execution["average_executable_ask"], "size": shares + 1.0}
        ],
        "bids_top": [{"price": execution["best_bid"], "size": shares + 1.0}],
    }
    return {
        "snapshot_status": "complete",
        "capture_generation_id": "current-generation",
        "captured_at_utc": captured_at,
        "events": [
            {
                "icao": case["station"],
                "capture_generation_id": "current-generation",
                "captured_at_utc": captured_at,
                "city": "Kuala Lumpur",
                "market_unit": "C",
                "bucket_rule": "nearest_integer",
                "local_date": case["market_date"],
                "event_slug": case["event_slug"],
                "source_status": "complete",
                "source_missing": [],
                "all_observations_retained": True,
                "weather": {
                    "date_aligned": True,
                    "source": "official_station_fast",
                    "source_observed_at_utc": "2026-08-08T09:55:00+00:00",
                    "source_age_minutes": 6.0,
                    "max_observation_age_minutes": 30.0,
                    "operational_running_daily_max_c": running_max,
                },
                "probability_surface": {
                    "status": "available",
                    "rows": [
                        {
                            "bucket_label": selected["bucket_label"],
                            "bucket_market_unit": alternative["bucket_market_unit"],
                            "probability": alternative["weather_probability"],
                        }
                    ],
                },
                "market_ladder": [row],
            }
        ],
    }


def candidate_variant(index: int) -> dict:
    case = json.loads(json.dumps(paper_candidate()))
    station = f"T{index:03d}"
    bucket = str(31 + index)
    generation = f"generation-{index + 1}"
    event_slug = f"highest-temperature-test-{index}"
    case.update(
        station=station,
        capture_generation_id=generation,
        event_slug=event_slug,
    )
    selected = case["event"]["single_monetary_shadow_selection"]
    selected["bucket_label"] = bucket
    evidence = case["event"]["decision_evidence"]
    evidence["capture_generation_id"] = generation
    evidence["event_slug"] = event_slug
    evidence["station"] = station
    alternative = evidence["alternatives"][selected["role"]]
    alternative["bucket_label"] = bucket
    alternative["bucket_market_unit"] = 31 + index
    alternative["quote"]["token_id"] = f"token-{index}"
    alternative["quote"]["capture_generation_id"] = generation
    material = dict(evidence)
    material.pop("evidence_sha256", None)
    evidence["evidence_sha256"] = digest.stable_hash(material)
    return case


def test_initialize_seeds_existing_evidence_without_delivery(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["digest", "--initialize"])
    assert digest.main() == 0
    state = json.loads(digest.STATE.read_text())
    assert state["schema_version"] == "paper_model_signal_state_v3"
    assert state["notification_contract"] == "PASSED_ACTIONABLE_PAPER_CANDIDATE_ONLY"
    assert state["non_candidate_sections_sent"] == 0
    assert json.loads(capsys.readouterr().out)["real_send"] is False


def test_only_fully_proven_candidate_gets_operator_card(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    cards, updated, evaluations = digest.build_changes(
        state, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    text = cards[0]["text"]
    assert "БУМАЖНЫЙ СИГНАЛ МОДЕЛИ — НЕ РЕАЛЬНАЯ СДЕЛКА" in text
    assert "Статус: ПРОШЁЛ ВСЕ ПРОВЕРКИ" in text
    assert "ДЕЙСТВИЕ МОДЕЛИ: бумажно КУПИТЬ YES 31" in text
    assert "Консервативный edge после ВСЕХ затрат" in text
    assert "Реальный вход — только ваше решение и ваш риск" in text
    assert len(updated["seen_v12_cases"]) == 1
    assert evaluations[0]["operator_status"] == "ПРОШЁЛ"


def test_ordinary_or_incomplete_observation_is_suppressed_and_journalled(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    case["event"]["decision_evidence"]["source_integrity"]["status"] = "NO_EVIDENCE"
    case["event"]["decision_evidence"]["evidence_sha256"] = digest.stable_hash(
        {k: v for k, v in case["event"]["decision_evidence"].items() if k != "evidence_sha256"}
    )
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    lines, _, evaluations = digest.build_changes(
        state, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    assert lines == []
    assert evaluations[0]["operator_status"] == "НАБЛЮДЕНИЕ"
    assert evaluations[0]["telegram_allowed"] is False


def test_999_price_is_rejected_by_formula_linked_cost_reserve(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    gate = digest.candidate_gate(
        paper_candidate(high_price=True),
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(paper_candidate(high_price=True)),
    )
    assert gate["operator_status"] == "ОТКЛОНЁН"
    assert gate["conservative_edge_after_all_costs_usd"] < 0
    assert "edge_does_not_cover_fees_spread_switch_and_margin" in gate["reasons"]
    assert "maximum_profit_does_not_cover_required_cost_reserve" in gate["reasons"]


def test_broken_health_and_official_final_never_enter_main_chat(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(digest.OUT / "runtime_topology_audit/latest.json", {"status": "BROKEN"})
    write(digest.OUT / "official_weather_closeouts/latest.json", {"passports": {"HKO|2026-08-08": {"status": "PROVEN", "source_finalized": True, "official_daily_max_market_unit": 33, "market_temperature_unit": "C"}}})
    lines, _, _ = digest.build_changes(state)
    text = "\n".join(lines)
    assert text == ""


def test_routine_position_churn_and_daily_rollover_are_suppressed(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    state["active_position_hash"] = "old"
    write(
        digest.OUT / "airport_degree_transition_shadow_v1/state.json",
        {"active_positions": {"WMKK|2026-08-08": {"paper": True}}, "closed_positions": {}},
    )
    lines, updated, evaluations = digest.build_changes(state)
    assert lines == []
    assert evaluations == []
    assert updated["non_candidate_sections_sent"] == 0


def test_experimental_portfolio_migration_seeds_without_backlog_spam(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(
        digest.OUT / "operator_paper_portfolio_v1/state.json",
        {"active_positions": {"old": {"station": "WMKK"}}, "closed_positions": {}},
    )

    lines, updated, _ = digest.build_changes(state)

    assert lines == []
    assert updated["non_candidate_sections_sent"] == 0


def test_experimental_open_and_close_are_dashboard_only(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(
        digest.OUT / "operator_paper_portfolio_v1/state.json",
        {
            "active_positions": {"new": {"station": "EPWA"}},
            "closed_positions": {"settled": {"realized_pnl_usd": 0.75}},
        },
    )

    lines, updated, _ = digest.build_changes(state)
    text = "\n".join(lines)

    assert "открыто 1" not in text
    assert "НЕ РЕАЛЬНЫЕ СДЕЛКИ" not in text
    assert "официально закрыто" not in text
    assert updated["non_candidate_sections_sent"] == 0


def test_health_reads_broken_state_field_not_only_status(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    write(
        digest.OUT / "PAPER_EVIDENCE_HEALTH.json",
        {
            "overall_status": "BROKEN",
            "generated_at_utc": "2026-08-08T10:01:00+00:00",
            "checks": [{"name": "observer_contract", "state": "BROKEN"}],
        },
    )

    snapshot = digest.health_snapshot(evaluated_at=EVALUATED_AT)

    assert snapshot["broken_checks"] == ["observer_contract"]
    assert snapshot["signal_topology"] == "PROVEN"


def test_initialize_migration_seeds_backlog_and_preserves_sent_candidates(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    migrated = digest.baseline({"sent_candidate_keys": ["old-signal"]})
    assert migrated["sent_candidate_keys"] == ["old-signal"]
    assert migrated["processed_candidate_case_ids"] == [digest.case_id(case)]
    lines, _, evaluations = digest.build_changes(
        migrated, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    assert lines == []
    assert evaluations == []


def test_dry_run_never_calls_telegram_or_writes_candidate_state(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    digest.atomic_json(digest.STATE, digest.baseline())
    case = paper_candidate()
    write(
        digest.OUT / "source_aligned_v12_forward_score/latest.json",
        {"forward": {"cases": [case]}},
    )
    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    sent: list[str] = []
    monkeypatch.setattr(digest, "send_telegram", lambda text: sent.append(text) or {"ok": True})
    monkeypatch.setattr(sys, "argv", ["digest", "--dry-run"])
    before = digest.STATE.read_bytes()
    assert digest.main() == 0
    assert sent == []
    assert digest.STATE.read_bytes() == before
    assert not digest.EVALUATION_JOURNAL.exists()
    assert json.loads(capsys.readouterr().out)["real_send"] is False


def test_current_atomic_quote_must_be_fresh_exact_token_and_same_weather_max(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    stale = current_atomic_for(case, captured_at="2026-08-08T09:54:00+00:00")
    gate = digest.candidate_gate(
        case,
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=stale,
    )
    assert gate["status"] == "SUPPRESSED"
    assert "current_atomic_snapshot_stale" in gate["reasons"]

    changed = current_atomic_for(case, running_max=30.0)
    gate = digest.candidate_gate(
        case,
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=changed,
    )
    assert "weather_max_changed_after_selection" in gate["reasons"]


def test_unrelated_global_no_evidence_does_not_block_proven_v12_chain(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    write(
        digest.OUT / "runtime_topology_audit/latest.json",
        topology_payload(status="NO_EVIDENCE"),
    )
    case = paper_candidate()
    gate = digest.candidate_gate(
        case,
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(case),
    )
    assert gate["status"] == "PROVEN"
    assert "global_integrity_gate_not_proven" not in gate["reasons"]


def test_broken_v12_dependency_or_global_broken_topology_blocks_signal(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    service = next(iter(digest.REQUIRED_SIGNAL_TOPOLOGY_SERVICES))
    write(
        digest.OUT / "runtime_topology_audit/latest.json",
        topology_payload(status="NO_EVIDENCE", broken_service=service),
    )
    gate = digest.candidate_gate(
        case,
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(case),
    )
    assert "global_integrity_gate_not_proven" in gate["reasons"]

    write(
        digest.OUT / "runtime_topology_audit/latest.json",
        topology_payload(status="BROKEN"),
    )
    gate = digest.candidate_gate(
        case,
        evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc),
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(case),
    )
    assert "global_integrity_gate_not_proven" in gate["reasons"]


def test_semantic_candidate_is_not_sent_twice_across_new_generation(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    cards, state, evaluations = digest.build_changes(
        state, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    assert cards
    assert evaluations[0]["telegram_allowed"] is True
    state = digest.consume_candidate_state(
        state,
        candidate_key=cards[0]["candidate_key"],
        identity=cards[0]["case_id"],
    )

    repeated = paper_candidate()
    repeated["selected_at_utc"] = "2026-08-08T10:01:00+00:00"
    repeated["capture_generation_id"] = "generation-2"
    repeated["event"]["decision_evidence"]["capture_generation_id"] = "generation-2"
    repeated_quote = repeated["event"]["decision_evidence"]["alternatives"]["higher_step_2_yes"]["quote"]
    repeated_quote["capture_generation_id"] = "generation-2"
    repeated_quote["captured_at_utc"] = "2026-08-08T10:01:00+00:00"
    material = dict(repeated["event"]["decision_evidence"])
    material.pop("evidence_sha256", None)
    repeated["event"]["decision_evidence"]["evidence_sha256"] = digest.stable_hash(material)
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case, repeated]}})
    cards, _, evaluations = digest.build_changes(
        state, evaluated_at=datetime(2026, 8, 8, 10, 2, 30, tzinfo=timezone.utc)
    )
    assert cards == []
    assert evaluations[0]["telegram_allowed"] is False
    assert "semantic_candidate_already_notified" in evaluations[0]["reasons"]


def test_main_chat_validator_rejects_health_final_and_experimental_sections() -> None:
    for forbidden in digest.FORBIDDEN_MAIN_CHAT_SECTIONS:
        try:
            digest.validate_signal_only_message(f"{digest.SIGNAL_HEADER}\n{forbidden}")
        except RuntimeError:
            pass
        else:
            raise AssertionError(forbidden)


def test_ambiguous_delivery_is_guarded_and_never_retried(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    message = f"{digest.SIGNAL_HEADER}\nСтатус: ПРОШЁЛ ВСЕ ПРОВЕРКИ"
    calls: list[str] = []

    def ambiguous(text: str) -> dict:
        calls.append(text)
        raise TimeoutError("remote acceptance unknown")

    try:
        digest.guarded_deliver(
            message,
            candidate_keys=["WMKK|date|YES|31"],
            sender=ambiguous,
            preflight=lambda: None,
        )
    except TimeoutError:
        pass
    assert len(calls) == 1
    assert digest.guarded_candidate_keys() == {"WMKK|date|YES|31"}
    assert digest.read_json(digest.DELIVERY_GUARD)["status"] == "delivery_unknown"


def test_test_mode_is_local_only_and_never_sends(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    atomic = digest.baseline()
    digest.atomic_json(digest.STATE, atomic)
    sent: list[str] = []
    monkeypatch.setattr(digest, "send_telegram", lambda text: sent.append(text) or {"ok": True, "result": {"message_id": 7}})
    monkeypatch.setattr(sys, "argv", ["digest", "--test"])
    assert digest.main() == 0
    assert sent == []
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["status"] == "test_send_disabled_signal_only"


def test_delivery_proof_contains_no_credentials_or_order_authority(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    message = f"{digest.SIGNAL_HEADER}\nСтатус: ПРОШЁЛ ВСЕ ПРОВЕРКИ"
    digest.deliver(message, "paper_model_entry_signal", lambda _: {"ok": True, "result": {"message_id": 9}}, candidate_keys=["WMKK|date|YES|31"])
    row = json.loads(digest.JOURNAL.read_text())
    assert row["orders_sent"] is False
    assert row["risk_changed"] is False
    assert row["live_changed"] is False
    assert "token" not in row
    assert "chat" not in row
    assert row["notification_class"] == "PASSED_ACTIONABLE_PAPER_CANDIDATE"


def test_pre_activation_case_is_never_released_as_backlog(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    case["selected_at_utc"] = "2026-08-08T09:58:00+00:00"
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    cards, updated, evaluations = digest.build_changes(state, evaluated_at=EVALUATED_AT)
    assert cards == []
    assert "selection_before_notification_activation" in evaluations[0]["reasons"]
    assert digest.case_id(case) in updated["processed_candidate_case_ids"]


def test_transient_atomic_failure_is_retried_then_becomes_card(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    write(
        digest.OUT / "atomic_probability_passport/latest.json",
        current_atomic_for(case, captured_at="2026-08-08T09:54:00+00:00"),
    )
    cards, state, evaluations = digest.build_changes(state, evaluated_at=EVALUATED_AT)
    assert cards == []
    assert evaluations[0]["retry_pending"] is True
    assert digest.case_id(case) not in state["processed_candidate_case_ids"]
    assert digest.case_id(case) in state["pending_candidate_case_ids"]

    write(digest.OUT / "atomic_probability_passport/latest.json", current_atomic_for(case))
    retry_at = datetime(2026, 8, 8, 10, 4, tzinfo=timezone.utc)
    cards, _, evaluations = digest.build_changes(state, evaluated_at=retry_at)
    assert len(cards) == 1
    assert evaluations[0]["telegram_allowed"] is True


def test_realistic_atomic_batch_offset_is_fresh_not_mismatched(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    atomic = current_atomic_for(
        case,
        captured_at="2026-08-08T10:01:00+00:00",
        row_captured_at="2026-08-08T10:00:22+00:00",
    )
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=atomic,
        activation_boundary=datetime(2026, 8, 8, 9, 59, tzinfo=timezone.utc),
    )
    assert gate["status"] == "PROVEN"
    assert gate["current_quote_age_seconds"] == 98.0


def test_current_probability_change_and_minimum_order_fail_closed(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    changed = current_atomic_for(case)
    changed["events"][0]["probability_surface"]["rows"][0]["probability"] = 0.02
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=changed,
    )
    assert "current_probability_changed_after_selection" in gate["reasons"]

    too_small = current_atomic_for(case)
    too_small["events"][0]["market_ladder"][0]["order_min_size"] = 101.0
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=too_small,
    )
    assert "current_entry_depth_not_fully_executable" in gate["reasons"]

    missing_tick = current_atomic_for(case)
    missing_tick["events"][0]["market_ladder"][0].pop("min_tick")
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=missing_tick,
    )
    assert "current_two_sided_book_not_executable" in gate["reasons"]

    masked_spread = current_atomic_for(case)
    row = masked_spread["events"][0]["market_ladder"][0]
    row["spread"] = 0.0
    row["min_tick"] = 0.5
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=masked_spread,
    )
    assert "current_two_sided_book_not_executable" in gate["reasons"]

    wrong_contract = current_atomic_for(case)
    wrong_contract["events"][0]["market_ladder"][0]["side"] = "NO"
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=wrong_contract,
    )
    assert "current_token_contract_mismatch" in gate["reasons"]

    missing_rule = current_atomic_for(case)
    missing_rule["events"][0]["bucket_rule"] = None
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=missing_rule,
    )
    assert "current_token_contract_mismatch" in gate["reasons"]


def test_frozen_identity_side_unit_generation_and_fee_are_bound(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)

    wrong_station = paper_candidate()
    wrong_station["station"] = "FAKE"
    gate = digest.candidate_gate(
        wrong_station,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(wrong_station),
    )
    assert "frozen_market_identity_mismatch" in gate["reasons"]

    wrong_side = paper_candidate()
    selection = wrong_side["event"]["single_monetary_shadow_selection"]
    evidence = wrong_side["event"]["decision_evidence"]
    alternative = evidence["alternatives"][selection["role"]]
    selection["side"] = "MAYBE"
    alternative["side"] = "MAYBE"
    evidence.pop("evidence_sha256")
    evidence["evidence_sha256"] = digest.stable_hash(evidence)
    gate = digest.candidate_gate(
        wrong_side,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(wrong_side),
    )
    assert "frozen_market_identity_mismatch" in gate["reasons"]

    wrong_unit = paper_candidate()
    atomic = current_atomic_for(wrong_unit)
    atomic["events"][0]["market_unit"] = "F"
    gate = digest.candidate_gate(
        wrong_unit,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=atomic,
    )
    assert "current_token_contract_mismatch" in gate["reasons"]

    wrong_generation = paper_candidate()
    atomic = current_atomic_for(wrong_generation)
    atomic["events"][0]["capture_generation_id"] = "other-generation"
    gate = digest.candidate_gate(
        wrong_generation,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=atomic,
    )
    assert "current_atomic_event_generation_mismatch" in gate["reasons"]

    zero_fee = paper_candidate()
    selection = zero_fee["event"]["single_monetary_shadow_selection"]
    evidence = zero_fee["event"]["decision_evidence"]
    evidence["alternatives"][selection["role"]]["execution"]["entry_fee_usd"] = 0.0
    evidence.pop("evidence_sha256")
    evidence["evidence_sha256"] = digest.stable_hash(evidence)
    gate = digest.candidate_gate(
        zero_fee,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=current_atomic_for(zero_fee),
    )
    assert "current_fee_contract_mismatch" in gate["reasons"]


def test_current_source_must_precede_atomic_snapshot(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    atomic = current_atomic_for(case)
    atomic["events"][0]["weather"]["source_observed_at_utc"] = (
        "2026-08-08T10:01:30+00:00"
    )
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=atomic,
    )
    assert "current_weather_source_after_snapshot" in gate["reasons"]


def test_source_age_is_recomputed_at_send_time(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    atomic = current_atomic_for(case)
    weather = atomic["events"][0]["weather"]
    weather["source_age_minutes"] = 1.0
    weather["source_observed_at_utc"] = "2026-08-08T09:20:00+00:00"
    gate = digest.candidate_gate(
        case,
        evaluated_at=EVALUATED_AT,
        global_health=digest.health_snapshot(evaluated_at=EVALUATED_AT),
        current_atomic=atomic,
    )
    assert "current_weather_source_stale" in gate["reasons"]


def test_each_simultaneous_candidate_is_its_own_bounded_card(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    cases = [candidate_variant(index) for index in range(4)]
    atomics = [current_atomic_for(case) for case in cases]
    combined = dict(atomics[0])
    combined["events"] = [payload["events"][0] for payload in atomics]
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": cases}})
    write(digest.OUT / "atomic_probability_passport/latest.json", combined)
    cards, _, evaluations = digest.build_changes(state, evaluated_at=EVALUATED_AT)
    assert len(cards) == 4
    assert all(len(card["text"]) < digest.MAX_MESSAGE for card in cards)
    assert all(card["text"].count(digest.SIGNAL_HEADER) == 1 for card in cards)
    assert all(row["telegram_allowed"] is True for row in evaluations)


def test_corrupt_state_and_delivery_guard_fail_closed(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    digest.write_operator_state(state)
    corrupted = json.loads(digest.STATE.read_text())
    corrupted["passed_candidate_count"] = 99
    write(digest.STATE, corrupted)
    with pytest.raises(RuntimeError, match="operator_state_integrity_failed"):
        digest.load_operator_state()

    digest.write_delivery_guard(
        "accepted",
        f"{digest.SIGNAL_HEADER}\nСтатус: ПРОШЁЛ ВСЕ ПРОВЕРКИ",
        ["candidate"],
    )
    guard = json.loads(digest.DELIVERY_GUARD.read_text())
    guard["candidate_keys"] = ["different"]
    write(digest.DELIVERY_GUARD, guard)
    with pytest.raises(RuntimeError, match="delivery_guard_integrity_failed"):
        digest.guarded_candidate_keys()


def test_route_preflight_proves_configured_chat_not_only_bot(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    monkeypatch.setattr(digest, "load_credentials", lambda: ("secret", "-123"))
    captured: dict[str, object] = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["data"] = request.data
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(digest.urllib.request, "urlopen", fake_urlopen)
    digest.probe_telegram_route()
    assert str(captured["url"]).endswith("/getChat")
    assert urllib.parse.parse_qs(bytes(captured["data"]).decode())["chat_id"] == ["-123"]


def test_channel_mode_is_a_fail_closed_runtime_contract(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    assert digest.notifications_enabled() is True
    monkeypatch.setenv("POLYMETEO_OPERATOR_CHANNEL_MODE", "mixed_digest")
    assert digest.notifications_enabled() is False


def test_stale_topology_or_paper_health_blocks_signal_chain(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    write(
        digest.OUT / "runtime_topology_audit/latest.json",
        {**topology_payload(), "generated_at_utc": "2026-08-08T09:40:00+00:00"},
    )
    snapshot = digest.health_snapshot(evaluated_at=EVALUATED_AT)
    assert snapshot["signal_topology"] == "NO_EVIDENCE"
    assert "topology:stale_or_future" in snapshot["signal_topology_reasons"]

    write(digest.OUT / "runtime_topology_audit/latest.json", topology_payload())
    write(
        digest.OUT / "PAPER_EVIDENCE_HEALTH.json",
        {
            "overall_status": "NEEDS_EVIDENCE",
            "generated_at_utc": "2026-08-08T09:40:00+00:00",
            "checks": [],
        },
    )
    snapshot = digest.health_snapshot(evaluated_at=EVALUATED_AT)
    assert snapshot["signal_topology"] == "NO_EVIDENCE"
    assert "paper_health:stale_or_future" in snapshot["signal_topology_reasons"]


def test_partial_multi_card_delivery_consumes_only_attempted_cards(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    state = dict(state)
    state.pop("integrity_sha256", None)
    state["pending_candidate_case_ids"] = ["case-1", "case-2"]
    digest.write_operator_state(state)
    cards = [
        {
            "candidate_key": f"candidate-{index}",
            "case_id": f"case-{index}",
            "case": {},
            "text": f"Polymeteo model signal\n\n{digest.SIGNAL_HEADER}\nСтатус: ПРОШЁЛ ВСЕ ПРОВЕРКИ\nID: {index}",
        }
        for index in (1, 2)
    ]
    monkeypatch.setattr(
        digest,
        "build_changes",
        lambda _state: (cards, digest.seal_operator_state(state), []),
    )
    monkeypatch.setattr(digest, "probe_telegram_route", lambda: None)
    monkeypatch.setattr(
        digest,
        "refresh_signal_card",
        lambda card, **kwargs: (card, {"status": "PROVEN", "reasons": []}),
    )
    attempted: list[str] = []

    def deliver_once_then_ambiguous(text, *, candidate_keys, **kwargs):
        attempted.extend(candidate_keys)
        status = "accepted" if len(attempted) == 1 else "delivery_unknown"
        digest.write_delivery_guard(status, text, candidate_keys)
        if status == "delivery_unknown":
            raise TimeoutError("acceptance unknown")
        return {"ok": True}

    monkeypatch.setattr(digest, "guarded_deliver", deliver_once_then_ambiguous)
    monkeypatch.setattr(sys, "argv", ["digest", "--send"])
    with pytest.raises(TimeoutError):
        digest.main()
    saved = digest.load_operator_state()
    assert attempted == ["candidate-1", "candidate-2"]
    assert saved["sent_candidate_keys"] == ["candidate-1", "candidate-2"]
    assert saved["processed_candidate_case_ids"] == ["case-1", "case-2"]
    assert saved["pending_candidate_case_ids"] == []
