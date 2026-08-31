import json
from pathlib import Path

from core.source_divergence_shadow_v1 import (
    advance_event, build_report, comparison_semantics, fast_source_identity, new_state,
    open_event, seal_state, source_identities, validate_state,
)
from work.run_source_divergence_shadow_v1 import capture, compact_terminal_events, run


def contract():
    return {
        "schema_version": "source_divergence_shadow_contract_v1",
        "contract_id": "test", "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "activated_at_utc": "2026-08-25T15:00:00Z",
        "mode": "SHADOW_ONLY_FAST_VS_AUTHORITATIVE", "fast_provider": "WU",
        "safety": {key: False for key in (
            "transition_v2_influence", "main_reached_mutations", "main_owner_mutations",
            "main_position_mutations", "main_pnl_influence", "live_trading_enabled",
            "real_orders_enabled", "production_risk_enabled", "telegram_sent")},
    }


def authority(value=36):
    return {"station": "OEJN", "city": "Jeddah", "local_date": "2026-08-25",
            "event_slug": "highest-temperature-in-jeddah-on-august-25-2026", "market_unit": "C",
            "source_authority": {"intraday_identity_status": "PROVEN", "intraday_station": "OEJN",
                "intraday_local_date": "2026-08-25", "intraday_native_unit": "C",
                "intraday_station_day_max_native": value, "retained_high_water_identity_proven": True}}


def fast():
    return {"station": "OEJN", "market_date": "2026-08-25", "native_unit": "C",
            "source": "weather.com/Wunderground current API", "effective_local_day_max_native": 37,
            "effective_local_day_max_first_seen_utc": "2026-08-25T15:01:00Z",
            "observed_at_utc": "2026-08-25T15:01:00Z", "obs_epoch": 1787670060}


def source_contract():
    return {"icao": "OEJN", "local_date": "2026-08-25", "market_unit": "C",
            "event_slug": "highest-temperature-in-jeddah-on-august-25-2026",
            "event_url": "https://polymarket.com/event/jeddah", "contract_hash": "abc",
            "settlement_identity_ready": True, "settlement_identity_status": "MATCH",
            "declared_station_code": "OEJN", "polymarket_resolution_family": "NOAA_WRH",
            "resolution_table_or_field": "Temp", "configured_timezone": "Asia/Riyadh",
            "passport_bucket_rule": "reported_whole_degree"}


def test_identity_and_lifecycle_are_shadow_only():
    assert source_identities(fast(), authority(), source_contract())[0] == "PROVEN"
    missing_clock = dict(fast())
    missing_clock.pop("obs_epoch")
    assert fast_source_identity(
        missing_clock, station="OEJN", local_date="2026-08-25", unit="C",
    )[0] == "FAST_SOURCE_IDENTITY_UNPROVEN"
    bad = dict(source_contract(), local_date="2026-08-24")
    assert source_identities(fast(), authority(), bad)[0] == "SOURCE_IDENTITY_UNPROVEN"
    bad_rounding = dict(source_contract(), passport_bucket_rule="one_decimal_floor")
    assert comparison_semantics(fast(), authority(), bad_rounding)[0] == "VALUE_SEMANTICS_UNPROVEN"
    books = [{"bucket": value, "token_id": str(value), "book_hash": str(value)} for value in (36, 37, 38)]
    event = open_event(fast=fast(), authority=authority(), source_contract=source_contract(),
                       snapshots=books, opened_at_utc="2026-08-25T15:02:00Z")
    assert event["status"] == "SOURCE_DIVERGENCE_OPEN"
    confirmed = advance_event(event, authority(37), books,
                              observed_at_utc="2026-08-25T15:06:00Z")
    assert confirmed["status"] == "SOURCE_DIVERGENCE_CONFIRMED"
    assert confirmed["fast_lead_seconds"] == 300
    assert confirmed["market_reaction"]["fast_window_seconds"] == 300
    assert confirmed["trading_mutations"] == 0


def write(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_runner_opens_exact_three_bucket_atomic_shadow(tmp_path: Path):
    paths = {name: tmp_path / name for name in (
        "wu.json", "authority.json", "source.json", "contract.json", "state.json",
        "receipts.jsonl", "lifecycle.jsonl", "latest.json", "daily.md")}
    write(paths["wu.json"], {"stations": {"OEJN": fast()}})
    write(paths["authority.json"], {"rows": [authority()]})
    write(paths["source.json"], {"rows": [source_contract()]})
    write(paths["contract.json"], contract())
    event = {"markets": [{"groupItemTitle": f"{value}°C", "question": str(value),
                           "conditionId": f"c{value}", "clobTokenIds": [f"t{value}", f"n{value}"]}
                          for value in (36, 37, 38)]}
    def book(token):
        return {"bids": [{"price": "0.2", "size": "10"}],
                "asks": [{"price": "0.3", "size": "8"}],
                "min_order_size": "5", "tick_size": "0.01", "timestamp": "1"}
    report = run(
        wu_current_path=paths["wu.json"], authority_audit_path=paths["authority.json"],
        source_contract_path=paths["source.json"], contract_path=paths["contract.json"],
        state_path=paths["state.json"], receipt_journal=paths["receipts.jsonl"],
        lifecycle_journal=paths["lifecycle.jsonl"], report_path=paths["latest.json"],
        daily_report_path=paths["daily.md"], recorded_at_utc="2026-08-25T15:02:00Z",
        event_fetcher=lambda slug: event, book_fetcher=book)
    assert report["event_count"] == 1
    assert report["diagnostic_event_count"] == 0
    assert report["trading_mutations"] == 0
    state = json.loads(paths["state.json"].read_text())
    validate_state(state, contract())
    row = next(iter(state["events"].values()))
    assert {book["bucket"] for book in row["snapshots"][0]["books"]} == {36, 37, 38}
    assert all(book["best_ask"] == 0.3 for book in row["snapshots"][0]["books"])

    later_fast = dict(fast(), effective_local_day_max_native=38,
                      effective_local_day_max_first_seen_utc="2026-08-25T15:03:00Z",
                      observed_at_utc="2026-08-25T15:03:00Z", obs_epoch=1787670180)
    write(paths["wu.json"], {"stations": {"OEJN": later_fast}})
    report = run(
        wu_current_path=paths["wu.json"], authority_audit_path=paths["authority.json"],
        source_contract_path=paths["source.json"], contract_path=paths["contract.json"],
        state_path=paths["state.json"], receipt_journal=paths["receipts.jsonl"],
        lifecycle_journal=paths["lifecycle.jsonl"], report_path=paths["latest.json"],
        daily_report_path=paths["daily.md"], recorded_at_utc="2026-08-25T15:04:00Z",
        event_fetcher=lambda slug: event, book_fetcher=book)
    assert report["event_count"] == 1
    state = json.loads(paths["state.json"].read_text())
    row = next(iter(state["events"].values()))
    assert len(row["fast_updates"]) == 1
    assert row["fast_updates"][0]["proof_case_created"] is False


def test_state_integrity_rejects_mutation():
    state = new_state(contract())
    validate_state(state, contract())
    state["events"]["bad"] = {}
    try:
        validate_state(state, contract())
    except ValueError as exc:
        assert str(exc) == "SOURCE_DIVERGENCE_SHADOW_STATE_INVALID"
    else:
        raise AssertionError("mutated state accepted")


def test_exact_three_book_capture_preserves_market_order_and_fails_closed():
    markets = [
        {"bucket": value, "yes_token_id": f"t{value}", "condition_id": f"c{value}"}
        for value in (36, 37, 38)
    ]

    def book(token):
        return {
            "asset_id": token,
            "bids": [{"price": "0.2", "size": "10"}],
            "asks": [{"price": "0.3", "size": "8"}],
            "min_order_size": "5", "tick_size": "0.01", "timestamp": "1",
        }

    rows = capture(markets, now="2026-08-25T15:02:00Z", book_fetcher=book)
    assert [row["bucket"] for row in rows] == [36, 37, 38]
    assert [row["token_id"] for row in rows] == ["t36", "t37", "t38"]

    def broken(token):
        if token == "t37":
            raise RuntimeError("book unavailable")
        return book(token)

    try:
        capture(markets, now="2026-08-25T15:02:00Z", book_fetcher=broken)
    except RuntimeError as exc:
        assert str(exc) == "book unavailable"
    else:
        raise AssertionError("partial exact-book set was accepted")


def test_pre_gap_event_is_not_counted_as_proof():
    report = build_report({"events": {
        "old": {"station": "MPMG", "local_date": "2026-08-25",
                "status": "SOURCE_DIVERGENCE_PENDING", "proof_eligible": False}
    }}, generated_at_utc="2026-08-25T15:10:00Z")
    assert report["event_count"] == 0
    assert report["diagnostic_event_count"] == 1


def test_terminal_event_compaction_is_lossless_and_idempotent(tmp_path: Path):
    books = [{"bucket": value, "token_id": str(value), "book_hash": str(value)}
             for value in (36, 37, 38)]
    event = open_event(
        fast=fast(), authority=authority(), source_contract=source_contract(),
        snapshots=books, opened_at_utc="2026-08-25T15:02:00Z",
    )
    event = advance_event(
        event, authority(37), books, observed_at_utc="2026-08-25T15:06:00Z",
    )
    event = advance_event(
        event, authority(37), books, observed_at_utc="2026-08-25T15:22:00Z",
    )
    assert event["post_confirmation_complete"] is True
    original = json.loads(json.dumps(event))
    state = {"events": {event["event_id"]: event}}

    first = compact_terminal_events(state, tmp_path / "archive")
    compact = state["events"][event["event_id"]]
    archive = compact["terminal_event_archive"]

    assert first["archived_terminal_events"] == 1
    assert first["hot_state_bytes_removed"] >= 0
    assert len(compact["snapshots"]) == 1
    assert compact["snapshots"][0]["checkpoint"] == "FAST_OPEN"
    assert archive["archived_snapshot_count"] == 2
    import gzip
    with gzip.open(archive["path"], "rt", encoding="utf-8") as handle:
        assert json.load(handle) == original
    second = compact_terminal_events(state, tmp_path / "archive")
    assert second["archived_terminal_events"] == 0
    assert second["already_compact_terminal_events"] == 1
