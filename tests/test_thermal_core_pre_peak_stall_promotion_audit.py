from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_pre_peak_stall_promotion_audit import build_payload


def write_closeout(path: Path, rows):
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")


def row(status: str, icao: str = "LEMD", bucket: float = 28.0):
    return {
        "status": status,
        "outcome": "settled_no_win" if status == "win" else "settled_no_loss",
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-22",
        "label": "pre_peak_stall_upper_NO",
        "side": "NO",
        "bucket_c": bucket,
        "market_unit": "C",
        "price": 0.24,
        "paper_pnl_usd": 1 if status == "win" else -1,
        "resolution_basis": "actual_market_bucket",
    }


def test_pre_peak_stall_promotion_collects_more_until_sample_is_large(tmp_path: Path) -> None:
    closeout = tmp_path / "closeout.json"
    write_closeout(closeout, [row("win"), row("loss", "EPWA")])

    payload = build_payload(input_json=closeout, generated_at_utc="2026-05-23T12:00:00+00:00")

    summary = payload["summary"]
    assert summary["rows"] == 2
    assert summary["closed"] == 2
    assert summary["promotion_verdict"] == "collect_more"
    assert "closed sample too small" in summary["promotion_reason"]


def test_pre_peak_stall_promotion_can_become_live_review_eligible(tmp_path: Path) -> None:
    closeout = tmp_path / "closeout.json"
    rows = [
        row("win", "LEMD", 28),
        row("win", "EPWA", 24),
        row("win", "LTAC", 20),
        row("win", "KSEA", 68),
        row("win", "NZWN", 15),
        row("win", "RJTT", 22),
        row("loss", "RKPK", 25),
        row("win", "KAUS", 86),
    ]
    write_closeout(closeout, rows)

    payload = build_payload(input_json=closeout, generated_at_utc="2026-05-23T12:00:00+00:00")

    summary = payload["summary"]
    assert summary["closed"] == 8
    assert summary["wins"] == 7
    assert summary["win_rate"] == 0.875
    assert summary["paper_pnl_usd"] == 6.0
    assert summary["promotion_verdict"] == "eligible_for_operator_live_review"
    assert summary["promotion_scope"] == "operator_review_not_live_enablement"
    assert summary["manual_review_only"] is True
    assert summary["auto_live_allowed_by_this_report"] is False
    assert summary["live_enablement_changed"] is False


def test_pre_peak_stall_promotion_keeps_shadow_on_low_win_rate(tmp_path: Path) -> None:
    closeout = tmp_path / "closeout.json"
    rows = [
        row("loss", "LEMD", 28),
        row("loss", "EPWA", 24),
        row("loss", "LTAC", 20),
        row("win", "KSEA", 68),
        row("win", "NZWN", 15),
        row("loss", "RJTT", 22),
        row("win", "RKPK", 25),
        row("loss", "KAUS", 86),
    ]
    write_closeout(closeout, rows)

    payload = build_payload(input_json=closeout, generated_at_utc="2026-05-23T12:00:00+00:00")

    summary = payload["summary"]
    assert summary["promotion_verdict"] == "keep_shadow"
    assert "win rate too low" in summary["promotion_reason"]
