from core.source_first_seen_clock_v1 import (
    advance_first_seen_clock,
    metar_observation_identity,
)


def metar(raw: str, *, age: int = 0) -> dict:
    return {
        "raw": raw,
        "temp_c": 31.0,
        # Poll-relative fields must not change observation identity.
        "obs_age_min": age,
        "source": "metar_noaa",
    }


def test_repeated_metar_preserves_exact_first_seen_clock() -> None:
    first = advance_first_seen_clock(
        previous_observation_id=None,
        previous_first_seen_at_utc=None,
        payload=metar("LLBG 230720Z 29010KT CAVOK 31/22 Q1010"),
        received_at_utc="2026-08-23T07:22:56Z",
    )
    repeated = advance_first_seen_clock(
        previous_observation_id=first["source_observation_id"],
        previous_first_seen_at_utc=first["source_first_seen_at_utc"],
        payload=metar("LLBG 230720Z 29010KT CAVOK 31/22 Q1010", age=5),
        received_at_utc="2026-08-23T07:27:56Z",
    )
    assert repeated["status"] == "PROVEN"
    assert repeated["observation_changed"] is False
    assert repeated["source_first_seen_at_utc"] == "2026-08-23T07:22:56+00:00"


def test_new_metar_gets_new_identity_and_first_seen_clock() -> None:
    old = metar("LLBG 230720Z 29010KT CAVOK 31/22 Q1010")
    new = metar("LLBG 230750Z 29010KT CAVOK 32/22 Q1010")
    prior_id = metar_observation_identity(old)
    advanced = advance_first_seen_clock(
        previous_observation_id=prior_id,
        previous_first_seen_at_utc="2026-08-23T07:22:56Z",
        payload=new,
        received_at_utc="2026-08-23T07:53:04Z",
    )
    assert advanced["status"] == "PROVEN"
    assert advanced["observation_changed"] is True
    assert advanced["source_observation_id"] != prior_id
    assert advanced["source_first_seen_at_utc"] == "2026-08-23T07:53:04+00:00"


def test_revised_value_at_same_source_timestamp_gets_a_new_clock() -> None:
    first_payload = {
        "observed_at_utc": "2026-08-28T12:20:00+00:00",
        "temp_c": 29.0,
    }
    revised_payload = {
        "observed_at_utc": "2026-08-28T12:20:00+00:00",
        "temp_c": 30.0,
    }
    first = advance_first_seen_clock(
        previous_observation_id=None,
        previous_first_seen_at_utc=None,
        payload=first_payload,
        received_at_utc="2026-08-28T12:29:09Z",
    )
    revised = advance_first_seen_clock(
        previous_observation_id=first["source_observation_id"],
        previous_first_seen_at_utc=first["source_first_seen_at_utc"],
        previous_first_seen_by_id=first["source_first_seen_by_id"],
        payload=revised_payload,
        received_at_utc="2026-08-28T12:31:33Z",
    )

    assert revised["source_observation_id"] != first["source_observation_id"]
    assert revised["observation_changed"] is True
    assert revised["source_first_seen_at_utc"] == "2026-08-28T12:31:33+00:00"


def test_missing_source_identity_stays_no_evidence() -> None:
    result = advance_first_seen_clock(
        previous_observation_id=None,
        previous_first_seen_at_utc=None,
        payload={},
        received_at_utc="2026-08-23T07:53:04Z",
    )
    assert result["status"] == "NO_EVIDENCE"
    assert result["source_first_seen_at_utc"] is None


def test_interleaved_provider_payload_preserves_original_clock() -> None:
    first_a = advance_first_seen_clock(
        previous_observation_id=None,
        previous_first_seen_at_utc=None,
        payload=metar("LLBG 230720Z 29010KT CAVOK 31/22 Q1010"),
        received_at_utc="2026-08-23T07:22:56Z",
    )
    middle_b = advance_first_seen_clock(
        previous_observation_id=first_a["source_observation_id"],
        previous_first_seen_at_utc=first_a["source_first_seen_at_utc"],
        previous_first_seen_by_id=first_a["source_first_seen_by_id"],
        payload=metar("LLBG 230750Z 29010KT CAVOK 32/22 Q1010"),
        received_at_utc="2026-08-23T07:53:04Z",
    )
    repeated_a = advance_first_seen_clock(
        previous_observation_id=middle_b["source_observation_id"],
        previous_first_seen_at_utc=middle_b["source_first_seen_at_utc"],
        previous_first_seen_by_id=middle_b["source_first_seen_by_id"],
        payload=metar("LLBG 230720Z 29010KT CAVOK 31/22 Q1010", age=35),
        received_at_utc="2026-08-23T07:57:56Z",
    )
    assert repeated_a["observation_changed"] is False
    assert repeated_a["source_first_seen_at_utc"] == "2026-08-23T07:22:56+00:00"


def test_metar_and_speci_transport_prefixes_share_noaa_txt_identity() -> None:
    body = "KATL 300652Z 08004KT 10SM FEW250 24/21 A3015 RMK AO2 $"
    assert metar_observation_identity({"raw": f"METAR {body}"}) == (
        metar_observation_identity({"raw": body})
    )
    assert metar_observation_identity({"raw": f"SPECI {body}"}) == (
        metar_observation_identity({"raw": body})
    )
