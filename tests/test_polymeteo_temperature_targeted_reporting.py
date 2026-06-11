from scripts.polymeteo_temperature_targeted_reporting import (
    build_intervention_proposals,
    build_signal_root_cause_audit,
    parse_signal_timestamp,
    regression_tests_to_add,
    rejected_interventions,
    render_table,
)


def _mean(values):
    values = [value for value in values if value is not None]
    if not values:
        return None
    return sum(values) / len(values)


def test_parse_signal_timestamp_reads_json_timestamp():
    parsed = parse_signal_timestamp('{"timestamp_utc":"2026-04-15T10:30:00Z"}')
    assert parsed is not None
    assert parsed.isoformat() == "2026-04-15T10:30:00+00:00"


def test_build_signal_root_cause_audit_counts_last_beats_best():
    rows = [
        {
            "actual_contract": "24",
            "best_signal_contract_effective": "23",
            "last_signal_contract_effective": "24",
            "best_signal_edge_effective": 0.12,
            "last_signal_edge_effective": 0.08,
            "lastsignal": '{"timestamp_utc":"2026-04-15T10:40:00Z"}',
            "bestsignal": '{"timestamp_utc":"2026-04-15T10:20:00Z"}',
            "boundary_risk_status": "high",
            "nowcast_status": "high",
            "consensus_status": "local_hotspot",
            "runtime_quality_proxy": "degraded_proxy",
        }
    ]
    audit = build_signal_root_cause_audit(rows, mean_func=_mean)
    assert audit["n"] == 1
    assert audit["best_higher_edge_but_worse_n"] == 1
    assert audit["breakdown"]["boundary_risk_status"][0] == ("high", 1)


def test_reporting_policy_lists_remain_available():
    assert build_intervention_proposals()[0]["name"] == "anti_overforecast"
    assert any("grid search" in item for item in rejected_interventions())
    assert any("walk-forward split" in item for item in regression_tests_to_add())


def test_render_table_returns_markdown_and_empty_fallback():
    assert render_table(["A"], []) == "_нет данных_"
    table = render_table(["A", "B"], [[1, 2]])
    assert "| A | B |" in table
    assert "| 1 | 2 |" in table
