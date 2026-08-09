import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import work.publish_paper_operator_digest as digest


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def configure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(digest, "OUT", tmp_path / "outputs")
    monkeypatch.setattr(digest, "STATE", tmp_path / "outputs/digest/state.json")
    monkeypatch.setattr(digest, "JOURNAL", tmp_path / "outputs/digest/journal.jsonl")
    monkeypatch.setattr(digest, "EVALUATION_JOURNAL", tmp_path / "outputs/digest/evaluations.jsonl")
    monkeypatch.setattr(digest, "ENV_FILE", tmp_path / "executor.env")
    monkeypatch.setenv("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "true")
    write(tmp_path / "outputs/source_aligned_v12_forward_score/latest.json", {"forward": {"cases": []}})
    write(tmp_path / "outputs/airport_degree_transition_shadow_v1/state.json", {"active_positions": {}, "closed_positions": {}})
    write(tmp_path / "outputs/operator_paper_portfolio_v1/state.json", {"active_positions": {}, "closed_positions": {}})
    write(tmp_path / "outputs/official_weather_closeouts/latest.json", {"passports": {}})
    write(tmp_path / "outputs/PAPER_EVIDENCE_HEALTH.json", {"overall_status": "NEEDS_EVIDENCE", "checks": []})
    write(tmp_path / "outputs/runtime_topology_audit/latest.json", {"status": "PROVEN"})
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
        "weather_probability": probability, "expected_settlement_pnl_usd": expected,
        "execution": execution, "quote": quote,
    }
    evidence = {
        "capture_generation_id": generation, "all_observations_retained": True,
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


def test_initialize_seeds_existing_evidence_without_delivery(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["digest", "--initialize"])
    assert digest.main() == 0
    state = json.loads(digest.STATE.read_text())
    assert state["test_sent"] is False
    assert state["schema_version"] == "paper_operator_digest_state_v2"
    assert json.loads(capsys.readouterr().out)["real_send"] is False


def test_only_fully_proven_candidate_gets_operator_card(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    lines, updated, evaluations = digest.build_changes(
        state, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    text = "\n".join(lines)
    assert "БУМАЖНЫЙ КАНДИДАТ — НЕ РЕАЛЬНАЯ СДЕЛКА" in text
    assert "Статус: ПРОШЁЛ" in text
    assert "fees+spread+switch+запаса" in text
    assert "Автоматических реальных ордеров нет" in text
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
        global_health=digest.health_snapshot(),
    )
    assert gate["operator_status"] == "ОТКЛОНЁН"
    assert gate["conservative_edge_after_all_costs_usd"] < 0
    assert "edge_does_not_cover_fees_spread_switch_and_margin" in gate["reasons"]
    assert "maximum_profit_does_not_cover_required_cost_reserve" in gate["reasons"]


def test_broken_health_and_official_final_share_one_digest(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(digest.OUT / "runtime_topology_audit/latest.json", {"status": "BROKEN"})
    write(digest.OUT / "official_weather_closeouts/latest.json", {"passports": {"HKO|2026-08-08": {"status": "PROVEN", "source_finalized": True, "official_daily_max_market_unit": 33, "market_temperature_unit": "C"}}})
    lines, _, _ = digest.build_changes(state)
    text = "\n".join(lines)
    assert "Официальные исходы" in text
    assert "КРИТИЧЕСКИЙ СБОЙ" in text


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
    assert updated["active_position_keys"] == ["WMKK|2026-08-08"]


def test_experimental_portfolio_migration_seeds_without_backlog_spam(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    state.pop("experimental_active_position_keys")
    state.pop("experimental_closed_position_keys")
    write(
        digest.OUT / "operator_paper_portfolio_v1/state.json",
        {"active_positions": {"old": {"station": "WMKK"}}, "closed_positions": {}},
    )

    lines, updated, _ = digest.build_changes(state)

    assert lines == []
    assert updated["experimental_active_position_keys"] == ["old"]


def test_experimental_open_is_dashboard_only_but_official_close_is_notified(tmp_path, monkeypatch) -> None:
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
    assert "официально закрыто 1, PnL $+0.7500" in text
    assert updated["experimental_active_position_keys"] == ["new"]
    assert updated["experimental_closed_position_keys"] == ["settled"]


def test_health_reads_broken_state_field_not_only_status(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    write(
        digest.OUT / "PAPER_EVIDENCE_HEALTH.json",
        {
            "overall_status": "BROKEN",
            "checks": [{"name": "observer_contract", "state": "BROKEN"}],
        },
    )

    snapshot = digest.health_snapshot()

    assert snapshot["broken_checks"] == ["observer_contract"]


def test_initialize_migration_seeds_backlog_and_preserves_test_receipt(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    case = paper_candidate()
    write(digest.OUT / "source_aligned_v12_forward_score/latest.json", {"forward": {"cases": [case]}})
    migrated = digest.baseline({"test_sent": True})
    assert migrated["test_sent"] is True
    assert migrated["processed_candidate_case_ids"] == [digest.case_id(case)]
    lines, _, evaluations = digest.build_changes(
        migrated, evaluated_at=datetime(2026, 8, 8, 10, 2, tzinfo=timezone.utc)
    )
    assert lines == []
    assert evaluations == []


def test_dry_run_never_calls_telegram_or_writes_candidate_state(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    digest.atomic_json(digest.STATE, digest.baseline())
    write(
        digest.OUT / "source_aligned_v12_forward_score/latest.json",
        {"forward": {"cases": [paper_candidate()]}},
    )
    sent: list[str] = []
    monkeypatch.setattr(digest, "send_telegram", lambda text: sent.append(text) or {"ok": True})
    monkeypatch.setattr(sys, "argv", ["digest", "--dry-run"])
    before = digest.STATE.read_bytes()
    assert digest.main() == 0
    assert sent == []
    assert digest.STATE.read_bytes() == before
    assert not digest.EVALUATION_JOURNAL.exists()
    assert json.loads(capsys.readouterr().out)["real_send"] is False


def test_test_message_is_sent_exactly_once(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    atomic = digest.baseline()
    digest.atomic_json(digest.STATE, atomic)
    sent: list[str] = []
    monkeypatch.setattr(digest, "send_telegram", lambda text: sent.append(text) or {"ok": True, "result": {"message_id": 7}})
    monkeypatch.setattr(sys, "argv", ["digest", "--test"])
    assert digest.main() == 0
    assert digest.main() == 0
    assert len(sent) == 1
    assert "НЕ СДЕЛКА" in sent[0]
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["sent"] == 0


def test_delivery_proof_contains_no_credentials_or_order_authority(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    digest.deliver("safe", "operator_digest", lambda _: {"ok": True, "result": {"message_id": 9}})
    row = json.loads(digest.JOURNAL.read_text())
    assert row["orders_sent"] is False
    assert row["risk_changed"] is False
    assert row["live_changed"] is False
    assert "token" not in row
    assert "chat" not in row
