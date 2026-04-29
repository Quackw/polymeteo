from __future__ import annotations

from datetime import date

from analysis import project_london_evidence_autorun as autorun


def test_autorun_runs_archive_dual_and_evidence(monkeypatch):
    calls = []

    def fake_refresh(start_date, end_date, force_download, skip_download):
        calls.append(("archive", start_date.isoformat(), end_date.isoformat(), force_download, skip_download))
        return {"status": "ok", "rows": 10, "readiness": "PARTIAL", "available_hourly_coverage": 0.98}

    def fake_dual():
        calls.append(("dual",))
        return {"status": "ok", "hourly_rows": 10, "daily_rows": 2, "date_start": "2026-04-26", "date_end": "2026-04-27"}

    def fake_evidence(**kwargs):
        calls.append(("evidence", kwargs["target_date"], kwargs["snapshot_phase"], kwargs["fetch_live"]))
        return {
            "status": "ok",
            "trading_status": "not_trading",
            "market_real_snapshot_rows": 2,
            "daily_reconciliation_rows": 2,
            "last_live_run": {"wu_status": "ok", "market_statuses": {"tmax_day": "ok", "tmin_low": "ok"}},
            "next_step": "continue evidence collection",
        }

    monkeypatch.setattr(autorun, "refresh_archive", fake_refresh)
    monkeypatch.setattr(autorun, "rebuild_dual_archive", fake_dual)
    monkeypatch.setattr(autorun.evidence, "build_evidence_outputs", fake_evidence)

    status = autorun.run_autorun(
        target_date="2026-04-27",
        snapshot_phase="manual_autorun",
        fetch_live=True,
        update_archive=True,
        force_download=True,
        skip_download=False,
        start_date=date(2023, 1, 1),
        archive_end_date=date(2026, 4, 27),
    )

    assert status["overall_status"] == "ok"
    assert status["archive_refresh"]["status"] == "ok"
    assert status["dual_archive_refresh"]["date_end"] == "2026-04-27"
    assert status["evidence"]["trading_status"] == "not_trading"
    assert calls == [
        ("archive", "2023-01-01", "2026-04-27", True, False),
        ("dual",),
        ("evidence", "2026-04-27", "manual_autorun", True),
    ]


def test_autorun_keeps_status_when_archive_refresh_fails(monkeypatch):
    def fail_refresh(*args, **kwargs):
        raise RuntimeError("network unavailable")

    monkeypatch.setattr(autorun, "refresh_archive", fail_refresh)
    monkeypatch.setattr(autorun, "rebuild_dual_archive", lambda: {"status": "ok", "daily_rows": 2})
    monkeypatch.setattr(
        autorun.evidence,
        "build_evidence_outputs",
        lambda **kwargs: {"status": "ok", "trading_status": "not_trading", "last_live_run": {}, "next_step": "rerun later"},
    )

    status = autorun.run_autorun(
        target_date="2026-04-27",
        snapshot_phase="manual_autorun",
        fetch_live=True,
        update_archive=True,
        force_download=True,
        skip_download=False,
        start_date=date(2023, 1, 1),
        archive_end_date=date(2026, 4, 27),
    )

    assert status["overall_status"] == "partial_error"
    assert status["archive_refresh"]["status"] == "archive_refresh_failed"
    assert status["archive_refresh"]["error_type"] == "RuntimeError"
    assert status["dual_archive_refresh"]["status"] == "ok"
    assert status["evidence"]["trading_status"] == "not_trading"


def test_status_render_is_evidence_only_and_not_trading():
    status = {
        "overall_status": "ok",
        "target_date": "2026-04-27",
        "snapshot_phase": "manual_autorun",
        "fetch_live": True,
        "update_archive": True,
        "guardrail": "analysis_only_no_live_truth_no_alerts_no_trading",
        "archive_refresh": {"status": "ok", "rows": 10, "readiness": "PARTIAL", "available_hourly_coverage": 0.98},
        "dual_archive_refresh": {"status": "ok", "hourly_rows": 10, "daily_rows": 2, "date_start": "2026-04-26", "date_end": "2026-04-27"},
        "evidence": {
            "status": "ok",
            "trading_status": "not_trading",
            "market_real_snapshot_rows": 2,
            "daily_reconciliation_rows": 2,
            "last_live_run": {"wu_status": "ok", "market_statuses": {"tmax_day": "ok", "tmin_low": "ok"}},
            "next_step": "continue evidence collection",
        },
    }

    text = autorun.render_status(status)

    assert "analysis_only_no_live_truth_no_alerts_no_trading" in text
    assert "Trading status: `not_trading`" in text
    assert "continue evidence collection" in text
