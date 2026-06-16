from core.bot_minute_runtime import should_emit_partial_trade_feed_export, update_cycle_progress


def test_partial_trade_feed_export_triggers_after_city_batch() -> None:
    assert should_emit_partial_trade_feed_export(
        poll_index=6,
        cycle_started_at=100.0,
        last_export_poll_index=None,
        last_export_elapsed_sec=None,
        refresh_every_cities=6,
        refresh_every_sec=120,
        now_ts=130.0,
    )


def test_partial_trade_feed_export_triggers_after_elapsed_time() -> None:
    assert should_emit_partial_trade_feed_export(
        poll_index=2,
        cycle_started_at=100.0,
        last_export_poll_index=None,
        last_export_elapsed_sec=None,
        refresh_every_cities=6,
        refresh_every_sec=120,
        now_ts=221.0,
    )


def test_partial_trade_feed_export_waits_when_neither_threshold_is_hit() -> None:
    assert not should_emit_partial_trade_feed_export(
        poll_index=3,
        cycle_started_at=100.0,
        last_export_poll_index=None,
        last_export_elapsed_sec=None,
        refresh_every_cities=6,
        refresh_every_sec=120,
        now_ts=150.0,
    )


def test_partial_trade_feed_export_uses_incremental_thresholds_after_first_emit() -> None:
    assert not should_emit_partial_trade_feed_export(
        poll_index=8,
        cycle_started_at=100.0,
        last_export_poll_index=6,
        last_export_elapsed_sec=40.0,
        refresh_every_cities=6,
        refresh_every_sec=120,
        now_ts=170.0,
    )
    assert should_emit_partial_trade_feed_export(
        poll_index=12,
        cycle_started_at=100.0,
        last_export_poll_index=6,
        last_export_elapsed_sec=40.0,
        refresh_every_cities=6,
        refresh_every_sec=120,
        now_ts=170.0,
    )


def test_update_cycle_progress_keeps_inflight_lists_visible() -> None:
    bot_state = {"runtime_cycle": {"cycle_name": "station_poll", "started_at": "2026-06-16T00:00:00+00:00", "status": "running"}}

    cycle = update_cycle_progress(
        bot_state,
        updated_cities=["KBKF", "LLBG"],
        partial_cities=["LTFM"],
        failed_cities=["UUWW"],
    )

    assert cycle["status"] == "running"
    assert cycle["updated_cities"] == ["KBKF", "LLBG"]
    assert cycle["partial_cities"] == ["LTFM"]
    assert cycle["failed_cities"] == ["UUWW"]
