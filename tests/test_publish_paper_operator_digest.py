import json
import sys
from pathlib import Path

import work.publish_paper_operator_digest as digest


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def configure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(digest, "OUT", tmp_path / "outputs")
    monkeypatch.setattr(digest, "STATE", tmp_path / "outputs/digest/state.json")
    monkeypatch.setattr(digest, "JOURNAL", tmp_path / "outputs/digest/journal.jsonl")
    monkeypatch.setattr(digest, "ENV_FILE", tmp_path / "executor.env")
    monkeypatch.setenv("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "true")
    write(tmp_path / "outputs/source_aligned_v12_forward_score/latest.json", {"forward": {"cases": []}})
    write(tmp_path / "outputs/airport_degree_transition_shadow_v1/state.json", {"active_positions": {}, "closed_positions": {}})
    write(tmp_path / "outputs/official_weather_closeouts/latest.json", {"passports": {}})
    write(tmp_path / "outputs/PAPER_EVIDENCE_HEALTH.json", {"overall_status": "NEEDS_EVIDENCE", "checks": []})
    write(tmp_path / "outputs/runtime_topology_audit/latest.json", {"status": "PROVEN"})
    write(tmp_path / "outputs/runtime_code_identity/latest.json", {"status": "PROVEN"})
    write(tmp_path / "outputs/project_paper_accounting/master.json", {"summary": {"by_lane": {"airport_degree_transition": {}}}})


def test_initialize_seeds_existing_evidence_without_delivery(tmp_path, monkeypatch, capsys) -> None:
    configure(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["digest", "--initialize"])
    assert digest.main() == 0
    state = json.loads(digest.STATE.read_text())
    assert state["test_sent"] is False
    assert json.loads(capsys.readouterr().out)["real_send"] is False


def test_fresh_v12_signal_is_marked_not_a_trade_and_aggregated(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(
        digest.OUT / "source_aligned_v12_forward_score/latest.json",
        {"forward": {"cases": [{
            "station": "KSFO", "market_date": "2026-08-08", "selected_at_utc": "2026-08-08T10:00:00Z", "capture_generation_id": "g1",
            "event": {"single_monetary_shadow_selection": {"side": "YES", "bucket_label": "66-67F", "weather_probability": 0.04}},
            "selected_decision_diagnostics": {"average_executable_ask": 0.03, "timing_phase": "BEFORE_EXPECTED_WINDOW"},
        }]}}
    )
    lines, updated = digest.build_changes(state)
    text = "\n".join(lines)
    assert "НЕ СДЕЛКА" in text
    assert "KSFO" in text
    assert "четыре синхронных стакана" in text
    assert len(updated["seen_v12_cases"]) == 1


def test_broken_health_and_official_final_share_one_digest(tmp_path, monkeypatch) -> None:
    configure(tmp_path, monkeypatch)
    state = digest.baseline()
    write(digest.OUT / "runtime_topology_audit/latest.json", {"status": "BROKEN"})
    write(digest.OUT / "official_weather_closeouts/latest.json", {"passports": {"HKO|2026-08-08": {"status": "PROVEN", "source_finalized": True, "official_daily_max_market_unit": 33, "market_temperature_unit": "C"}}})
    lines, _ = digest.build_changes(state)
    text = "\n".join(lines)
    assert "Официальные исходы" in text
    assert "Контур" in text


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
