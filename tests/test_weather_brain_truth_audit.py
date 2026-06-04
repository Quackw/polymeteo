import json
from pathlib import Path

from scripts import weather_brain_truth_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "local_date": "2026-06-03",
        "market_unit": "C",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 34,
        "runner_up_buckets": [{"bucket": 33, "probability": 0.2}, {"bucket": 35, "probability": 0.18}],
        "confidence": 82,
        "heating_path": "accelerating",
        "source_trust": "high_weather_trust",
        "bucket_risk": "focused_bucket_risk",
        "why_this_bucket": "primary=34",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, brain_rows: list[dict], truth_rows: list[dict]) -> dict:
    brain = tmp_path / "brain.json"
    feature = tmp_path / "feature.jsonl"
    journal = tmp_path / "journal.jsonl"
    write_json(brain, {"generated_at_utc": "2026-06-04T00:00:00+00:00", "rows": brain_rows})
    write_jsonl(feature, truth_rows)
    return audit.build_payload(
        brain_json=brain,
        feature_log_jsonl=feature,
        journal_jsonl=journal,
        append_current=True,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_truth_audit_scores_exact_hit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row()],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 34, "truth_status": "market_confirmed"}],
    )

    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["summary"]["by_audit_verdict"]["exact_hit"] == 1
    assert payload["summary"]["usable_hit_rate"] == 1.0
    assert payload["rows"][0]["audit_verdict"] == "exact_hit"


def test_truth_audit_counts_runner_up_as_usable_hit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(primary_bucket=34, runner_up_buckets=[{"bucket": 33, "probability": 0.31}])],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 33}],
    )

    assert payload["summary"]["by_audit_verdict"]["runner_up_hit"] == 1
    assert payload["summary"]["usable_hit_rate"] == 1.0


def test_truth_audit_does_not_punish_context_only_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain_rows=[brain_row(brain_verdict="brain_blocked_source", primary_bucket=34)],
        truth_rows=[{"icao": "ZGSZ", "local_date": "2026-06-03", "truth_bucket": 32}],
    )

    assert payload["summary"]["by_audit_verdict"]["context_only_not_claimed"] == 1
    assert payload["summary"]["claimed_scored_snapshots"] == 0
    assert payload["summary"]["quality"] == "waiting_for_truth"


def test_truth_audit_marks_pending_truth(tmp_path: Path) -> None:
    payload = build(tmp_path, brain_rows=[brain_row()], truth_rows=[])

    assert payload["summary"]["by_audit_verdict"]["pending_truth"] == 1
    assert payload["rows"][0]["truth_bucket"] is None
