from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from work import build_product_read_model_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 17, 18, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/product_read_model_v1.json")


def lifecycle(*, closed=0, pnl=0.0, profit=False, without_largest=None):
    cfg, _ = contract()
    return {
        "schema_version": mod.LIFECYCLE_SCHEMA,
        "cohort_id": "SINGLE_OWNER_REPLACEMENT_V1",
        "activation_boundary_utc": T0.isoformat(),
        "economic_events": 1,
        "open_positions": 1,
        "accepted_receipts": 1,
        "official_settlement": {"closed": closed, "pnl_usd": pnl, "pnl_without_largest_winner_usd": without_largest},
        "realized_paper_tp": {"pnl_usd": 3.0, "not_added_to_official": True},
        "open_mark": {"pnl_usd": 7.0, "not_added_to_official_or_tp": True},
        "positions": [{"position_id": "x", "status": "OPEN"}],
        "last_diagnostics": {"status": "PROCESSED"},
        "profit_proven": profit,
        "safety": cfg["safety"],
    }


def conflict_gate(*, status="PROVEN"):
    cfg, _ = contract()
    return {
        "schema_version": mod.CONFLICT_GATE_SCHEMA,
        "boundary_status": status,
        "activation_boundary_utc": T0.isoformat(),
        "active_event_owners": 2,
        "post_boundary_decision_counts": {"BLOCKED_OPPOSITE_SIDE_CONFLICT": 1},
        "safety": cfg["safety"],
    }


def test_contract_is_read_only_and_safe():
    cfg, _ = contract()
    assert cfg["consumers"]["website_read_only"] is True
    assert cfg["consumers"]["may_place_orders"] is False
    assert cfg["safety"]["telegram_sent"] is False


def test_report_never_combines_official_tp_and_open_mark():
    cfg, sha = contract()
    report = mod.build_report(cfg, sha, lifecycle(), {"status": "PROVEN"}, {"status": "PROVEN"}, conflict_gate(), reference=T0)
    assert report["results"]["official_settlement"]["pnl_usd"] == 0
    assert report["results"]["realized_paper_tp"]["pnl_usd"] == 3
    assert report["results"]["open_mark"]["pnl_usd"] == 7
    assert report["results"]["combined_cross_strategy_pnl"] is None
    assert report["profit_evidence"]["status"] == "NO_EVIDENCE"
    assert report["strategy"]["canonical_owner"] == "SINGLE_OWNER_REPLACEMENT_V1"


def test_rejects_retired_lifecycle_schema():
    cfg, sha = contract()
    value = lifecycle()
    value["schema_version"] = "unified_opportunity_lifecycle_report_v2"
    with pytest.raises(ValueError, match="schema"):
        mod.build_report(
            cfg, sha, value, {"status": "PROVEN"}, {"status": "PROVEN"},
            conflict_gate(), reference=T0,
        )


def test_profit_needs_independent_closes_and_positive_without_largest():
    cfg, sha = contract()
    report = mod.build_report(
        cfg, sha, lifecycle(closed=20, pnl=12, profit=True, without_largest=2),
        {"status": "PROVEN"}, {"status": "PROVEN"}, conflict_gate(), reference=T0,
    )
    assert report["profit_evidence"] == {"status": "PROVEN", "reasons": [], "profit_proven": True}


def test_partial_runtime_is_visible_but_not_fabricated_as_failure():
    cfg, sha = contract()
    report = mod.build_report(cfg, sha, lifecycle(), {"status": "PROVEN"}, {"status": "NO_EVIDENCE"}, conflict_gate(), reference=T0)
    assert report["system"]["status"] == "PARTIAL"


def test_main_writes_stable_public_shape(tmp_path, monkeypatch):
    cfg, _ = contract()
    root = tmp_path
    for rel, value in (
        (cfg["sources"]["canonical_lifecycle"], lifecycle()),
        (cfg["sources"]["runtime_identity"], {"status": "PROVEN"}),
        (cfg["sources"]["runtime_topology"], {"status": "PROVEN"}),
        (cfg["sources"]["paper_exposure_conflict_gate"], conflict_gate()),
    ):
        path = root / rel; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
    output = root / "public/latest.json"
    monkeypatch.setattr("sys.argv", ["build", "--project-root", str(root), "--output", str(output)])
    assert mod.main() == 0
    assert json.loads(output.read_text())["schema_version"] == mod.REPORT_SCHEMA


def test_rejects_lifecycle_safety_drift():
    cfg, sha = contract(); value = lifecycle(); value["safety"] = {**cfg["safety"], "orders_sent": True}
    with pytest.raises(ValueError, match="safety"):
        mod.build_report(cfg, sha, value, {"status": "PROVEN"}, {"status": "PROVEN"}, conflict_gate(), reference=T0)


def test_product_boundary_refuses_partial_conflict_gate_coverage():
    cfg, sha = contract()
    with pytest.raises(ValueError, match="coverage"):
        mod.build_report(
            cfg, sha, lifecycle(), {"status": "PROVEN"}, {"status": "PROVEN"},
            conflict_gate(status="PARTIAL"), reference=T0,
        )
