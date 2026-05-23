from __future__ import annotations

from scripts.thermal_core_post_peak_upper_no_live_readiness_audit import build_payload


def closeout_row(icao: str, status: str, *, outcome: str = "NO_win", bucket: float = 30.0) -> dict[str, object]:
    return {
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-20",
        "bucket_c": bucket,
        "side": "NO",
        "label": "post_peak_upper_NO",
        "status": status,
        "outcome": outcome if status != "pending_closeout" else None,
    }


def base_payload(*, closeout_rows: list[dict[str, object]], source_rows=None, integrity_rows=None, corridor_rows=None):
    return build_payload(
        closeout_payload={"rows": closeout_rows},
        corridor_payload={"rows": corridor_rows or []},
        source_thermal_payload={"rows": source_rows or []},
        source_integrity_payload={"rows": integrity_rows or []},
        active_window_payload={"rows": []},
        generated_at_utc="2026-05-23T00:00:00+00:00",
    )


def test_class_is_micro_review_candidate_without_auto_live() -> None:
    closeouts = [closeout_row("LEMD", "win", bucket=30 + i) for i in range(7)]
    closeouts += [closeout_row("LEMD", "loss", outcome="NO_lose", bucket=40 + i) for i in range(3)]
    closeouts += [closeout_row("LEMD", "pending_closeout", bucket=50 + i) for i in range(5)]
    payload = base_payload(
        closeout_rows=closeouts,
        source_rows=[{"icao": "LEMD", "actual_bucket_scanned": True, "issues": []}],
        integrity_rows=[{"icao": "LEMD", "actual_bucket_scanned": True, "issues": []}],
    )

    summary = payload["summary"]
    assert summary["class_verdict"] == "prepare_micro_live_review_not_auto_live"
    assert summary["operator_verdict"] == "class_ready_waiting_for_clean_current_signal"
    assert summary["win_rate_pct"] == 70.0


def test_source_blocker_overrides_class_readiness() -> None:
    closeouts = [closeout_row("LFPG", "win", bucket=20 + i) for i in range(8)]
    closeouts += [closeout_row("LFPG", "loss", outcome="NO_lose", bucket=40 + i) for i in range(2)]
    payload = base_payload(
        closeout_rows=closeouts,
        source_rows=[{"icao": "LFPG", "actual_bucket_scanned": False, "issues": ["actual_bucket_not_scanned"]}],
        integrity_rows=[{"icao": "LFPG", "actual_bucket_scanned": True, "issues": []}],
    )

    row = payload["rows"][0]
    assert row["readiness_status"] == "blocked_source_or_scan"
    assert "thermal:actual_bucket_not_scanned" in row["source_blockers"]


def test_integrity_source_conflict_summary_is_warning_not_hard_block() -> None:
    closeouts = [closeout_row("KDAL", "win", bucket=80 + i) for i in range(8)]
    closeouts += [closeout_row("KDAL", "loss", outcome="NO_lose", bucket=90 + i) for i in range(2)]
    payload = base_payload(
        closeout_rows=closeouts,
        source_rows=[{"icao": "KDAL", "actual_bucket_scanned": True, "issues": []}],
        integrity_rows=[
            {
                "icao": "KDAL",
                "actual_bucket_scanned": True,
                "issues": ["source_conflict_or_closeout_flag|preview_blocked"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["readiness_status"] == "city_micro_review_candidate"
    assert row["source_blockers"] == []
    assert row["source_warnings"] == ["integrity:source_conflict_or_closeout_flag|preview_blocked"]


def test_current_live_corridor_candidate_is_surfaced() -> None:
    closeouts = [closeout_row("EDDM", "win", bucket=20 + i) for i in range(8)]
    closeouts += [closeout_row("EDDM", "loss", outcome="NO_lose", bucket=40 + i) for i in range(2)]
    payload = base_payload(
        closeout_rows=closeouts,
        source_rows=[{"icao": "EDDM", "actual_bucket_scanned": True, "issues": []}],
        integrity_rows=[{"icao": "EDDM", "actual_bucket_scanned": True, "issues": []}],
        corridor_rows=[
            {
                "icao": "EDDM",
                "thermal_core_label": "post_peak_upper_NO",
                "thermal_core_corridor_decision": "pass_live_corridor",
                "thermal_core_corridor_permission": "micro_live_review",
                "thermal_core_corridor_price": 0.18,
            }
        ],
    )

    summary = payload["summary"]
    row = payload["rows"][0]
    assert summary["live_ready_rows"] == 1
    assert summary["operator_verdict"] == "ready_for_manual_micro_live_review"
    assert row["readiness_status"] == "current_live_review_candidate"
