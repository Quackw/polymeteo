from work.audit_transition_reached_multi_degree_v1 import audit


def request(request_id: str, previous: float, new: float, unit: str = "C") -> dict:
    return {
        "request_id": request_id, "station": "TEST", "city": "Test",
        "local_date": "2026-08-25", "previous_max_native": previous,
        "new_max_native": new, "native_unit": unit,
        "observed_at_utc": "2026-08-25T10:00:00Z", "station_timezone": "UTC",
    }


def test_audit_counts_gaps_once_and_never_applies_exclusion() -> None:
    report = audit(
        requests=[request("one", 17, 18), request("two", 17, 19), request("two", 17, 19), request("three", 17, 20), request("four", 17, 22)],
        cards=[], paper_state={}, exclusions={}, phases={"two": "BEFORE_EXPECTED_WINDOW"},
    )
    assert report["multi_degree_request_count"] == 3
    assert report["delta_counts"] == {"+2": 1, "+3": 1, "+4+": 1}
    assert report["correct_target_differs_from_stale_previous_plus_one_count"] == 3
    assert report["safety"]["proof_exclusions_applied"] is False


def test_audit_flags_wrong_paper_target_but_does_not_rewrite_it() -> None:
    cards = [{
        "canary_card_id": "card-1",
        "stages": {"exact_next": {"evidence": {"bucket_label": "18"}}},
    }]
    state = {"positions": {"position-1": {
        "position_id": "position-1", "card_id": "card-1",
        "source_request_id": "gap", "station": "TEST", "local_date": "2026-08-25",
    }}}
    report = audit(
        requests=[request("gap", 17, 19)], cards=cards, paper_state=state,
        exclusions={"positions": []}, phases={},
    )
    assert report["wrong_target_paper_position_count"] == 1
    assert report["proof_exclusion_candidates"][0]["reason_code"] == "REACHED_GAP_PROOF_EXCLUSION_CANDIDATE"
    assert report["proof_exclusion_candidates"][0]["automatic_exclusion_applied"] is False
    assert report["safety"]["paper_state_changed"] is False
