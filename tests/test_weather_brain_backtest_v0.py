import json
from pathlib import Path

from scripts import weather_brain_backtest_v0 as backtest


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, rows: list[dict], paper_summary: dict | None = None) -> dict:
    truth = tmp_path / "truth.json"
    paper = tmp_path / "paper.json"
    write_json(truth, {"rows": rows})
    write_json(paper, {"summary": paper_summary or {}})
    return backtest.build_payload(
        truth_audit_json=truth,
        paper_sim_json=paper,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def test_backtest_scores_exact_runner_and_miss(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "LTFM",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "core_confidence": "core_bucket_hold_watch",
                "heating_path": "peak_locked",
                "primary_bucket": 24,
                "truth_bucket": 24,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
            },
            {
                "icao": "KORD",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_primary_with_neighbor_watch",
                "core_confidence": "core_watch_only",
                "heating_path": "accelerating",
                "primary_bucket": 88,
                "runner_up_buckets": [{"bucket": 89}],
                "truth_bucket": 89,
                "audit_verdict": "runner_up_hit",
                "bucket_error": -1,
            },
            {
                "icao": "KMIA",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_primary_bucket_focus",
                "core_confidence": "core_watch_only",
                "heating_path": "building",
                "primary_bucket": 81,
                "truth_bucket": 83,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -2,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["scored_rows"] == 3
    assert summary["exact_rate"] == 0.3333
    assert summary["usable_rate"] == 0.6667
    assert summary["miss_rate"] == 0.3333
    assert summary["mean_abs_bucket_error"] == 1.0
    assert summary["quality_status"] == "repair_needed"
    assert summary["top_miss_icaos"] == ["KMIA"]


def test_backtest_waits_when_only_pending_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "UUWW",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_late_context",
                "primary_bucket": 24,
                "audit_verdict": "pending_truth",
            }
        ],
    )

    assert payload["summary"]["scored_rows"] == 0
    assert payload["summary"]["pending_truth_rows"] == 1
    assert payload["summary"]["quality_status"] == "waiting_for_settled_truth"
    assert payload["pending_rows"][0]["icao"] == "UUWW"


def test_backtest_includes_paper_overlay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        paper_summary={"paper_supported_rows": 9, "paper_closed_rows": 2, "paper_win_rate": 0.5},
    )

    assert payload["summary"]["paper_overlay"]["paper_supported_rows"] == 9
    assert payload["summary"]["paper_overlay"]["paper_closed_rows"] == 2
    assert payload["summary"]["paper_overlay"]["paper_win_rate"] == 0.5
