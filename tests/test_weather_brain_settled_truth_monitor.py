import json
from pathlib import Path

from scripts import weather_brain_settled_truth_monitor as monitor


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "snapshot_key": "2026-06-04T18:00:00+00:00|KATL|2026-06-04|83",
        "detected_at_utc": "2026-06-04T18:00:00+00:00",
        "icao": "KATL",
        "city": "Atlanta",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 83,
        "truth_bucket": None,
        "audit_verdict": "pending_truth",
        "bucket_error": None,
        "confidence": 72,
        "heating_path": "accelerating",
        "why_this_bucket": "heating path supports primary",
    }
    row.update(overrides)
    return row


def gap_row(**overrides: object) -> dict:
    row = {
        "priority": "P2",
        "icao": "KATL",
        "city": "Atlanta",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 83,
        "truth_audit_verdict": "pending_truth",
        "truth_bucket": None,
        "bucket_error": None,
        "brain_gaps": ["pending_truth"],
        "primary_repair": "wait_for_truth_before_scoring",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, truth_rows: list[dict], gap_rows: list[dict]) -> dict:
    truth = tmp_path / "truth.json"
    gap = tmp_path / "gap.json"
    state = tmp_path / "seen.jsonl"
    write_json(truth, {"generated_at_utc": "2026-06-04T18:01:00+00:00", "rows": truth_rows})
    write_json(gap, {"generated_at_utc": "2026-06-04T18:02:00+00:00", "rows": gap_rows})
    return monitor.build_payload(
        truth_audit_json=truth,
        gap_repair_json=gap,
        state_jsonl=state,
        append_state=True,
        generated_at_utc="2026-06-04T18:03:00+00:00",
    )


def test_monitor_keeps_focus_pending_without_repair_noise(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[truth_row(icao="KATL"), truth_row(icao="KLGA")],
        gap_rows=[gap_row(icao="KATL"), gap_row(icao="KLGA")],
    )

    summary = payload["summary"]
    assert summary["automation_verdict"] == "observe_until_truth"
    assert summary["focus_pending_truth_icaos"] == ["CYYZ", "KATL", "KBKF", "KLGA", "KMIA", "KORD"]
    assert summary["active_p0_icaos"] == []
    assert summary["active_p1_icaos"] == []
    assert all(row["monitor_status"] == "waiting_for_truth" for row in payload["rows"] if row["icao"] in {"KATL", "KLGA"})


def test_monitor_flags_newly_settled_focus_and_active_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                truth_bucket=82,
                audit_verdict="neighbor_miss",
                bucket_error=1,
            )
        ],
        gap_rows=[
            gap_row(
                priority="P1",
                truth_audit_verdict="neighbor_miss",
                truth_bucket=82,
                bucket_error=1,
                brain_gaps=["truth_miss:neighbor_miss"],
                primary_repair="open_brain_lesson_and_repair_surface_heating_reason",
            )
        ],
    )

    summary = payload["summary"]
    assert summary["automation_verdict"] == "repair_needed_after_truth"
    assert summary["focus_scored_icaos"] == ["KATL"]
    assert summary["newly_settled_icaos"] == ["KATL"]
    assert summary["active_p1_icaos"] == ["KATL"]
    assert summary["truth_miss_icaos"] == ["KATL"]
    assert payload["rows"][0]["monitor_status"] == "active_repair_after_truth"


def test_monitor_dedupes_seen_settled_rows(tmp_path: Path) -> None:
    truth = [truth_row(truth_bucket=83, audit_verdict="exact_hit", bucket_error=0)]
    gap = [gap_row(truth_audit_verdict="exact_hit", truth_bucket=83, bucket_error=0)]
    first = build(tmp_path, truth_rows=truth, gap_rows=gap)
    second = build(tmp_path, truth_rows=truth, gap_rows=gap)

    assert first["summary"]["newly_settled_icaos"] == ["KATL"]
    assert first["summary"]["newly_settled_appended"] == 1
    assert second["summary"]["newly_settled_icaos"] == []
    assert second["summary"]["newly_settled_appended"] == 0
