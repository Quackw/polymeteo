from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_trade_blocker_action_audit import build_payload, run_thermal_core_trade_blocker_action_audit


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_action_audit_splits_blockers_into_lanes(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    micro = tmp_path / "micro.json"
    strict = tmp_path / "strict.json"
    write_json(
        live,
        {
            "rows": [
                {
                    "icao": "LFPB",
                    "city": "Paris",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "thermal_core_corridor_price": 0.08,
                    "thermal_core_corridor_blockers": [
                        "missing_side_token_id",
                        "model_spread_too_wide:3.20c>2.50c",
                        "review_verdict_not_operator_review:shadow_only",
                    ],
                },
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "thermal_core_corridor_price": 0.46,
                    "thermal_core_corridor_blockers": ["no_price_above_live_cap:0.460>0.220"],
                },
            ]
        },
    )
    write_json(micro, {"rows": []})
    write_json(strict, {"current_rows": []})

    payload = build_payload(live_corridor_json=live, micro_corridor_json=micro, strict_readiness_json=strict)

    assert payload["summary"]["by_action_lane"]["fix_technical"] == 1
    assert payload["summary"]["by_action_lane"]["keep_protection"] == 1
    assert payload["summary"]["by_action_lane"]["soften_after_evidence"] == 1
    assert payload["summary"]["by_action_lane"]["wait_market"] == 1
    assert payload["summary"]["post_peak_upper_no_model_disagreement_blockers"] == 1


def test_action_audit_reads_micro_and_strict_current_rows(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    micro = tmp_path / "micro.json"
    strict = tmp_path / "strict.json"
    write_json(live, {"rows": []})
    write_json(
        micro,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "candidate_no_price": 0.39,
                    "corridor_blockers": ["source_audit_source_conflict"],
                }
            ]
        },
    )
    write_json(
        strict,
        {
            "current_rows": [
                {
                    "icao": "NZWN",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "candidate_no_price": 0.0,
                    "blockers": ["price_below_tick:0.000<0.010"],
                }
            ]
        },
    )

    payload = build_payload(live_corridor_json=live, micro_corridor_json=micro, strict_readiness_json=strict)

    assert payload["summary"]["by_issue"]["source_conflict"] == 1
    assert payload["summary"]["by_issue"]["price_too_late_or_unfillable"] == 1
    assert payload["summary"]["by_report"]["upper_no_micro_live_corridor"] == 1
    assert payload["summary"]["by_report"]["post_peak_strict_readiness"] == 1


def test_action_audit_classifies_late_window_and_missing_fresh_price() -> None:
    payload = build_payload(
        live_corridor_json=Path("/missing-live.json"),
        micro_corridor_json=Path("/missing-micro.json"),
        strict_readiness_json=Path("/missing-strict.json"),
    )
    assert payload["summary"]["rows"] == 0

    from scripts.thermal_core_trade_blocker_action_audit import issue_from_blocker

    assert issue_from_blocker("active_window_too_late:post_peak_upper_NO:18.10>17.83")[0] == "time_or_phase"
    assert issue_from_blocker("missing_fresh_side_price")[0] == "market_mechanics"


def test_action_audit_writes_outputs(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    micro = tmp_path / "micro.json"
    strict = tmp_path / "strict.json"
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"
    output_csv = tmp_path / "out.csv"
    write_json(live, {"rows": [{"icao": "KLAX", "label": "post_peak_upper_NO", "blockers": ["missing_side_token_id"]}]})
    write_json(micro, {"rows": []})
    write_json(strict, {"current_rows": []})

    payload = run_thermal_core_trade_blocker_action_audit(
        live_corridor_json=live,
        micro_corridor_json=micro,
        strict_readiness_json=strict,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["rows"] == 1
    assert output_json.exists()
    assert output_md.read_text(encoding="utf-8").startswith("# Thermal Core Trade Blocker Action Audit")
    assert "missing_side_token_id" in output_csv.read_text(encoding="utf-8")
