from __future__ import annotations

from trading.project_polymarket_live_executor import (
    PolymarketLiveNotReady,
    PolymarketExecutorConfig,
    build_live_order_request,
    fetch_polymarket_order_status,
    live_readiness,
    submit_limit_buy_order,
    submit_limit_order,
)


def test_live_readiness_reports_missing_credentials_and_sdk() -> None:
    payload = live_readiness(PolymarketExecutorConfig())

    assert payload["status"] == "not_ready"
    assert "POLYMETEO_POLYMARKET_PRIVATE_KEY" in payload["missing"]
    assert "POLYMETEO_POLYMARKET_API_KEY" in payload["missing"]
    assert payload["safe_public_config"]["has_private_key"] is False


def test_fetch_polymarket_order_status_uses_get_order_client_shape() -> None:
    class FakeClient:
        def get_order(self, order_id):
            return {"orderID": order_id, "status": "matched"}

    payload = fetch_polymarket_order_status("order-1", client=FakeClient())

    assert payload["orderID"] == "order-1"
    assert payload["status"] == "matched"


def test_build_live_order_request_uses_no_token_and_caps_stake() -> None:
    order = {
        "icao": "ZSPD",
        "city": "Shanghai",
        "local_date": "2026-05-11",
        "bucket_c": 27,
        "side": "NO",
        "price": 0.5,
        "stake_usd": 10,
        "no_token_id": "no-token",
    }

    request = build_live_order_request(
        order,
        config=PolymarketExecutorConfig(max_stake_usd=1.0, min_size=0.01),
    )

    assert request["token_id"] == "no-token"
    assert request["side"] == "BUY"
    assert request["polymeteo_side"] == "NO"
    assert request["price"] == 0.5
    assert request["stake_usd"] == 1.0
    assert request["size"] == 2.0


def test_build_live_order_request_rounds_limit_price_to_cents() -> None:
    order = {
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-05-16",
        "bucket_c": 12,
        "side": "NO",
        "price": 0.645,
        "stake_usd": 1,
        "no_token_id": "no-token",
    }

    request = build_live_order_request(
        order,
        config=PolymarketExecutorConfig(max_stake_usd=1.0, min_size=0.01),
    )

    assert request["price"] == 0.65
    assert request["size"] == 1.54


def test_build_live_order_request_prefers_fresh_quote_ask_over_stale_order_price() -> None:
    class Quote:
        best_no_ask = 0.51
        no_price = 0.49
        no_token_id = "fresh-no-token"

    order = {
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-05-17",
        "bucket_c": 14,
        "side": "NO",
        "price": 0.485,
        "stake_usd": 3,
        "no_token_id": "stale-no-token",
    }

    request = build_live_order_request(
        order,
        config=PolymarketExecutorConfig(max_stake_usd=3.0, min_size=5.0),
        quote=Quote(),
    )

    assert request["token_id"] == "stale-no-token"
    assert request["price"] == 0.51
    assert request["stake_usd"] == 3.0
    assert request["size"] >= 5.0


def test_build_live_order_request_bumps_stake_when_fresh_quote_needs_more() -> None:
    class Quote:
        best_no_ask = 0.51
        no_token_id = "fresh-no-token"

    order = {
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-05-17",
        "bucket_c": 14,
        "side": "NO",
        "price": 0.50,
        "stake_usd": 2.50,
        "no_token_id": "stale-no-token",
    }

    request = build_live_order_request(
        order,
        config=PolymarketExecutorConfig(max_stake_usd=3.0, min_size=5.0),
        quote=Quote(),
    )

    assert request["price"] == 0.51
    assert request["stake_usd"] == 2.55
    assert request["size"] >= 5.0


def test_build_live_order_request_blocks_large_fresh_price_drift() -> None:
    class Quote:
        best_no_ask = 0.59
        no_token_id = "fresh-no-token"

    order = {
        "icao": "LTAC",
        "city": "Ankara",
        "local_date": "2026-05-17",
        "bucket_c": 18,
        "side": "NO",
        "price": 0.535,
        "stake_usd": 3,
        "no_token_id": "stale-no-token",
    }

    try:
        build_live_order_request(
            order,
            config=PolymarketExecutorConfig(max_stake_usd=3.0, min_size=5.0),
            quote=Quote(),
        )
    except PolymarketLiveNotReady as exc:
        assert "fresh_price_drift:0.59>0.54+0.04" in str(exc)
    else:  # pragma: no cover - assertion style for older pytest.
        raise AssertionError("expected fresh price drift to block the order")


def test_build_live_order_request_rounds_size_up_to_keep_min_notional() -> None:
    order = {
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-05-16",
        "bucket_c": 12,
        "side": "NO",
        "price": 0.675,
        "stake_usd": 1,
        "no_token_id": "no-token",
    }

    request = build_live_order_request(
        order,
        config=PolymarketExecutorConfig(max_stake_usd=1.0, min_size=0.01),
    )

    assert request["price"] == 0.68
    assert request["size"] == 1.48
    assert request["price"] * request["size"] >= 1.0


def test_build_live_order_request_blocks_when_min_shares_exceed_stake() -> None:
    order = {
        "icao": "LTAC",
        "city": "Ankara",
        "local_date": "2026-05-16",
        "bucket_c": 21,
        "side": "NO",
        "price": 0.595,
        "stake_usd": 1,
        "no_token_id": "no-token",
    }

    try:
        build_live_order_request(order, config=PolymarketExecutorConfig(max_stake_usd=1.0, min_size=5.0))
    except PolymarketLiveNotReady as exc:
        assert "min_order_size_requires_stake" in str(exc)
    else:
        raise AssertionError("expected min-order-size block")


def test_submit_limit_buy_order_with_fake_client() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.created = None
            self.posted = None

        def create_order(self, order_args, options=None):
            self.created = order_args
            self.options = options
            return {"signed": True, "order_args": order_args}

        def post_order(self, signed_order, order_type):
            self.posted = (signed_order, order_type)
            return {"success": True, "orderID": "order-1", "status": "open"}

    client = FakeClient()
    response = submit_limit_buy_order(
        client,
        {"token_id": "token-1", "price": 0.25, "size": 4, "order_type": "GTC"},
        config=PolymarketExecutorConfig(neg_risk=True),
    )

    assert response["success"] is True
    assert response["orderID"] == "order-1"
    token_id = client.created["token_id"] if isinstance(client.created, dict) else client.created.token_id
    price = client.created["price"] if isinstance(client.created, dict) else client.created.price
    assert token_id == "token-1"
    assert price == 0.25


def test_submit_limit_order_can_submit_sell_with_fake_client() -> None:
    class FakeClient:
        def __init__(self) -> None:
            self.created = None
            self.posted = None

        def create_order(self, order_args, options=None):
            self.created = order_args
            self.options = options
            return {"signed": True, "order_args": order_args}

        def post_order(self, signed_order, order_type):
            self.posted = (signed_order, order_type)
            return {"success": True, "orderID": "order-2", "status": "open"}

    client = FakeClient()
    response = submit_limit_order(
        client,
        {"token_id": "token-1", "price": 0.31, "size": 5, "side": "SELL", "order_type": "GTC"},
        config=PolymarketExecutorConfig(neg_risk=True),
    )

    assert response["success"] is True
    assert response["orderID"] == "order-2"
    side = client.created["side"] if isinstance(client.created, dict) else client.created.side
    token_id = client.created["token_id"] if isinstance(client.created, dict) else client.created.token_id
    assert side == "SELL"
    assert token_id == "token-1"


def test_submit_limit_order_rejects_unknown_clob_side() -> None:
    class FakeClient:
        pass

    try:
        submit_limit_order(FakeClient(), {"token_id": "token-1", "price": 0.25, "size": 5, "side": "SHORT"})
    except PolymarketLiveNotReady as exc:
        assert "unsupported CLOB order side: SHORT" in str(exc)
    else:
        raise AssertionError("expected unsupported side to be blocked")


def test_submit_limit_buy_order_maps_clob_create_reject_to_not_ready() -> None:
    class FakeClient:
        def create_order(self, _order_args, _options=None):
            raise ValueError("Invalid order inputs")

        def post_order(self, _signed_order, _order_type):
            raise AssertionError("post_order should not be called")

    try:
        submit_limit_buy_order(
            FakeClient(),
            {"token_id": "token-1", "price": 0.25, "size": 5, "order_type": "GTC"},
        )
    except PolymarketLiveNotReady as exc:
        assert "clob_create_order_rejected:ValueError:Invalid order inputs" in str(exc)
    else:
        raise AssertionError("expected create-order rejection to become PolymarketLiveNotReady")


def test_submit_limit_buy_order_maps_clob_post_reject_to_not_ready() -> None:
    class FakeClient:
        def create_order(self, _order_args, _options=None):
            return {"signed": True}

        def post_order(self, _signed_order, _order_type):
            raise RuntimeError("order_version_mismatch")

    try:
        submit_limit_buy_order(
            FakeClient(),
            {"token_id": "token-1", "price": 0.25, "size": 5, "order_type": "GTC"},
        )
    except PolymarketLiveNotReady as exc:
        assert "clob_post_order_rejected:RuntimeError:order_version_mismatch" in str(exc)
    else:
        raise AssertionError("expected post-order rejection to become PolymarketLiveNotReady")
