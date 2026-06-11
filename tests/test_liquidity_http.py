import asyncio

from scripts.quant_intel.liquidity_http import (
    async_fetch_text_with_backoff,
    json_list,
    parse_clob_book,
    safe_float,
    target_date,
)


def test_safe_float_and_json_list_are_tolerant():
    assert safe_float("0.42") == 0.42
    assert safe_float("") is None
    assert json_list('["Yes","No"]') == ["Yes", "No"]
    assert json_list("not-json") == []


def test_target_date_accepts_iso_text():
    assert target_date("2026-05-01").isoformat() == "2026-05-01"


def test_parse_clob_book_returns_best_ask_and_depth():
    best_ask, depth = parse_clob_book('{"asks":[{"price":"0.12","size":"100"},{"price":"0.15","size":"200"}]}')
    assert best_ask == 0.12
    assert depth == 42.0


def test_async_fetch_text_with_backoff_retries_429_then_succeeds():
    attempts = []

    def fetcher(_url):
        attempts.append(len(attempts))
        if len(attempts) == 1:
            return (429, "")
        return (200, '{"ok":true}')

    text, status, error = asyncio.run(
        async_fetch_text_with_backoff(
            "https://example.com/test",
            fetcher=fetcher,
            max_attempts=2,
        )
    )

    assert text == '{"ok":true}'
    assert status == 200
    assert error is None
