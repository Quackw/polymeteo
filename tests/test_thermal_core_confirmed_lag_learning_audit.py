from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_confirmed_lag_learning_audit import (
    build_payload,
    run_thermal_core_confirmed_lag_learning_audit,
)


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def live_row(icao: str = "LLBG", **kwargs) -> dict:
    row = {
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-27",
        "side": "YES",
        "bucket_c": 26,
        "market_unit": "C",
        "thermal_core_label": "confirmed_bucket_lag",
        "thermal_core_corridor_price": 0.24,
        "actual_market_bucket": 26,
        "current_market_bucket": 26,
        "thermal_core_upper_neighbor_yes_probability": 0.43,
        "thermal_core_corridor_blockers": [],
        "yes_token_id": f"yes-{icao.lower()}-26",
    }
    row.update(kwargs)
    return row


def simulator_row(icao: str = "LLBG", **kwargs) -> dict:
    row = {
        "strategy": "yes_lp_confirmed_bucket_repricing",
        "permission": "paper_repricing_entry",
        "reason": "confirmed bucket lag is in the positive v2 city whitelist",
        "icao": icao,
        "local_date": "2026-05-27",
        "bucket_c": 26,
        "yes_token_id": f"yes-{icao.lower()}-26",
    }
    row.update(kwargs)
    return row


def test_confirmed_lag_learning_records_all_lanes(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    sim = tmp_path / "sim.json"
    subtype = tmp_path / "subtype.json"
    state = tmp_path / "state.json"
    write_json(
        live,
        {
            "rows": [
                live_row("LLBG"),
                live_row("NZWN", thermal_core_corridor_blockers=["confirmed_lag_day_not_spent_enough"]),
                live_row("RJTT", thermal_core_corridor_blockers=["review_verdict_not_confirmed_lag:shadow_only"]),
            ]
        },
    )
    write_json(
        sim,
        {
            "rows": [
                simulator_row("LLBG"),
                simulator_row("NZWN", permission="watch_only", reason="day_not_spent_enough_for_yes_lp"),
                simulator_row("RJTT", permission="missed_too_late", reason="market already repriced below tradable floor"),
            ]
        },
    )
    write_json(
        subtype,
        {
            "confirmed_lag_city_tiers": [
                {
                    "icao": "LLBG",
                    "city_tier": "v2_whitelist",
                    "v2_paper_allowed": True,
                    "station_settlement_status": "v2_allowed_with_coastal_cap_audit",
                    "re_admission_requirement": "keep isolated v2 paper",
                },
                {
                    "icao": "NZWN",
                    "city_tier": "source_repair_watch",
                    "v2_paper_allowed": False,
                    "station_settlement_status": "source_repair_watch",
                    "re_admission_requirement": "repair source first",
                },
                {
                    "icao": "RJTT",
                    "city_tier": "hard_exclude",
                    "v2_paper_allowed": False,
                    "station_settlement_status": "hard_exclude_source_finality",
                    "re_admission_requirement": "finality proof first",
                },
            ]
        },
    )

    payload = build_payload(
        live_corridor_json=live,
        repricing_simulator_json=sim,
        subtype_audit_json=subtype,
        state_json=state,
        generated_at_utc="2026-05-27T13:00:00+00:00",
    )

    lanes = {row["icao"]: row for row in payload["rows"]}
    assert payload["summary"]["observations"] == 3
    assert payload["summary"]["appendable_observations"] == 3
    assert payload["summary"]["by_learning_lane"] == {
        "hard_exclude_evidence_only": 1,
        "source_repair_watch": 1,
        "v2_forward_paper": 1,
    }
    assert lanes["LLBG"]["counts_toward_core_strategy_pnl"] is True
    assert lanes["NZWN"]["learning_lane"] == "source_repair_watch"
    assert lanes["NZWN"]["learning_pressure"] == "day_spent_gate_learning"
    assert lanes["RJTT"]["learning_lane"] == "hard_exclude_evidence_only"
    assert lanes["RJTT"]["learning_pressure"] == "missed_repricing_learning"


def test_confirmed_lag_learning_appends_only_new_observations(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    sim = tmp_path / "sim.json"
    subtype = tmp_path / "subtype.json"
    ledger = tmp_path / "ledger.jsonl"
    state = tmp_path / "state.json"
    report = tmp_path / "report.json"
    report_md = tmp_path / "report.md"
    report_csv = tmp_path / "report.csv"
    write_json(live, {"rows": [live_row("LLBG")]})
    write_json(sim, {"rows": [simulator_row("LLBG")]})
    write_json(subtype, {"confirmed_lag_city_tiers": []})

    first = run_thermal_core_confirmed_lag_learning_audit(
        live_corridor_json=live,
        repricing_simulator_json=sim,
        subtype_audit_json=subtype,
        output_json=report,
        output_md=report_md,
        output_csv=report_csv,
        ledger_jsonl=ledger,
        state_json=state,
    )
    second = run_thermal_core_confirmed_lag_learning_audit(
        live_corridor_json=live,
        repricing_simulator_json=sim,
        subtype_audit_json=subtype,
        output_json=report,
        output_md=report_md,
        output_csv=report_csv,
        ledger_jsonl=ledger,
        state_json=state,
    )

    assert first["summary"]["appendable_observations"] == 1
    assert second["summary"]["appendable_observations"] == 0
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1


def test_confirmed_lag_learning_uses_simulator_rows_when_live_corridor_is_empty(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    sim = tmp_path / "sim.json"
    subtype = tmp_path / "subtype.json"
    state = tmp_path / "state.json"
    write_json(live, {"rows": []})
    write_json(
        sim,
        {
            "rows": [
                simulator_row(
                    "LFPB",
                    permission="watch_only",
                    reason="hard_corridor_blockers:review_verdict_not_confirmed_lag:shadow_only",
                    entry_price=0.22,
                    city="Paris",
                    thermal_core_corridor_blockers=["review_verdict_not_confirmed_lag:shadow_only"],
                )
            ]
        },
    )
    write_json(
        subtype,
        {
            "confirmed_lag_city_tiers": [
                {
                    "icao": "LFPB",
                    "city_tier": "v2_whitelist",
                    "v2_paper_allowed": True,
                    "station_settlement_status": "v2_allowed_low_sample",
                    "re_admission_requirement": "keep isolated v2 paper",
                }
            ]
        },
    )

    payload = build_payload(
        live_corridor_json=live,
        repricing_simulator_json=sim,
        subtype_audit_json=subtype,
        state_json=state,
        generated_at_utc="2026-05-27T13:00:00+00:00",
    )

    assert payload["summary"]["live_confirmed_lag_rows"] == 0
    assert payload["summary"]["simulator_confirmed_lag_rows"] == 1
    assert payload["summary"]["observations"] == 1
    row = payload["rows"][0]
    assert row["icao"] == "LFPB"
    assert row["learning_lane"] == "v2_forward_paper"
    assert row["entry_price"] == 0.22
    assert row["learning_pressure"] == "review_gate_learning"


def test_confirmed_lag_learning_uses_candidate_generator_before_corridor(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    candidates = tmp_path / "candidates.json"
    sim = tmp_path / "sim.json"
    subtype = tmp_path / "subtype.json"
    state = tmp_path / "state.json"
    write_json(live, {"rows": []})
    candidate = live_row("EHAM")
    candidate.pop("thermal_core_corridor_price")
    candidate["candidate_yes_price"] = 0.065
    write_json(candidates, {"rows": [candidate]})
    write_json(sim, {"rows": []})
    write_json(
        subtype,
        {
            "confirmed_lag_city_tiers": [
                {
                    "icao": "EHAM",
                    "city_tier": "v2_whitelist",
                    "v2_paper_allowed": True,
                    "station_settlement_status": "v2_allowed_low_sample",
                    "re_admission_requirement": "keep isolated v2 paper",
                }
            ]
        },
    )

    payload = build_payload(
        live_corridor_json=live,
        candidate_generator_json=candidates,
        repricing_simulator_json=sim,
        subtype_audit_json=subtype,
        state_json=state,
        generated_at_utc="2026-05-27T13:00:00+00:00",
    )

    assert payload["summary"]["candidate_confirmed_lag_rows"] == 1
    assert payload["summary"]["observations"] == 1
    assert payload["rows"][0]["icao"] == "EHAM"
    assert payload["rows"][0]["learning_lane"] == "v2_forward_paper"
    assert payload["rows"][0]["entry_price"] == 0.065
    assert payload["rows"][0]["entry_price_band"] == 0.05
