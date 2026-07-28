from work.notify_weather_price_dislocation import build_message, find_events


def book(
    *,
    minute,
    token,
    bucket,
    bid,
    ask,
    city="Moscow 🇷🇺",
):
    return {
        "captured_at_utc": f"2026-07-28T11:{minute}:00+00:00",
        "event_slug": "highest-temperature-in-moscow-on-july-28-2026",
        "event_url": "https://polymarket.com/event/moscow",
        "token_id": token,
        "icao": "UUWW",
        "city": city,
        "local_date": "2026-07-28",
        "bucket_label": str(bucket),
        "bucket": float(bucket),
        "market_unit": "C",
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 80,
        "ask_depth_usd": 300,
        "fill_1usd": {
            "fully_filled": True,
            "avg_price": ask,
        },
        "book_hash": f"{token}-{minute}",
    }


def moscow_rows():
    return [
        book(minute="20", token="28", bucket=28, bid=0.75, ask=0.79),
        book(minute="20", token="29", bucket=29, bid=0.08, ask=0.16),
        book(minute="35", token="28", bucket=28, bid=0.061, ask=0.227),
        book(minute="35", token="29", bucket=29, bid=0.64, ask=0.72),
    ]


def test_moscow_dislocation_is_observation_not_ready():
    weather = {
        ("UUWW", "2026-07-28"): {
            "icao": "UUWW",
            "local_date": "2026-07-28",
            "recorded_at_utc": "2026-07-28T11:34:00+00:00",
            "weather_snapshot": {
                "current_temp_c": 29,
                "observed_max_c": 29,
                "source_conflict_flags": ["same_station_wrong_product"],
            },
            "decision": {"verdict": "HEATING_LIMITED"},
        }
    }
    events = find_events(moscow_rows(), weather)
    assert len(events) == 1
    event = events[0]
    assert event["bucket"] == "28"
    assert event["neighbour"]["bucket_label"] == "29"
    assert event["safety"] == {
        "ready": False,
        "opens_position": False,
        "changes_trade_filters": False,
        "observation_only": True,
    }
    text = build_message(event)
    assert "НЕ READY" in text
    assert "Bid: 75.0¢ → 6.1¢" in text
    assert "Ask: 79.0¢ → 22.7¢" in text
    assert "same_station_wrong_product" in text


def test_one_thin_or_isolated_quote_does_not_alert():
    rows = moscow_rows()
    rows[-1]["best_bid"] = 0.12
    assert find_events(rows, {}) == []


def test_non_executable_dip_does_not_alert():
    rows = moscow_rows()
    rows[2]["fill_1usd"]["fully_filled"] = False
    assert find_events(rows, {}) == []
