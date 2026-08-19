from work.build_city_dna_audit_v1 import build


def case(case_id, city, station, date, graph, opportunity, repair="", actual=False):
    return {
        "id": case_id,
        "city": city,
        "station_icao": station,
        "market_date": date,
        "market_microstructure": {"entry": "timestamped executable bid ask depth"},
        "outcome": {
            "observed_graph": graph,
            "opportunity_status": opportunity,
            "repair_test_status": repair,
            "actual_cycle_position_31c": actual,
            "official_status": "awaiting_official_resolution",
        },
    }


def test_repeated_executable_miss_becomes_problem_edge_without_profit_claim():
    control = {
        "cases": [
            case("a", "Alpha", "TEST", "2026-08-17", "leader flip then collapse", "causal executable YES31 window missed", "lifecycle bridge weakened"),
            case("b", "Alpha", "TEST", "2026-08-18", "adjacent buckets crossed", "executable exact bucket missed", "replacement lifecycle contradicted"),
        ]
    }
    learning = {"cities": {"Alpha": {"positions": 99, "closed_official": 20, "learning_ready": 12, "wins": 19, "losses": 1, "hold_pnl_usd": 500}}}
    payload = build(control, learning=learning)
    row = payload["rows"][0]
    assert row["primary_class"] == "PROBLEM_EDGE_NOT_CONVERTED"
    assert row["evidence_grade"] == "PROVEN"
    assert row["executable_miss_cases"] == 2
    assert "EDGE_CANDIDATE" in row["traits"]
    assert row["learning"]["hold_pnl_usd_raw_non_deduplicated"] == 500
    assert "cannot promote" in row["learning"]["warning"]
    assert row["decision_influence"] is False
    assert row["live_order_allowed"] is False


def test_repeated_capture_becomes_edge_and_city_emoji_joins_learning():
    control = {
        "cases": [
            case("a", "Beta", "BETA", "2026-08-17", "YES31 rose after reprice", "captured and executable", actual=True),
            case("b", "Beta", "BETA", "2026-08-18", "YES32 jump", "captured and executable", actual=True),
        ]
    }
    learning = {"cities": {"Beta 🇳🇿": {"positions": 3, "closed_official": 2, "learning_ready": 2, "wins": 1, "losses": 1, "hold_pnl_usd": 0}}}
    row = build(control, learning=learning)["rows"][0]
    assert row["primary_class"] == "EDGE"
    assert row["executable_capture_cases"] == 2
    assert row["learning"]["positions_raw"] == 3


def test_single_chart_without_causal_execution_stays_partial_base():
    control = {"cases": [case("a", "Gamma", "GAMM", "2026-08-18", "price rose vertically", "winner visible only with hindsight")]}
    row = build(control)["rows"][0]
    assert row["primary_class"] == "NO_EVIDENCE"
    assert row["evidence_grade"] == "PARTIAL"
    assert row["executable_capture_cases"] == 0
    assert row["executable_miss_cases"] == 0


def test_source_and_movement_inputs_add_traits_but_do_not_enable_decisions():
    control = {"cases": [case("a", "Delta", "DELT", "2026-08-18", "false leader collapsed", "source authority gap", "source quarantine supported")]}
    movement = {"schema_version": "city_market_movement_profile_v1", "rows": [{"icao": "DELT", "city": "Delta", "local_date": "2026-08-18", "movement_class": "high_reversal_day", "leader_bucket_switches": 8, "max_single_bucket_mark_move": 0.8}]}
    row = build(control, movement_payloads=[movement])["rows"][0]
    assert "NOISY_REVERSAL_PRONE" in row["traits"]
    assert row["movement_profiles"][0]["leader_bucket_switches"] == 8
    assert row["decision_influence"] is False


def test_wrong_actual_bucket_does_not_count_as_executable_capture():
    control = {
        "cases": [
            case(
                "wrong",
                "Epsilon",
                "EPSI",
                "2026-08-18",
                "YES12 repriced",
                "correct YES12 rejected; executable wrong YES13 captured",
                "adaptive bridge coverage gap found",
                actual=True,
            )
        ]
    }
    row = build(control)["rows"][0]
    assert row["paper_capture_cases"] == 1
    assert row["executable_capture_cases"] == 0
    assert row["lifecycle_gap_cases"] == 1
