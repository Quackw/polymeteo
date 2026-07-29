from __future__ import annotations

from scripts import run_hard_source_external_proof as proof


def test_taipei_external_proof_detects_external_sources_disprove_market() -> None:
    row = proof.taipei_row()

    assert row["icao"] == "RCSS"
    assert row["proof_verdict"] == "hard_source_block"
    assert row["evidence_status"] in {
        "external_sources_disprove_market",
        "external_sources_support_market",
        "partial_source_override_wu_subset_unresolved",
    }
    assert "wu_iem=" in row["sample_summary"]


def test_seoul_row_marks_empty_wu_endpoint_as_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        proof,
        "seoul_probe_rows",
        lambda timeout: [
            {
                "local_date": "2026-03-24",
                "market_winning_bucket": "13°C",
                "iem_rksi_bucket": "14",
                "wu_web_v1_status": "ERROR:empty response",
                "market_matches_iem_rksi": "false",
                "market_matches_wu_web_v1": "",
                "wu_web_matches_iem": "",
            }
        ],
    )
    monkeypatch.setattr(proof, "read_json", lambda _path: {})

    row = proof.seoul_row(timeout=1)

    assert row["proof_verdict"] == "hard_source_block"
    assert row["evidence_status"] == "mixed_one_degree_gap_wu_unavailable"
    assert "wu_ok=0/1" in row["sample_summary"]


def test_chengdu_external_proof_keeps_block_until_threshold() -> None:
    row = proof.chengdu_row()

    assert row["icao"] == "ZUUU"
    assert row["proof_verdict"] in {"hard_source_block", "resolve_to_yellow"}
    assert "WU=" in row["market_external_match_rate"]


def test_shenzhen_external_proof_blocks_lau_fau_shan_identity(monkeypatch) -> None:
    monkeypatch.setattr(
        proof,
        "read_csv",
        lambda _path: [
            {
                "wu_web_v1_obs_name": "Lau Fau Shan",
                "market_matches_wu_web_v1": "false",
                "market_matches_iem_zgsz": "true",
                "wu_web_matches_iem": "false",
            }
        ],
    )
    row = proof.shenzhen_row()

    assert row["icao"] == "ZGSZ"
    assert row["proof_verdict"] == "hard_source_block"
    assert row["evidence_status"] == "endpoint_identity_conflict"
    assert "Lau Fau Shan" in row["sample_summary"]
