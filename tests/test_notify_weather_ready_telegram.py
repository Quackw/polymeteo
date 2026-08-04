import json
import sys

import pytest

import work.notify_weather_ready_telegram as notifier
from work.notify_weather_ready_telegram import (
    build_weatherbuck2_message,
    build_paper_edge_message,
    build_message,
    fifth_layer_summary,
    prepare_weatherbuck2_rows,
    ready_execution_blockers,
    ready_rows,
    strict_ready_blockers,
)


def ready_row(**overrides):
    row = {
        "launch_status": "READY_FOR_$1_CONFIRM",
        "hunt_status": "MANUAL_$1_REVIEW",
        "weather_alignment": "strong",
        "token_id": "token",
        "best_ask": "0.01",
        "book_depth_usd": "100",
        "fact_age_min": "1",
        "quote_age_min": "1",
        "book_age_min": "1",
        "bucket": "29",
    }
    row.update(overrides)
    return row


def test_ready_rejects_available_model_against_the_bucket():
    blockers = strict_ready_blockers(
        ready_row(ifs_available=True, ifs_status="against")
    )
    assert "IFS против этой корзины" in blockers


def test_ready_rejects_far_herbie_bucket_even_when_price_is_cheap():
    blockers = strict_ready_blockers(
        ready_row(
            bucket="34",
            herbie_available=True,
            herbie_best_bucket_c=31,
        )
    )
    assert "основная модель слишком далеко от корзины" in blockers


def test_ready_rejects_same_station_wrong_settlement_product():
    row = ready_row(
        city="Moscow",
        station="UUWW",
        side="BUY NO",
        source_alignment_status="same_station_wrong_product",
        source_alignment_reason=(
            "станция совпадает, но авиационная сводка не является "
            "расчётным продуктом рынка"
        ),
    )
    blockers = strict_ready_blockers(row)
    assert any(
        blocker.startswith("расчётный источник рынка ещё не подтвердил максимум")
        for blocker in blockers
    )


def test_wrong_settlement_product_is_preserved_as_rejected_observation():
    accepted, raw_count, rejected = ready_rows(
        [
            ready_row(
                city="Moscow",
                station="UUWW",
                side="BUY NO",
                source_alignment_status="same_station_wrong_product",
            )
        ]
    )
    assert raw_count == 1
    assert accepted == []
    assert rejected[0]["city"] == "Moscow"
    assert "расчётный источник рынка ещё не подтвердил максимум" in " ".join(
        rejected[0]["blockers"]
    )


def test_ready_keeps_verified_official_source_eligible():
    blockers = strict_ready_blockers(
        ready_row(
            station="CYYZ",
            source_alignment_status="verified_official_source",
        )
    )
    assert not any("расчётный источник рынка" in blocker for blocker in blockers)


def test_ready_preflight_requires_fresh_executable_exit_path():
    blockers = ready_execution_blockers(
        ready_row(),
        {
            "signal_book_fetch_status": "ok",
            "signal_book_age_min": 6.4,
            "signal_book_best_bid": None,
            "signal_book_bid_depth_usd": 0,
            "signal_book_simulated_fill": {
                "fully_filled": True,
                "avg_price": 0.01,
            },
        },
    )
    assert "стакан перед отправкой устарел" in blockers
    assert "нет bid для выхода" in blockers


def test_ready_preflight_accepts_fresh_fill_and_exit_path():
    assert ready_execution_blockers(
        ready_row(),
        {
            "signal_book_fetch_status": "ok",
            "signal_book_age_min": 0.4,
            "signal_book_best_bid": 0.009,
            "signal_book_bid_depth_usd": 2,
            "signal_book_simulated_fill": {
                "fully_filled": True,
                "avg_price": 0.0104,
            },
        },
    ) == []


def test_ready_message_includes_fifth_layer_explanation_without_changing_order_text():
    text = build_message(
        ready_row(
            city="Moscow",
            side="BUY YES",
            fifth_layer_summary=(
                "прогрев продолжается; сейчас 29°C, максимум 29°C"
            ),
        ),
        total_ready=1,
    )
    assert "Погода: прогрев продолжается" in text
    assert "Только ручная покупка" in text
    assert "READY" not in text


def test_fifth_layer_summary_keeps_the_warning_visible():
    summary = fifth_layer_summary(
        {
            "weather_snapshot": {"current_temp_c": 28, "observed_max_c": 29},
            "decision": {
                "verdict": "COOLING_STARTED",
                "hard_blocks": ["sustained cooling after the observed maximum"],
            },
        }
    )
    assert summary.startswith("началось охлаждение")
    assert "максимум 29°C" in summary
    assert "после достигнутого максимума держится охлаждение" in summary


def test_fast_paper_card_is_short_and_does_not_use_ready_wording():
    text = build_paper_edge_message(
        {
            "city": "Jeddah",
            "side": "BUY YES",
            "bucket": "40",
            "price_cents": "6.5",
            "execution_proof": "watch_only",
            "_signal_book": {"signal_book_fetch_status": "missing_token"},
            "_paper_edge_execution_verified": False,
        },
        total_edges=1,
    )
    assert "⚡ FAST PAPER" in text
    assert "идея была 6.5" in text
    assert "не подтверждена свежим стаканом" in text
    assert "READY" not in text


def test_paper_edge_shows_fresh_verified_fill_separately_from_source_price():
    text = build_paper_edge_message(
        {
            "city": "Jeddah",
            "side": "BUY YES",
            "bucket": "40",
            "price_cents": "6.5",
            "execution_proof": "fill_depth_ok",
            "_signal_book": {
                "signal_book_fetch_status": "ok",
                "signal_book_simulated_fill": {"avg_price": 0.85},
            },
            "_paper_edge_execution_verified": True,
        },
        total_edges=1,
    )
    assert "идея была 6.5" in text
    assert "Сейчас 85.00c" in text
    assert "Исполнение на $1 проверено" in text


def weatherbuck2_row(**overrides):
    row = {
        "priority": "strong_early_value",
        "station": "NZWN",
        "city": "Wellington",
        "market_date": notifier.datetime.now().astimezone().date().isoformat(),
        "bucket": "12",
        "model_explanation": {
            "bucket_probability": 0.42,
            "model_spread_c": 1.2,
            "model_values_c": [11.8, 12.4, 12.6],
        },
        "old_vs_three_step_comparison": {
            "new_model_choice_bucket": "12",
        },
        "early_vs_latest_model": {
            "latest_snapshot_at_utc": notifier.now_utc(),
            "latest_choice_bucket": "12",
            "selected_bucket_latest_probability": 0.42,
            "model_spread_c": 1.2,
            "model_values_c": [11.8, 12.4, 12.6],
        },
        "current_plus_1_plus_2_ladder": {
            "baskets": [
                {
                    "selected_entry_token": True,
                    "bucket_label": "12",
                    "bucket_center_native": 12.0,
                    "token_id": "token-12",
                },
                {
                    "selected_entry_token": False,
                    "bucket_label": "13",
                    "bucket_center_native": 13.0,
                    "token_id": "token-13",
                },
            ]
        },
    }
    row.update(overrides)
    return row


def executable_book(*, ask=0.10, bid=0.08):
    return {
        "signal_book_fetch_status": "ok",
        "signal_book_age_min": 0.4,
        "signal_book_best_ask": ask,
        "signal_book_best_bid": bid,
        "signal_book_ask_depth_usd": 100,
        "signal_book_bid_depth_usd": 50,
        "signal_book_simulated_fill": {
            "fully_filled": True,
            "avg_price": ask,
        },
    }


def test_weatherbuck2_siren_rechecks_probability_edge_and_current_book(monkeypatch):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book())
    report = {
        "generated_at_utc": notifier.now_utc(),
        "rows": [weatherbuck2_row()],
    }
    accepted, rejected = prepare_weatherbuck2_rows(report)
    assert rejected == []
    assert len(accepted) == 1
    assert accepted[0]["net_probability_edge"] > 0.30
    text = build_weatherbuck2_message(accepted[0])
    assert text.startswith("🚨 WEATHERBUCK 2")
    assert "Сейчас 12: модель 42% · рынок 10.0%" in text
    assert "Решение и покупка только вручную" in text


def test_weatherbuck2_proof_keeps_one_trace_through_telegram(monkeypatch):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    report = {
        "generated_at_utc": notifier.now_utc(),
        "rows": [weatherbuck2_row()],
    }
    accepted, rejected = prepare_weatherbuck2_rows(report)
    assert rejected == []

    prepared = accepted[0]
    prepared_trace = prepared["_decision_trace"]
    proof = notifier.proof_record(
        prepared,
        key="weatherbuck2-test",
        lane="weatherbuck2",
        event="sent",
        signal_book=prepared["_signal_book"],
    )
    sent_trace = proof["decision_trace"]

    assert sent_trace["schema_version"] == "paper_decision_trace_v1"
    assert sent_trace["case_trace_id"] == prepared_trace["case_trace_id"]
    assert sent_trace["stages"]["model_at_utc"]
    assert sent_trace["stages"]["telegram_at_utc"]
    assert sent_trace["telegram_status"] == "sent"
    assert sent_trace["observation_only"] is True
    assert sent_trace["changes_eligibility"] is False


def test_weatherbuck2_rechecks_fresh_leader_and_never_sends_stale_bucket(
    monkeypatch,
):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    row = weatherbuck2_row(
        early_vs_latest_model={
            "status": "ok",
            "model_values_c": [13.2, 13.4],
            "model_spread_c": 0.2,
            "latest_choice_bucket": "13",
            "choice_probability": 0.45,
            "selected_bucket_latest_probability": 0.18,
            "latest_snapshot_at_utc": notifier.now_utc(),
            "candidates": [
                {"bucket_label": "12", "model_probability_proxy": 0.18},
                {"bucket_label": "13", "model_probability_proxy": 0.45},
                {"bucket_label": "14", "model_probability_proxy": 0.22},
            ],
        }
    )
    accepted, rejected = prepare_weatherbuck2_rows(
        {"generated_at_utc": notifier.now_utc(), "rows": [row]}
    )

    assert len(accepted) == 1
    assert accepted[0]["bucket"] == "13"
    assert accepted[0]["token_id"] == "token-13"
    assert accepted[0]["model_probability"] == 0.45
    assert accepted[0]["replaces_bucket"] == "12"
    assert "свежий прогноз сменил лидера: 12 → 13" in rejected[0]["blockers"]
    text = build_weatherbuck2_message(accepted[0])
    assert "BUY YES 13" in text
    assert "Свежая замена: 12 → 13" in text


def test_weatherbuck2_uses_one_canonical_leader_across_overlapping_windows(
    monkeypatch,
):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    snapshot = notifier.now_utc()
    lower_window = weatherbuck2_row(
        bucket="11",
        early_vs_latest_model={
            "model_values_c": [12.6, 13.0, 13.0],
            "model_spread_c": 0.4,
            "latest_choice_bucket": "12",
            "choice_probability": 0.28,
            "latest_snapshot_at_utc": snapshot,
            "candidates": [
                {"bucket_label": "11", "model_probability_proxy": 0.03},
                {"bucket_label": "12", "model_probability_proxy": 0.28},
            ],
        },
        current_plus_1_plus_2_ladder={
            "baskets": [
                {"bucket_label": "11", "token_id": "token-11"},
                {"bucket_label": "12", "token_id": "token-12"},
            ]
        },
    )
    upper_window = weatherbuck2_row(
        bucket="12",
        early_vs_latest_model={
            "model_values_c": [12.6, 13.0, 13.0],
            "model_spread_c": 0.4,
            "latest_choice_bucket": "13",
            "choice_probability": 0.49,
            "latest_snapshot_at_utc": snapshot,
            "candidates": [
                {"bucket_label": "12", "model_probability_proxy": 0.28},
                {"bucket_label": "13", "model_probability_proxy": 0.49},
            ],
        },
        current_plus_1_plus_2_ladder={
            "baskets": [
                {"bucket_label": "12", "token_id": "token-12"},
                {"bucket_label": "13", "token_id": "token-13"},
            ]
        },
    )

    accepted, rejected = prepare_weatherbuck2_rows(
        {
            "generated_at_utc": notifier.now_utc(),
            "rows": [lower_window, upper_window],
        }
    )

    assert [row["bucket"] for row in accepted] == ["13"]
    assert accepted[0]["token_id"] == "token-13"
    assert any(
        "свежий прогноз сменил лидера: 11 → 13" in item["blockers"]
        for item in rejected
    )


def test_weatherbuck2_does_not_send_changed_leader_without_its_own_book_token(
    monkeypatch,
):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    row = weatherbuck2_row(
        current_plus_1_plus_2_ladder={
            "baskets": [
                {
                    "selected_entry_token": True,
                    "bucket_label": "12",
                    "token_id": "token-12",
                }
            ]
        },
        early_vs_latest_model={
            "model_values_c": [13.2, 13.4],
            "model_spread_c": 0.2,
            "latest_choice_bucket": "13",
            "choice_probability": 0.45,
            "latest_snapshot_at_utc": notifier.now_utc(),
            "candidates": [
                {"bucket_label": "12", "model_probability_proxy": 0.18},
                {"bucket_label": "13", "model_probability_proxy": 0.45},
            ],
        },
    )

    accepted, rejected = prepare_weatherbuck2_rows(
        {"generated_at_utc": notifier.now_utc(), "rows": [row]}
    )

    assert accepted == []
    assert any("нет токена выбранной корзины" in item["blockers"] for item in rejected)


def test_weatherbuck2_prioritizes_actionable_replacement_before_cancellation():
    signal = {"bucket": "13"}
    cancellation = {"bucket": "12", "_cancellation": True}
    assert notifier.prioritized_weatherbuck2_rows([signal], [cancellation]) == [
        signal,
        cancellation,
    ]


def test_weatherbuck2_treats_numeric_bucket_alias_as_same_leader(monkeypatch):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    row = weatherbuck2_row(
        early_vs_latest_model={
            "model_values_c": [12.1, 12.2],
            "model_spread_c": 0.1,
            "latest_choice_bucket": "12.0",
            "selected_bucket_latest_probability": 0.45,
            "choice_probability": 0.45,
            "latest_snapshot_at_utc": notifier.now_utc(),
        }
    )

    accepted, rejected = prepare_weatherbuck2_rows(
        {"generated_at_utc": notifier.now_utc(), "rows": [row]}
    )

    assert len(accepted) == 1
    assert accepted[0]["bucket"] == "12"
    assert accepted[0]["replaces_bucket"] is None
    assert rejected == []


def test_weatherbuck2_cancellation_requires_current_market_and_model() -> None:
    current = {
        "date": notifier.datetime.now().astimezone().date().isoformat(),
        "blockers": ["свежий прогноз сменил лидера: 12 → 13"],
    }
    assert notifier.weatherbuck2_cancellation_is_current(current) is True

    old_date = {
        **current,
        "date": "2026-07-01",
    }
    assert notifier.weatherbuck2_cancellation_is_current(old_date) is False

    stale_model = {
        **current,
        "blockers": [
            "свежий прогноз сменил лидера: 12 → 13",
            "нет свежей повторной проверки прогноза",
        ],
    }
    assert notifier.weatherbuck2_cancellation_is_current(stale_model) is False


def test_weatherbuck2_cancellation_key_is_stable_across_model_revisions() -> None:
    first = weatherbuck2_row(
        latest_snapshot_at_utc="2026-08-04T18:00:00+00:00",
        latest_choice_bucket="13",
    )
    second = {
        **first,
        "latest_snapshot_at_utc": "2026-08-04T18:30:00+00:00",
        "latest_choice_bucket": "14",
    }
    assert notifier.weatherbuck2_cancellation_key(first) == (
        notifier.weatherbuck2_cancellation_key(second)
    )
    assert notifier.weatherbuck2_cancellation_key(first).endswith("|CANCEL")


def test_telegram_outbound_requires_global_switch_and_live_mode(monkeypatch) -> None:
    monkeypatch.setattr(notifier, "TELEGRAM_OPERATOR_MODE", "shadow")
    monkeypatch.setenv("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "true")
    assert notifier.telegram_outbound_enabled() is False

    monkeypatch.setattr(notifier, "TELEGRAM_OPERATOR_MODE", "live")
    monkeypatch.setenv("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "false")
    assert notifier.telegram_outbound_enabled() is False

    monkeypatch.setenv("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "true")
    assert notifier.telegram_outbound_enabled() is True


def test_direct_sender_fails_closed_before_reading_credentials(monkeypatch) -> None:
    monkeypatch.setattr(notifier, "TELEGRAM_OPERATOR_MODE", "shadow")
    monkeypatch.setenv("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "false")
    monkeypatch.setattr(
        notifier,
        "telegram_credentials",
        lambda: pytest.fail("credentials must not be read while outbound is disabled"),
    )
    with pytest.raises(RuntimeError, match="outbound is disabled"):
        notifier.send_telegram("must stay local")


def test_operator_routes_keep_unproven_strategies_out_of_immediate_lane() -> None:
    assert notifier.telegram_route_for_strategy("CONFIRMED_FACT_LAG_YES") == (
        "IMMEDIATE_MANUAL_REVIEW"
    )
    assert notifier.telegram_route_for_strategy("REHEAT_REVERSAL_YES") == (
        "OPERATOR_WATCH_EXPERIMENTAL"
    )
    assert notifier.telegram_route_for_strategy("EARLY_FORECAST_VALUE") == (
        "DIGEST_EXPERIMENTAL"
    )


def test_shadow_mode_writes_audit_record_without_real_send(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(notifier, "STATE_JSON", tmp_path / "state.json")
    monkeypatch.setattr(notifier, "REPORT_JSON", tmp_path / "report.json")
    monkeypatch.setattr(notifier, "REPORT_MD", tmp_path / "report.md")
    monkeypatch.setattr(notifier, "PROOF_JOURNAL", tmp_path / "proof.jsonl")
    monkeypatch.setattr(notifier, "OPERATOR_SHADOW_JOURNAL", tmp_path / "shadow.jsonl")
    monkeypatch.setattr(notifier, "LOCK_PATH", tmp_path / "notifier.lock")
    monkeypatch.setattr(notifier, "EXECUTOR_ENV", tmp_path / "missing.env")
    monkeypatch.setattr(notifier, "TELEGRAM_OPERATOR_MODE", "shadow")
    monkeypatch.setenv("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "true")
    monkeypatch.setattr(
        notifier,
        "send_telegram",
        lambda _text: pytest.fail("shadow mode must never call Telegram"),
    )
    monkeypatch.setattr(sys, "argv", ["notify_weather_ready_telegram.py", "--test"])

    assert notifier.main() == 0
    report = json.loads((tmp_path / "report.json").read_text())
    shadow = json.loads((tmp_path / "shadow.jsonl").read_text().strip())
    assert report["operator_mode"] == "shadow"
    assert report["outbound_enabled"] is False
    assert report["would_send"] == 1
    assert report["sent"] == 0
    assert shadow["real_send"] is False
    assert shadow["action"] == "CARD_CREATE"
    assert shadow["rendered_message"].startswith("✅")
    assert shadow["message_sha256"]


def test_successful_cancellation_is_recovered_from_proof_journal(tmp_path) -> None:
    proof = tmp_path / "proof.jsonl"
    proof.write_text(
        json.dumps(
            {
                "event": "telegram_signal_cancelled",
                "telegram_ok": True,
                "alert_key": "WEATHERBUCK2|WSSS|2026-08-05|29|token|CANCEL",
                "captured_at_utc": "2026-08-04T20:11:35+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    recovered = notifier.sent_key_times_from_proof(proof)
    assert recovered == {
        "WEATHERBUCK2|WSSS|2026-08-05|29|token|CANCEL": 1785874295.0
    }


def test_shadow_keys_are_recovered_without_becoming_real_sends(tmp_path) -> None:
    journal = tmp_path / "shadow.jsonl"
    journal.write_text(
        json.dumps(
            {
                "key": "WEATHERBUCK2|OPKC|2026-08-05|31|token|CANCEL",
                "real_send": False,
                "recorded_at_utc": "2026-08-04T20:14:37+00:00",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    recovered = notifier.shadow_key_times_from_journal(journal)
    assert recovered == {
        "WEATHERBUCK2|OPKC|2026-08-05|31|token|CANCEL": 1785874477.0
    }


def test_weatherbuck2_weak_current_edge_is_kept_as_rejected_observation(monkeypatch):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier,
        "fetch_signal_book",
        lambda *args, **kwargs: executable_book(ask=0.24, bid=0.20),
    )
    report = {
        "generated_at_utc": notifier.now_utc(),
        "rows": [
            weatherbuck2_row(
                model_explanation={
                    "bucket_probability": 0.35,
                    "model_spread_c": 1.2,
                    "model_values_c": [11.8, 12.4, 12.6],
                },
                early_vs_latest_model={
                    "latest_snapshot_at_utc": notifier.now_utc(),
                    "latest_choice_bucket": "12",
                    "selected_bucket_latest_probability": 0.35,
                    "model_spread_c": 1.2,
                    "model_values_c": [11.8, 12.4, 12.6],
                },
            )
        ],
    }
    accepted, rejected = prepare_weatherbuck2_rows(report)
    assert accepted == []
    assert rejected[0]["city"] == "Wellington"
    assert "преимущество после расходов недостаточно" in rejected[0]["blockers"]


def test_weatherbuck2_requires_a_fresh_recheck_before_telegram(monkeypatch):
    monkeypatch.setattr(notifier, "latest_fifth_layer_rows", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        notifier, "fetch_signal_book", lambda *args, **kwargs: executable_book()
    )
    row = weatherbuck2_row(
        early_vs_latest_model={
            "latest_choice_bucket": "12",
            "selected_bucket_latest_probability": 0.42,
            "model_spread_c": 1.2,
            "model_values_c": [11.8, 12.4],
        }
    )
    accepted, rejected = prepare_weatherbuck2_rows(
        {"generated_at_utc": notifier.now_utc(), "rows": [row]}
    )
    assert accepted == []
    assert "нет свежей повторной проверки прогноза" in rejected[0]["blockers"]


def test_ready_rows_stay_internal_by_default():
    assert notifier.STRICT_TELEGRAM_ENABLED is False
