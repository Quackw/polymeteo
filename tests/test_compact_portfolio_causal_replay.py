import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.replay_compact_portfolio_causal import replay


BASE = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)


def intent(*, city="Test city", token="yes", placed=BASE, book=BASE - timedelta(seconds=10), key="one"):
    return {
        "order_key": key, "city": city, "market_date": "2026-07-25", "token_id": token,
        "placed_at_utc": placed.isoformat(), "expires_at_utc": (placed + timedelta(minutes=2)).isoformat(),
        "book_captured_at_utc": book.isoformat(), "book_age_seconds": (placed - book).total_seconds(),
        "stake_usd": 1.0, "requested_shares": 5.0, "limit_price": 0.20,
    }


def write_books(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def book(time: datetime, token="yes", *, ask=0.20, bid=0.20, size=6.0):
    return {"captured_at_utc": time.isoformat(), "token_id": token, "book_hash": time.isoformat(), "asks_top": [{"price": ask, "size": size}], "bids_top": [{"price": bid, "size": size}]}


def test_future_book_and_negative_age_are_rejected(tmp_path: Path) -> None:
    result = replay([intent(key="future", book=BASE + timedelta(seconds=1)), intent(key="negative", book=BASE - timedelta(seconds=1)) | {"book_age_seconds": -1}], [write_books(tmp_path / "books.jsonl", [])], None)
    assert {row["reason"] for row in result["rejected_intents"]} == {"future_book_at_entry", "negative_book_age"}


def test_fill_requires_later_full_visible_depth(tmp_path: Path) -> None:
    rows = [book(BASE, size=99), book(BASE + timedelta(seconds=1), size=4), book(BASE + timedelta(seconds=2), size=5)]
    result = replay([intent()], [write_books(tmp_path / "books.jsonl", rows)], None)
    order = result["orders"][0]
    assert order["filled_at_utc"] == (BASE + timedelta(seconds=2)).isoformat()
    assert order["status"] == "filled"


def test_second_position_same_city_and_date_is_rejected(tmp_path: Path) -> None:
    result = replay([intent(key="one"), intent(key="two", token="other", placed=BASE + timedelta(seconds=1))], [write_books(tmp_path / "books.jsonl", [])], None)
    assert result["accepted_intents"] == 1
    assert result["rejected_intents"][0]["reason"] == "overlapping_city_date"


def test_out_of_order_book_stream_is_rejected(tmp_path: Path) -> None:
    path = write_books(tmp_path / "books.jsonl", [book(BASE + timedelta(seconds=2)), book(BASE + timedelta(seconds=1))])
    with pytest.raises(ValueError, match="moves backwards"):
        replay([intent()], [path], None)


def test_settlement_before_fill_cannot_close_order(tmp_path: Path) -> None:
    books = write_books(tmp_path / "books.jsonl", [book(BASE + timedelta(seconds=2))])
    cache = {
        "event": {
            "markets": [{
                "closed": True, "umaResolutionStatus": "resolved",
                "closedTime": (BASE + timedelta(seconds=1)).isoformat(),
                "clobTokenIds": json.dumps(["yes"]), "outcomePrices": json.dumps(["1"]),
            }]
        }
    }
    settlement = tmp_path / "settlement.json"
    settlement.write_text(json.dumps(cache), encoding="utf-8")
    result = replay([intent()], [books], settlement)
    assert result["orders"][0]["status"] == "filled"
