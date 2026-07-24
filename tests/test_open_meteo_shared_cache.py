import io
import json
import urllib.error

import pytest

from core.open_meteo_shared_cache import (
    OpenMeteoCooldownError,
    fetch_json,
)


class JsonResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


def response(payload):
    return JsonResponse(json.dumps(payload).encode("utf-8"))


def test_exact_request_is_reused_without_second_network_call(tmp_path):
    clock = [1000.0]
    calls = []

    def opener(request, timeout):
        calls.append((request.full_url, timeout))
        return response({"value": 7})

    first, first_meta = fetch_json(
        "https://api.open-meteo.com/v1/forecast?a=1",
        cache_dir=tmp_path,
        timeout=2,
        ttl_seconds=60,
        min_interval_seconds=0,
        opener=opener,
        now_fn=lambda: clock[0],
    )
    clock[0] += 30
    second, second_meta = fetch_json(
        "https://api.open-meteo.com/v1/forecast?a=1",
        cache_dir=tmp_path,
        timeout=2,
        ttl_seconds=60,
        min_interval_seconds=0,
        opener=opener,
        now_fn=lambda: clock[0],
    )

    assert first == second == {"value": 7}
    assert len(calls) == 1
    assert first_meta["cache_status"] == "network_refresh"
    assert second_meta["cache_status"] == "fresh_hit"
    assert second_meta["network_requested"] is False


def test_first_429_blocks_other_process_request_without_retry_storm(tmp_path):
    clock = [2000.0]
    calls = []

    def limited(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            {"Retry-After": "300"},
            None,
        )

    with pytest.raises(urllib.error.HTTPError) as first:
        fetch_json(
            "https://api.open-meteo.com/v1/ecmwf?a=1",
            cache_dir=tmp_path,
            timeout=2,
            min_interval_seconds=0,
            opener=limited,
            now_fn=lambda: clock[0],
        )
    assert first.value.open_meteo_metadata["network_requested"] is True

    with pytest.raises(OpenMeteoCooldownError) as second:
        fetch_json(
            "https://api.open-meteo.com/v1/gfs?a=2",
            cache_dir=tmp_path,
            timeout=2,
            min_interval_seconds=0,
            opener=limited,
            now_fn=lambda: clock[0],
        )

    assert len(calls) == 1
    assert second.value.open_meteo_metadata["cache_status"] == "cooldown_blocked"
    assert second.value.open_meteo_metadata["network_requested"] is False


def test_stale_exact_response_is_explicit_during_429_backoff(tmp_path):
    clock = [3000.0]
    calls = [0]

    def opener(request, timeout):
        calls[0] += 1
        if calls[0] == 1:
            return response({"forecast": [1, 2, 3]})
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            {},
            None,
        )

    url = "https://api.open-meteo.com/v1/forecast?same=request"
    fetch_json(
        url,
        cache_dir=tmp_path,
        timeout=2,
        ttl_seconds=10,
        min_interval_seconds=0,
        opener=opener,
        now_fn=lambda: clock[0],
    )
    clock[0] += 20
    payload, metadata = fetch_json(
        url,
        cache_dir=tmp_path,
        timeout=2,
        ttl_seconds=10,
        stale_if_error_seconds=60,
        min_interval_seconds=0,
        opener=opener,
        now_fn=lambda: clock[0],
    )

    assert payload == {"forecast": [1, 2, 3]}
    assert metadata["cache_status"] == "stale_hit_after_http_error"
    assert metadata["stale"] is True
    assert metadata["http_status"] == 429
