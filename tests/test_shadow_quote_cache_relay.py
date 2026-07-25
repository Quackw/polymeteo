from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from scripts.shadow_quote_cache_relay import relay


NOW = datetime(2026, 7, 26, 1, 0, tzinfo=timezone.utc)


def payload(generated: str, keys: list[str]) -> bytes:
    rows = []
    for key in keys:
        icao, local_date, side, bucket = key.split("|")
        rows.append({
            "quote_key": key,
            "icao": icao,
            "local_date": local_date,
            "side": side,
            "bucket_c": int(bucket),
            "price": 0.5,
        })
    return (json.dumps({
        "generated_at_utc": generated,
        "rows": rows,
    }, sort_keys=True) + "\n").encode()


def paths(tmp_path):
    return {
        "incoming": tmp_path / "incoming.json",
        "reference": tmp_path / "working.json",
        "shadow_cache": tmp_path / "shadow_candidate.json",
        "control": tmp_path / "relay_control.json",
    }


def run(tmp_path, incoming_content: bytes, reference_content: bytes, **overrides):
    selected = paths(tmp_path)
    selected["incoming"].write_bytes(incoming_content)
    selected["reference"].write_bytes(reference_content)
    report = relay(
        **selected,
        direction=overrides.pop("direction", "174-to-68"),
        now=NOW,
        max_age_seconds=overrides.pop("max_age_seconds", 180),
        min_keys=overrides.pop("min_keys", 3),
        max_key_loss_fraction=overrides.pop("max_key_loss_fraction", 0.34),
        **overrides,
    )
    return selected, report


def test_accepts_fresh_cache_and_atomically_writes_only_shadow_copy(tmp_path) -> None:
    keys = ["HKO|2026-07-26|YES|33", "HKO|2026-07-26|NO|33", "HKO|2026-07-26|YES|34"]
    reference = payload("2026-07-26T00:58:00Z", keys)
    candidate = payload("2026-07-26T00:59:00Z", keys)
    selected, report = run(tmp_path, candidate, reference)

    assert report["accepted"] is True
    assert report["working_cache_changed"] is False
    assert selected["reference"].read_bytes() == reference
    assert selected["shadow_cache"].read_bytes() == candidate
    assert report["shadow_cache_sha256"] == hashlib.sha256(candidate).hexdigest()
    assert report["candidate"]["age_seconds"] == 60
    assert report["comparison"]["missing_reference_keys"] == 0
    assert json.loads(selected["control"].read_text())["accepted"] is True
    assert not list(tmp_path.glob(".*.incoming"))


def test_rejects_stale_candidate_and_retains_last_good_shadow(tmp_path) -> None:
    keys = ["HKO|2026-07-26|YES|33", "HKO|2026-07-26|NO|33", "HKO|2026-07-26|YES|34"]
    stale = payload("2026-07-26T00:50:00Z", keys)
    reference = payload("2026-07-26T00:59:00Z", keys)
    selected = paths(tmp_path)
    selected["shadow_cache"].write_bytes(b"last-good-shadow")
    selected["incoming"].write_bytes(stale)
    selected["reference"].write_bytes(reference)
    report = relay(
        **selected,
        direction="174-to-68",
        now=NOW,
        max_age_seconds=180,
        min_keys=3,
        max_key_loss_fraction=0.05,
    )

    assert report["accepted"] is False
    assert "candidate:cache_stale" in report["issues"]
    assert selected["shadow_cache"].read_bytes() == b"last-good-shadow"
    assert selected["reference"].read_bytes() == reference
    assert json.loads(selected["control"].read_text())["accepted"] is False


def test_rejects_malformed_json_without_touching_working_cache(tmp_path) -> None:
    keys = ["HKO|2026-07-26|YES|33", "HKO|2026-07-26|NO|33", "HKO|2026-07-26|YES|34"]
    reference = payload("2026-07-26T00:59:00Z", keys)
    selected, report = run(tmp_path, b"{broken", reference)
    assert report["accepted"] is False
    assert "candidate:invalid_json" in report["issues"]
    assert not selected["shadow_cache"].exists()
    assert selected["reference"].read_bytes() == reference


def test_rejects_key_loss_beyond_configured_tolerance(tmp_path) -> None:
    reference_keys = [f"KSEA|2026-07-26|YES|{bucket}" for bucket in range(70, 80)]
    candidate_keys = reference_keys[:8]
    selected, report = run(
        tmp_path,
        payload("2026-07-26T00:59:00Z", candidate_keys),
        payload("2026-07-26T00:59:00Z", reference_keys),
        min_keys=5,
        max_key_loss_fraction=0.10,
    )
    assert report["accepted"] is False
    assert report["comparison"]["missing_reference_keys"] == 2
    assert report["comparison"]["allowed_missing_keys"] == 1
    assert "candidate:key_loss_exceeds_tolerance" in report["issues"]
    assert not selected["shadow_cache"].exists()


def test_rejects_below_absolute_minimum_even_when_loss_fraction_allows_it(tmp_path) -> None:
    keys = ["MPTO|2026-07-26|YES|32", "MPTO|2026-07-26|YES|33"]
    _, report = run(
        tmp_path,
        payload("2026-07-26T00:59:00Z", keys),
        payload("2026-07-26T00:59:00Z", keys),
        min_keys=3,
        max_key_loss_fraction=1.0,
    )
    assert report["accepted"] is False
    assert "candidate:below_minimum_keys" in report["issues"]


def test_rejects_duplicate_keys(tmp_path) -> None:
    keys = ["LTAC|2026-07-26|YES|17", "LTAC|2026-07-26|YES|18", "LTAC|2026-07-26|YES|19"]
    candidate = json.loads(payload("2026-07-26T00:59:00Z", keys))
    candidate["rows"].append(dict(candidate["rows"][0]))
    _, report = run(
        tmp_path,
        (json.dumps(candidate) + "\n").encode(),
        payload("2026-07-26T00:59:00Z", keys),
    )
    assert report["accepted"] is False
    assert "candidate:duplicate_quote_keys" in report["issues"]


def test_never_allows_shadow_or_control_path_to_equal_working_cache(tmp_path) -> None:
    keys = ["LEMD|2026-07-26|YES|29", "LEMD|2026-07-26|YES|30", "LEMD|2026-07-26|NO|30"]
    selected = paths(tmp_path)
    selected["incoming"].write_bytes(payload("2026-07-26T00:59:00Z", keys))
    selected["reference"].write_bytes(payload("2026-07-26T00:59:00Z", keys))
    original = selected["reference"].read_bytes()
    report = relay(
        incoming=selected["incoming"],
        reference=selected["reference"],
        shadow_cache=selected["reference"],
        control=selected["control"],
        direction="68-to-174",
        now=NOW,
        min_keys=3,
    )
    assert report["accepted"] is False
    assert "shadow_cache_collides_with_working_cache" in report["issues"]
    assert selected["reference"].read_bytes() == original
