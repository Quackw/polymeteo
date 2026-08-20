from work import build_wu_source_reconciliation_v1 as module


def poll(temp=30, station="TEST", date="2026-08-19", location="TEST:9:XX"):
    return {"station": station, "local_date": date, "temp_native": temp, "native_unit": "C", "captured_at_utc": "2026-08-19T10:00:00Z", "source_query_location_id": location, "fetch_status": "ok"}


def inputs(*, history=30, official=30, observation_id="TEST", finalized=True):
    key = "TEST|2026-08-19"
    intraday = {"station_days": {key: {"expected_observation_id": observation_id, "normalized_observations": [{"temp_native": history, "observation_id": observation_id}]}}}
    closing = {"station_days": {key: {"finalized": finalized, "source_summary_max_native": history, "source_summary_unit": "C", "confirm_status": "finalized_confirmed"}}}
    closeouts = {"passports": {key: {"source_finalized": True, "official_daily_max_native": official, "settlement_source_observation_ids": [observation_id], "status": "PROVEN", "operational_station_query_identity": "location:TEST:9:XX", "settlement_source_identity_status": "PROVEN"}}}
    return intraday, closing, closeouts


def build(temp=30, **kwargs):
    intraday, closing, official = inputs(**kwargs)
    return module.build(polls=[poll(temp)], intraday=intraday, closing=closing, official=official, generated_at_utc="2026-08-20T00:00:00Z")


def status(payload):
    return payload["station_days"]["TEST|2026-08-19"]["status"]


def test_aligned_and_safety_contract():
    payload = build()
    assert status(payload) == "ALIGNED"
    assert payload["summary"]["health_status"] == "PROVEN"
    assert payload["safety"] == {
        "paper_only": True, "shadow_only": True, "decision_influence": False,
        "fail_open_for_paper_entry": True, "eligible_for_profit_proof": False,
        "orders_sent": False, "telegram_sent": False, "live_changed": False,
        "risk_changed": False,
    }


def test_missed_poll_and_source_correction_are_distinct():
    assert status(build(temp=29)) == "MISSED_POLL"
    assert status(build(temp=31)) == "SOURCE_CORRECTION"


def test_identity_mismatch_is_visible():
    intraday, closing, official = inputs(observation_id="OTHER")
    intraday["station_days"]["TEST|2026-08-19"]["expected_observation_id"] = "THIRD"
    official["passports"]["TEST|2026-08-19"]["settlement_source_observation_ids"] = ["THIRD"]
    payload = module.build(polls=[poll()], intraday=intraday, closing=closing, official=official)
    assert status(payload) == "IDENTITY_MISMATCH"


def test_declared_query_to_backend_observation_mapping_is_proven():
    intraday, closing, official = inputs(observation_id="45035")
    official["passports"]["TEST|2026-08-19"]["settlement_source_observation_ids"] = ["45035"]
    payload = module.build(polls=[poll()], intraday=intraday, closing=closing, official=official)
    row = payload["station_days"]["TEST|2026-08-19"]
    assert row["identity_status"] == "PROVEN"
    assert row["backend_identity_mapping_proven"] is True


def test_history_official_divergence_is_not_called_rounding():
    assert status(build(official=29)) == "HISTORY_OFFICIAL_DIVERGENCE"


def test_missing_final_history_is_waiting_not_failure():
    assert status(build(finalized=False)) == "AWAITING_FINAL_HISTORY"


def test_same_inputs_are_idempotent():
    first = build()
    second = build()
    assert first == second
