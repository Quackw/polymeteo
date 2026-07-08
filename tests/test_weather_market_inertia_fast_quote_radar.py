from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from scripts.weather_market_inertia_fast_quote_radar import build_payload, build_targets, run_weather_market_inertia_fast_quote_radar


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-29",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "brain_primary_bucket": 31,
        "preflip_candidate_market_no_price": 0.018,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "paper_timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
    }
    row.update(overrides)
    return row


def test_fast_quote_radar_records_cheap_no_snapshot(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(paper, {"rows": [paper_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            yes_token_id="yes-1",
            no_token_id="no-1",
            yes_price=0.982,
            no_price=0.018,
            best_yes_ask=0.983,
            best_no_ask=0.0185,
            pool_size=11.0,
            no_pool_size=4.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["cheap_no_visible_rows"] == 1
    assert payload["summary"]["rows_with_no_token"] == 1
    assert payload["summary"]["rows_with_no_depth"] == 1
    assert payload["summary"]["target_snapshot_examples"][0]["icao"] == "HKO"
    assert payload["summary"]["target_snapshot_examples"][0]["live_no_price"] == 0.0185
    assert payload["summary"]["target_snapshot_examples"][0]["has_no_token"] is True
    assert payload["rows"][0]["radar_status"] == "cheap_no_visible"
    assert payload["rows"][0]["entry_no_price"] == 0.0185


def test_fast_quote_radar_requires_live_no_ask_for_cheap_snapshot(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(paper, {"rows": [paper_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            yes_token_id="yes-1",
            no_token_id="no-1",
            yes_price=0.9995,
            no_price=0.0005,
            best_yes_ask=None,
            best_no_ask=None,
            pool_size=None,
            no_pool_size=None,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["cheap_no_visible_rows"] == 0
    assert payload["summary"]["by_radar_status"] == {"quote_missing": 1}
    assert payload["rows"][0]["entry_no_price"] is None
    assert payload["rows"][0]["no_price"] == 0.0005
    assert payload["rows"][0]["best_no_ask"] is None


def test_fast_quote_radar_filters_unknown_city_and_expensive_seed(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(icao="XXXX"),
                paper_row(preflip_candidate_market_no_price=0.2),
                paper_row(strategy_bucket=31),
            ]
        },
    )

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(status="missing", error="not fetched in unit test")

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["targets"] == 0
    assert payload["summary"]["rows"] == 0


def test_fast_quote_radar_can_probe_expensive_seed_diagnostics(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(icao="CYYZ", brain_primary_bucket=36, strategy_bucket=37, preflip_candidate_market_no_price=0.9985),
                paper_row(icao="HKO", brain_primary_bucket=31, strategy_bucket=32, preflip_candidate_market_no_price=0.018),
            ]
        },
    )

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id=f"no-{kwargs['icao']}",
            no_price=0.999 if kwargs["icao"] == "CYYZ" else 0.018,
            best_no_ask=0.999 if kwargs["icao"] == "CYYZ" else 0.018,
            no_pool_size=10.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
        include_expensive_seed_probes=True,
        expensive_probe_limit=1,
    )

    assert payload["summary"]["targets"] == 2
    assert payload["summary"]["by_target_source"] == {
        "expensive_seed_probe": 1,
        "targetable_seed": 1,
    }
    assert payload["summary"]["expensive_seed_probe_rows"] == 1
    expensive_row = next(row for row in payload["rows"] if row["icao"] == "CYYZ")
    assert expensive_row["radar_target_source"] == "expensive_seed_probe"
    assert expensive_row["seed_reject_reason"] == "seed_no_price_too_high"
    assert expensive_row["radar_status"] == "no_not_cheap_now"


def test_fast_quote_radar_prioritizes_near_reprice_probe_over_far_missing_seed(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    icao="HKO",
                    brain_primary_bucket=31,
                    strategy_bucket=32,
                    preflip_candidate_market_no_price=0.018,
                ),
                paper_row(
                    icao="SAEZ",
                    brain_primary_bucket=11,
                    strategy_bucket=16,
                    preflip_candidate_market_no_price=None,
                    entry_no_price=None,
                    entry_price_raw=None,
                ),
                paper_row(
                    icao="CYYZ",
                    brain_primary_bucket=36,
                    strategy_bucket=37,
                    preflip_candidate_market_no_price=0.84,
                ),
            ]
        },
    )

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id=f"no-{kwargs['icao']}",
            no_price=0.99,
            best_no_ask=0.99,
            no_pool_size=10.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
        max_targets=2,
        include_expensive_seed_probes=True,
        expensive_probe_limit=1,
    )

    assert [row["icao"] for row in payload["rows"]] == ["HKO", "CYYZ"]
    assert payload["summary"]["by_target_source"] == {
        "expensive_seed_probe": 1,
        "targetable_seed": 1,
    }
    assert payload["summary"]["missing_seed_probe_rows"] == 0


def test_fast_quote_radar_summarizes_repriced_book_rows(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    icao="HKO",
                    brain_primary_bucket=31,
                    strategy_bucket=32,
                    preflip_candidate_market_no_price=0.018,
                    paper_timing_label="late_hold",
                ),
                paper_row(
                    icao="CYYZ",
                    brain_primary_bucket=36,
                    strategy_bucket=37,
                    preflip_candidate_market_no_price=0.84,
                    paper_timing_label="watch_only",
                ),
            ]
        },
    )

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id=f"no-{kwargs['icao']}",
            no_price=0.4 if kwargs["icao"] == "CYYZ" else 0.99,
            best_no_ask=0.4 if kwargs["icao"] == "CYYZ" else 0.99,
            no_pool_size=20.0 if kwargs["icao"] == "CYYZ" else 10.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
        max_targets=2,
        include_expensive_seed_probes=True,
        expensive_probe_limit=1,
    )

    summary = payload["summary"]
    assert summary["repriced_with_book_rows"] == 2
    assert summary["near_bucket_repriced_with_book_rows"] == 2
    assert summary["repriced_with_book_by_timing"] == {"late_hold": 1, "watch_only": 1}
    assert summary["repriced_with_book_by_signal_status"] == {"cancelled": 2}
    assert summary["near_bucket_repriced_examples"][0]["icao"] == "CYYZ"
    assert summary["near_bucket_repriced_examples"][0]["live_no_price"] == 0.4


def test_fast_quote_radar_does_not_treat_default_entry_as_market_price(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    preflip_candidate_market_no_price=None,
                    entry_price=0.5,
                    entry_price_raw=None,
                    entry_price_defaulted=True,
                    entry_price_source="default_entry_price",
                )
            ]
        },
    )

    payload = build_payload(paper_json=paper, generated_at_utc="2026-06-29T06:00:00+00:00")

    assert payload["summary"]["targets"] == 1
    assert payload["rows"][0]["seed_no_price"] is None


def test_fast_quote_radar_rolls_stale_seed_to_current_run_date(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(paper, {"rows": [paper_row(local_date="2026-06-29")]})
    calls: list[dict[str, object]] = []

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id="no-1",
            no_price=0.018,
            best_no_ask=0.018,
            no_pool_size=4.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-30T07:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert calls[0]["target_local_date"] == "2026-06-30"
    assert payload["rows"][0]["seed_local_date"] == "2026-06-29"
    assert payload["rows"][0]["local_date"] == "2026-06-30"
    assert payload["rows"][0]["radar_date_adjustment"] == "rolled_forward_from_stale_seed"


def test_fast_quote_radar_prefers_near_upper_bucket_when_seed_price_missing() -> None:
    payload = {
        "rows": [
            paper_row(icao="RKPK", brain_primary_bucket=23, strategy_bucket=31, preflip_candidate_market_no_price=None),
            paper_row(icao="HKO", brain_primary_bucket=31, strategy_bucket=32, preflip_candidate_market_no_price=None),
            paper_row(icao="EFHK", brain_primary_bucket=16, strategy_bucket=20, preflip_candidate_market_no_price=None),
        ]
    }

    targets = build_targets(payload, "2026-06-29T06:00:00+00:00", max_targets=3)

    assert [target["icao"] for target in targets] == ["HKO", "EFHK", "RKPK"]
    assert [target["bucket_gap_above_primary"] for target in targets] == [1, 4, 8]


def test_fast_quote_radar_can_replay_raw_watch_winners_as_current_targets(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    raw = tmp_path / "raw.json"
    write_json(paper, {"rows": []})
    write_json(
        raw,
        {
            "rows": [
                paper_row(
                    icao="WSSS",
                    local_date="2026-07-02",
                    brain_primary_bucket=None,
                    weather_primary_bucket=32,
                    strategy_bucket=33,
                    closeout_status="raw_watch_win",
                    paper_pnl_usd=99.0,
                ),
                paper_row(
                    icao="CYYZ",
                    local_date="2026-07-02",
                    brain_primary_bucket=None,
                    weather_primary_bucket=36,
                    strategy_bucket=37,
                    closeout_status="pending_truth",
                ),
            ]
        },
    )
    calls: list[dict[str, object]] = []

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id="no-wsss",
            no_price=0.019,
            best_no_ask=0.019,
            no_pool_size=1491.0,
        )

    payload = build_payload(
        paper_json=paper,
        raw_watch_json=raw,
        generated_at_utc="2026-07-04T08:00:00+00:00",
        include_raw_watch_replay=True,
        raw_watch_replay_limit=4,
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["targets"] == 1
    assert payload["summary"]["by_target_source"] == {"raw_watch_win_replay": 1}
    assert payload["summary"]["raw_watch_win_replay_rows"] == 1
    assert calls[0]["icao"] == "WSSS"
    assert calls[0]["target_local_date"] == "2026-07-04"
    row = payload["rows"][0]
    assert row["radar_target_source"] == "raw_watch_win_replay"
    assert row["radar_date_adjustment"] == "raw_watch_win_replayed_to_run_date"
    assert row["raw_watch_closeout_status"] == "raw_watch_win"
    assert row["radar_status"] == "cheap_no_visible"


def test_fast_quote_radar_prioritizes_pending_raw_watch_rechecks(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    raw = tmp_path / "raw.json"
    write_json(paper, {"rows": []})
    write_json(
        raw,
        {
            "rows": [
                paper_row(
                    icao="LEMD",
                    local_date="2026-07-02",
                    brain_primary_bucket=None,
                    weather_primary_bucket=34,
                    strategy_bucket=35,
                    closeout_status="raw_watch_win",
                    preflip_candidate_market_no_price=0.002,
                ),
                paper_row(
                    icao="WSSS",
                    local_date="2026-07-04",
                    brain_primary_bucket=None,
                    weather_primary_bucket=32,
                    strategy_bucket=33,
                    closeout_status="pending_truth",
                    preflip_candidate_market_no_price=0.019,
                ),
            ]
        },
    )
    calls: list[dict[str, object]] = []

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            status="ok",
            error=None,
            no_token_id=f"no-{kwargs['icao']}",
            no_price=0.019,
            best_no_ask=0.019,
            no_pool_size=1000.0,
        )

    payload = build_payload(
        paper_json=paper,
        raw_watch_json=raw,
        generated_at_utc="2026-07-04T08:00:00+00:00",
        include_raw_watch_replay=True,
        raw_watch_replay_limit=2,
        quote_fetcher=fake_quote_fetcher,
    )

    assert [row["icao"] for row in payload["rows"]] == ["WSSS", "LEMD"]
    assert payload["summary"]["raw_watch_pending_recheck_rows"] == 1
    assert payload["summary"]["raw_watch_win_replay_rows"] == 1
    assert payload["rows"][0]["radar_target_source"] == "raw_watch_pending_recheck"
    assert payload["rows"][0]["radar_date_adjustment"] == "raw_watch_pending_same_day_recheck"
    assert calls[0]["target_local_date"] == "2026-07-04"


def test_fast_quote_radar_can_target_bucket_hold_upper_no_rows(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    alignment = tmp_path / "alignment.json"
    write_json(paper, {"rows": []})
    write_json(
        alignment,
        {
            "rows": [
                paper_row(
                    icao="OPKC",
                    local_date="2026-07-04",
                    strategy="pre_peak_stall_upper_NO",
                    side="NO",
                    strategy_bucket=36,
                    brain_primary_bucket=35,
                    brain_verdict="brain_bucket_hold_market_catchup",
                    weather_brain_gate="weather_brain_bucket_hold_supported",
                    preflip_candidate_market_no_price=None,
                ),
                paper_row(
                    icao="LTFM",
                    local_date="2026-07-04",
                    strategy_bucket=25,
                    brain_primary_bucket=26,
                    brain_verdict="brain_bucket_hold_market_catchup",
                    weather_brain_gate="weather_brain_runner_supported",
                ),
            ]
        },
    )
    calls: list[dict[str, object]] = []

    async def fake_quote_fetcher(**kwargs: object) -> SimpleNamespace:
        calls.append(dict(kwargs))
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id=f"no-{kwargs['icao']}",
            no_price=0.022,
            best_no_ask=0.022,
            no_pool_size=50.0,
        )

    payload = build_payload(
        paper_json=paper,
        strategy_alignment_json=alignment,
        generated_at_utc="2026-07-04T08:00:00+00:00",
        include_bucket_hold_targets=True,
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["targets"] == 1
    assert payload["summary"]["by_target_source"] == {"bucket_hold_upper_no": 1}
    assert payload["summary"]["bucket_hold_upper_no_rows"] == 1
    assert payload["summary"]["bucket_hold_upper_no_rows_seen"] == 2
    assert payload["summary"]["bucket_hold_upper_no_targetable_rows"] == 1
    assert payload["summary"]["bucket_hold_upper_no_reject_reasons"] == {"strategy_bucket_not_above_primary": 1}
    assert calls[0]["icao"] == "OPKC"
    row = payload["rows"][0]
    assert row["radar_target_source"] == "bucket_hold_upper_no"
    assert row["brain_verdict"] == "brain_bucket_hold_market_catchup"
    assert row["weather_brain_gate"] == "weather_brain_bucket_hold_supported"
    assert row["entry_no_price"] == 0.022


def test_fast_quote_radar_summarizes_target_reject_reasons(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(icao="HKO", brain_primary_bucket=31, strategy_bucket=32, preflip_candidate_market_no_price=None),
                paper_row(icao="CYYZ", brain_primary_bucket=36, strategy_bucket=37, preflip_candidate_market_no_price=0.9985),
                paper_row(icao="FACT", brain_primary_bucket=17, strategy_bucket=17, preflip_candidate_market_no_price=0.01),
                paper_row(icao="XXXX", brain_primary_bucket=10, strategy_bucket=11, preflip_candidate_market_no_price=0.01),
            ]
        },
    )

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            no_token_id="no-1",
            no_price=0.5,
            best_no_ask=0.5,
            no_pool_size=4.0,
        )

    payload = build_payload(
        paper_json=paper,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    summary = payload["summary"]
    assert summary["fresh_upper_no_rows"] == 4
    assert summary["targetable_upper_no_rows"] == 1
    assert summary["target_reject_reasons"] == {
        "seed_no_price_too_high": 1,
        "strategy_bucket_not_above_primary": 1,
        "unknown_city_slug": 1,
    }
    assert summary["target_reject_examples"]["seed_no_price_too_high"][0]["icao"] == "CYYZ"
    assert summary["target_reject_examples"]["seed_no_price_too_high"][0]["seed_no_price"] == 0.9985
    assert summary["target_reject_examples"]["strategy_bucket_not_above_primary"][0]["icao"] == "FACT"


def test_fast_quote_radar_appends_jsonl(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    out_json = tmp_path / "radar.json"
    out_md = tmp_path / "radar.md"
    out_csv = tmp_path / "radar.csv"
    out_jsonl = tmp_path / "radar.jsonl"
    write_json(paper, {"rows": [paper_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            yes_token_id="yes-1",
            no_token_id="no-1",
            no_price=0.018,
            best_no_ask=0.018,
            no_pool_size=4.0,
        )

    payload = run_weather_market_inertia_fast_quote_radar(
        paper_json=paper,
        output_json=out_json,
        output_md=out_md,
        output_csv=out_csv,
        output_jsonl=out_jsonl,
        max_targets=1,
        generated_at_utc="2026-06-29T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
    assert payload["summary"]["rows"] == 1
    assert out_jsonl.exists()
    assert len(out_jsonl.read_text(encoding="utf-8").splitlines()) == 1
