from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from core.free_market_model_v2 import (VARIANTS, book_scenario, build, expected_times,
    fingerprint, interval_probability, station_components, utc)
from work.run_free_market_model_v2 import CODE_PATHS, init_db, outcomes, persist, run, score

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-09-07T21:00:00+00:00"


def sample():
    policy = json.loads((ROOT/"config/free_market_model_v2.json").read_text())
    stations = [{"icao": "TEST", "tz": "UTC", "lat": 0, "lon": 0}]
    plan = {"stations": stations}
    cycle, day = "2026-09-07T12:00:00+00:00", "2026-09-08"
    direct_rows, aligned_rows = [], []
    for model, bias in [("gfs", 0), ("icon", 1), ("icon_eu", 1), ("ifs", 2), ("aifs", 2)]:
        curve = [dict(valid_at_utc=f"{day}T{h:02d}:00:00+00:00", received_at_utc="2026-09-07T20:00:00+00:00",
                      temperature_c=20+bias+(5 if h == 14 else 0)) for h in range(24)]
        base = dict(station="TEST", model=model, timezone="UTC", local_date=day, cycle_utc=cycle,
                    available_at_utc="2026-09-07T20:00:00+00:00")
        if model in {"gfs", "icon", "icon_eu"}:
            direct_rows.append(dict(base, curve=curve, hourly_day_complete=True, sampled_tmax_c=25+bias))
        selected = curve[::6]
        aligned_rows.append(dict(base, curve=selected, sampling_day_complete=True, sampled_tmax_c=20+bias))
    base = dict(status="ok", scope_sha256=fingerprint(stations), shadow_only=True,
                decision_influence=False, live_trading_allowed=False, cycle_utc=cycle,
                completed_at_utc="2026-09-07T20:00:00+00:00")
    direct = dict(base, schema_version="free_forecast_shadow_v1", rows=direct_rows)
    aligned = dict(base, schema_version="free_forecast_aligned_v1", rows=aligned_rows)
    quotes = []
    for label, low, high in [("low", None, 25.5), ("exact", 25.5, 26.5), ("high", 26.5, None)]:
        for side in ("YES", "NO"):
            quotes.append(dict(token_id=label+side, condition_id=label, side=side, bucket_label=label,
                bucket_interval_c=dict(low=low, high=high), captured_at_utc=NOW, capture_generation_id="g1",
                fetch_status="ok", best_bid=.3, best_ask=.4, asks_top=[dict(price=.4, size=50)]))
    event = dict(icao="TEST", local_date=day, event_slug="test", capture_generation_id="g1", market_ladder=quotes,
                 weather={}, probability_surface={"rows": []})
    passport = dict(capture_generation_id="g1", captured_at_utc=NOW, generated_at_utc=NOW, events=[event])
    return direct, aligned, passport, plan, policy, NOW


def test_end_to_end_mass_complements_family_weights_and_nonexecution():
    result = build(*sample())
    event = result["events"][0]
    assert result["summary"]["contracts"] == 6
    assert event["probability_mass_by_variant"] == pytest.approx(dict.fromkeys(VARIANTS, 1))
    for variant in VARIANTS:
        rows = event["contracts"]
        for i in range(0, 6, 2):
            assert rows[i]["probabilities"][variant] + rows[i+1]["probabilities"][variant] == pytest.approx(1)
    components = event["variants"]["full"]["components"]
    for family in ["ecmwf", "noaa", "dwd"]:
        assert sum(c["weight"] for c in components if c["family"] == family) == pytest.approx(1/3)
    assert event["observations_used"] is False
    assert all(not c["execution"]["actual_fill"] for c in event["contracts"])
    assert all(c["decision"] == "RESEARCH_ONLY_UNCALIBRATED" for c in event["contracts"])


def test_identical_icon_eu_does_not_double_dwd_weight():
    args = sample()
    before = build(*args)["events"][0]["variants"]["full"]["mean_c"]
    for payload in args[:2]:
        payload["rows"] = [r for r in payload["rows"] if r["model"] != "icon_eu"]
    after = build(*args)["events"][0]["variants"]["full"]["mean_c"]
    assert after == pytest.approx(before)


def test_source_ablation_removes_sampling_correction_dependency():
    args = sample()
    before = build(*args)["events"][0]["variants"]["without_noaa"]
    for payload in args[:2]:
        for row in payload["rows"]:
            if row["model"] == "gfs":
                for p in row["curve"]:
                    if utc(p["valid_at_utc"]).hour == 14:
                        p["temperature_c"] += 20
                row["sampled_tmax_c"] = max(p["temperature_c"] for p in row["curve"])
    after = build(*args)["events"][0]["variants"]["without_noaa"]
    assert after == before


def test_sampling_correction_is_visible_and_separately_tested():
    event = build(*sample())["events"][0]
    assert event["variants"]["full"]["mean_c"] > event["variants"]["without_sampling_adjustment"]["mean_c"]
    assert [c["sampling_adjustment_c"] for c in event["variants"]["full"]["components"] if c["family"] == "ecmwf"] == [5, 5]


@pytest.mark.parametrize("mutation", ["future", "cycle", "scope", "nan", "duplicate", "partial", "missing_hour"])
def test_invalid_forecast_never_becomes_available_probability(mutation):
    args = sample()
    if mutation == "future":
        args[0]["completed_at_utc"] = "2026-09-08T21:00:00+00:00"
    elif mutation == "cycle":
        args[1]["cycle_utc"] = "2026-09-07T06:00:00+00:00"
    elif mutation == "scope":
        args[0]["scope_sha256"] = "bad"
    elif mutation == "nan":
        args[0]["rows"][0]["curve"][0]["temperature_c"] = float("nan")
    elif mutation == "duplicate":
        args[0]["rows"].append(deepcopy(args[0]["rows"][0]))
    elif mutation == "partial":
        args[0]["rows"][0]["hourly_day_complete"] = False
    else:
        args[0]["rows"][0]["curve"].pop()
    try:
        result = build(*args)
    except ValueError:
        return
    assert result["summary"]["contracts"] == 0


@pytest.mark.parametrize("mutation", ["overlap", "gap", "tail", "token", "generation"])
def test_broken_market_mapping_is_rejected(mutation):
    args = sample()
    event = args[2]["events"][0]
    if mutation in {"overlap", "gap"}:
        event["market_ladder"][2]["bucket_interval_c"]["low"] += -1 if mutation == "overlap" else 1
    elif mutation == "tail":
        event["market_ladder"][0]["bucket_interval_c"]["low"] = 0
    elif mutation == "token":
        event["market_ladder"][1]["token_id"] = event["market_ladder"][0]["token_id"]
    else:
        event["capture_generation_id"] = "wrong"
    assert build(*args)["summary"]["contracts"] == 0


def test_paused_stations_are_not_seen_by_model():
    args = sample()
    args[2]["events"][0]["icao"] = "ZSJN"
    args[3]["stations"].append({"icao": "ZSJN", "tz": "UTC"})
    assert build(*args)["events"] == []


def test_fahrenheit_rounding_restores_only_native_boundaries():
    args = sample()
    event = args[2]["events"][0]
    event.update(market_unit="F", bucket_rule="nearest_integer")
    intervals = [(None, 25.277778), (25.277778, 26.388889), (26.388878, None)]
    for i, (low, high) in enumerate(intervals):
        for quote in event["market_ladder"][i*2:i*2+2]:
            quote["bucket_interval_c"] = dict(low=low, high=high)
    built = build(*args)["events"][0]
    assert built["status"] == "forecast_probability_available"
    assert built["probability_mass_by_variant"] == pytest.approx(dict.fromkeys(VARIANTS, 1))
    assert built["contracts"][-1]["quote"]["bucket_interval_c"]["low"] == 26.388878
    assert built["contracts"][-1]["interval_c"]["low"] == pytest.approx((79.5-32)*5/9)
    event["market_ladder"][-1]["bucket_interval_c"]["low"] += .001
    assert build(*args)["events"][0]["status"] == "unavailable"


def test_local_day_dst_and_half_hour_offsets():
    from zoneinfo import ZoneInfo
    assert len(expected_times("2026-03-08", ZoneInfo("America/New_York"), 1)) == 23
    assert len(expected_times("2026-11-01", ZoneInfo("America/New_York"), 1)) == 25
    result = expected_times("2026-09-08", ZoneInfo("Asia/Kolkata"), 1)
    assert len(result) == 24
    assert min(result).isoformat() == "2026-09-07T19:00:00+00:00"


def test_book_depth_fees_and_stale_quote_are_distinct():
    args = sample()
    quote = args[2]["events"][0]["market_ladder"][0]
    quote["asks_top"] = [dict(price=.4, size=5), dict(price=.6, size=5)]
    result = book_scenario(quote, .8, utc(NOW), "g1", args[4])
    assert result["simulated_shares"] == 10
    assert result["simulated_cost_usd"] == 5
    assert result["gross_expected_pnl_usd"] == 3
    assert result["fee_scenario_usd"] == pytest.approx(.12)
    assert result["actual_fee_status"] == "unknown"
    assert result["order_admissibility"] == "not_proven"
    stale = book_scenario(quote, .8, utc(NOW)+timedelta(seconds=121), "g1", args[4])
    assert stale["status"] == "unavailable"
    assert stale["gross_expected_pnl_usd"] is None


def test_resolution_requires_final_status_and_conflicts_are_quarantined():
    market = dict(closed=True, umaResolutionStatus="resolved", closedTime="2026-09-09T01:00:00Z",
                  conditionId="exact", clobTokenIds='["exactYES","exactNO"]', outcomePrices='["1","0"]')
    payload = {"e": {"event": {"slug": "test", "markets": [market]}}}
    labels, errors = outcomes(payload, utc("2026-09-10T00:00:00Z"))
    assert len(labels) == 2 and not errors
    market["umaResolutionStatus"] = "proposed"
    assert outcomes(payload, utc("2026-09-10T00:00:00Z"))[0] == {}
    market["umaResolutionStatus"] = "resolved"
    payload["e"]["event"]["markets"].append(dict(market, outcomePrices='["0","1"]'))
    labels, errors = outcomes(payload, utc("2026-09-10T00:00:00Z"))
    assert not labels and errors["conflicting_token_outcome"] == 2


def test_first_seen_ledger_is_immutable_and_scores_only_later_matching_outcomes():
    args = sample()
    result = build(*args)
    db = sqlite3.connect(":memory:")
    init_db(db, "model1", args[4], utc(NOW))
    assert persist(db, result, {"fixture": b"{}"}, utc(NOW)) == 6
    original = db.execute("SELECT body FROM cases ORDER BY id").fetchall()
    result["events"][0]["contracts"][0]["probabilities"]["full"] = .999
    assert persist(db, result, {"fixture": b'{"changed":true}'}, utc(NOW)+timedelta(minutes=1)) == 0
    assert original == db.execute("SELECT body FROM cases ORDER BY id").fetchall()
    truth = {"exactYES": dict(payout=1., settled_at_utc="2026-09-09T01:00:00Z", condition_id="exact", event_slug="test")}
    report = score(db, truth, utc("2026-09-10T00:00:00Z"))
    assert report["scored_cases"] == 1
    assert len(report["metrics"]) == 12  # five variants + midpoint, overall + station
    assert all(r["station_days"] == 1 for r in report["metrics"])
    assert {r["station"] for r in report["metrics"]} == {"ALL", "TEST"}
    assert all(r["paired_brier"]["delta_full"]["mean"] == 0 for r in report["metrics"] if r["variant"] == "full")
    truth["exactYES"]["condition_id"] = "wrong"
    assert score(db, truth, utc("2026-09-10T00:00:00Z"))["resolution_identity_or_time_rejected"] == 1
    with pytest.raises(ValueError, match="model_changed"):
        init_db(db, "model2", args[4], utc(NOW))


def test_production_flags_cannot_be_enabled():
    args = sample()
    args[4]["decision_influence"] = True
    with pytest.raises(ValueError, match="invalid_shadow_policy"):
        build(*args)


def test_runner_archives_replayable_inputs_and_separates_offline_identity(tmp_path):
    direct, aligned, passport, plan, policy, now = sample()
    root, inputs, output = tmp_path/"root", tmp_path/"inputs", tmp_path/"output"
    (root/"config").mkdir(parents=True)
    inputs.mkdir()
    for path in CODE_PATHS:
        target = root/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT/path).read_bytes())
    (root/CODE_PATHS[0]).write_text("# Unexecuted code beside the data must not define identity.\n")
    (root/"config/free_forecast_plan_v1.json").write_text(json.dumps(plan))
    (root/"config/free_market_model_v2.json").write_text(json.dumps(policy))
    direct_raw = json.dumps(direct).encode()
    aligned["base_payload_sha256"] = hashlib.sha256(direct_raw).hexdigest()
    (inputs/"direct.json").write_bytes(direct_raw)
    for key, payload in (("aligned", aligned), ("passport", passport), ("settlements", {})):
        (inputs/(key+".json")).write_text(json.dumps(payload))
    first = run(root, output, now, inputs)
    second = run(root, output, now, inputs)
    assert first["new_cases"] == 6 and second["new_cases"] == 0
    assert first["events"] == second["events"]
    assert first["evaluation_mode"] == "offline_replay_not_prospective"
    assert first["code_identity"][CODE_PATHS[0]] == hashlib.sha256((ROOT/CODE_PATHS[0]).read_bytes()).hexdigest()
    with sqlite3.connect(output/"evidence.sqlite") as db:
        saved = {sha: gzip.decompress(body) for sha, body in db.execute("SELECT sha,body FROM inputs")}
        assert len(saved) == 5
        assert all(hashlib.sha256(raw).hexdigest() == sha for sha, raw in saved.items())
        archived = {k: json.loads(saved[sha]) for k, sha in first["input_sha256"].items()}
    replay = build(archived["direct"], archived["aligned"], archived["passport"],
                   archived["plan"], archived["policy"], now)
    assert replay["events"] == first["events"]
    with pytest.raises(ValueError, match="explicit_time_requires_offline"):
        run(root, tmp_path/"invalid", now)
    policy["component_sigma_c"] = 2
    (root/"config/free_market_model_v2.json").write_text(json.dumps(policy))
    with pytest.raises(ValueError, match="model_changed_use_new"):
        run(root, output, now, inputs)
