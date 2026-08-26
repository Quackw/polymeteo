#!/usr/bin/env python3
"""Guarded Polymarket live execution adapter for Polymeteo.

This module is intentionally narrow: it converts an already-approved
Polymeteo auto-bot order into a Polymarket CLOB limit order. It never
decides what to trade. It only performs readiness checks, resolves the market
token, builds a bounded order request, and submits through the official
Polymarket Python CLOB SDK when all live safety flags are present.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from project_paths import BASE_DIR
from trading.project_trade_tickets import normalize_side, safe_float


POLYMARKET_HOST = "https://clob.polymarket.com"
POLYGON_CHAIN_ID = 137
DEFAULT_SIGNATURE_TYPE = 1  # POLY_PROXY / embedded wallet flow for hosted Polymarket accounts.
DEFAULT_MIN_ORDER_SIZE_SHARES = 5.0
LIVE_READINESS_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_live_readiness.json"
LIVE_READINESS_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_live_readiness.md"


class PolymarketLiveExecutorError(RuntimeError):
    """Base live adapter error."""


class PolymarketLiveNotReady(PolymarketLiveExecutorError):
    """Raised when SDK, credentials, token ids, or order bounds are not ready."""


@dataclass(frozen=True)
class PolymarketExecutorConfig:
    host: str = POLYMARKET_HOST
    chain_id: int = POLYGON_CHAIN_ID
    private_key: str = ""
    api_key: str = ""
    api_secret: str = ""
    api_passphrase: str = ""
    funder_address: str = ""
    signature_type: int = DEFAULT_SIGNATURE_TYPE
    max_stake_usd: float = 1.0
    min_price: float = 0.01
    max_price: float = 0.95
    min_size: float = 0.01
    max_fresh_price_drift: float = 0.04
    order_type: str = "GTC"
    neg_risk: bool = True


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _env_first(source: Mapping[str, str], *names: str, default: str = "") -> str:
    for name in names:
        value = source.get(name)
        if value:
            return str(value)
    return default


def _float_env(source: Mapping[str, str], name: str, default: float) -> float:
    parsed = safe_float(source.get(name))
    return float(parsed) if parsed is not None and parsed > 0 else default


def _int_env(source: Mapping[str, str], name: str, default: int) -> int:
    try:
        parsed = int(str(source.get(name) or ""))
    except ValueError:
        return default
    return parsed if parsed >= 0 else default


def _bool_env(source: Mapping[str, str], name: str, default: bool) -> bool:
    value = source.get(name)
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default


def load_polymarket_executor_config(env: Optional[Mapping[str, str]] = None) -> PolymarketExecutorConfig:
    source = os.environ if env is None else env
    return PolymarketExecutorConfig(
        host=str(source.get("POLYMETEO_POLYMARKET_HOST") or POLYMARKET_HOST),
        chain_id=_int_env(source, "POLYMETEO_POLYMARKET_CHAIN_ID", POLYGON_CHAIN_ID),
        private_key=_env_first(source, "POLYMETEO_POLYMARKET_PRIVATE_KEY", "PRIVATE_KEY"),
        api_key=_env_first(source, "POLYMETEO_POLYMARKET_API_KEY", "POLYMARKET_API_KEY", "API_KEY"),
        api_secret=_env_first(source, "POLYMETEO_POLYMARKET_API_SECRET", "POLYMARKET_API_SECRET", "SECRET"),
        api_passphrase=_env_first(
            source,
            "POLYMETEO_POLYMARKET_API_PASSPHRASE",
            "POLYMARKET_API_PASSPHRASE",
            "PASSPHRASE",
        ),
        funder_address=_env_first(
            source,
            "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
            "POLYMETEO_POLYMARKET_DEPOSIT_WALLET_ADDRESS",
            "DEPOSIT_WALLET_ADDRESS",
            "FUNDER_ADDRESS",
        ),
        signature_type=_int_env(source, "POLYMETEO_POLYMARKET_SIGNATURE_TYPE", DEFAULT_SIGNATURE_TYPE),
        max_stake_usd=_float_env(source, "POLYMETEO_LIVE_MAX_STAKE_USD", 1.0),
        min_price=_float_env(source, "POLYMETEO_LIVE_MIN_PRICE", 0.01),
        max_price=_float_env(source, "POLYMETEO_LIVE_MAX_PRICE", 0.95),
        min_size=max(
            DEFAULT_MIN_ORDER_SIZE_SHARES,
            _float_env(source, "POLYMETEO_LIVE_MIN_SIZE", DEFAULT_MIN_ORDER_SIZE_SHARES),
        ),
        max_fresh_price_drift=_float_env(source, "POLYMETEO_LIVE_MAX_FRESH_PRICE_DRIFT", 0.04),
        order_type=str(source.get("POLYMETEO_LIVE_ORDER_TYPE") or "GTC").upper(),
        neg_risk=_bool_env(source, "POLYMETEO_POLYMARKET_NEG_RISK", True),
    )


def sdk_status() -> Dict[str, Any]:
    v2 = importlib.util.find_spec("py_clob_client_v2") is not None
    legacy = importlib.util.find_spec("py_clob_client") is not None
    selected = "py_clob_client_v2" if v2 else "py_clob_client" if legacy else None
    return {"v2_available": v2, "legacy_available": legacy, "selected": selected, "available": bool(selected)}


def live_readiness(config: Optional[PolymarketExecutorConfig] = None) -> Dict[str, Any]:
    cfg = config or load_polymarket_executor_config()
    missing = []
    if not cfg.private_key:
        missing.append("POLYMETEO_POLYMARKET_PRIVATE_KEY")
    if not cfg.api_key:
        missing.append("POLYMETEO_POLYMARKET_API_KEY")
    if not cfg.api_secret:
        missing.append("POLYMETEO_POLYMARKET_API_SECRET")
    if not cfg.api_passphrase:
        missing.append("POLYMETEO_POLYMARKET_API_PASSPHRASE")
    if not cfg.funder_address:
        missing.append("POLYMETEO_POLYMARKET_FUNDER_ADDRESS")

    sdk = sdk_status()
    blockers = list(missing)
    if not sdk["available"]:
        blockers.append("py-clob-client-v2 or py-clob-client package")

    return {
        "generated_at_utc": now_utc(),
        "schema_version": 1,
        "status": "ready" if not blockers else "not_ready",
        "sdk": sdk,
        "missing": missing,
        "blockers": blockers,
        "safe_public_config": {
            "host": cfg.host,
            "chain_id": cfg.chain_id,
            "signature_type": cfg.signature_type,
            "max_stake_usd": cfg.max_stake_usd,
            "min_price": cfg.min_price,
            "max_price": cfg.max_price,
            "min_size": cfg.min_size,
            "max_fresh_price_drift": cfg.max_fresh_price_drift,
            "order_type": cfg.order_type,
            "has_private_key": bool(cfg.private_key),
            "has_api_key": bool(cfg.api_key),
            "has_api_secret": bool(cfg.api_secret),
            "has_api_passphrase": bool(cfg.api_passphrase),
            "has_funder_address": bool(cfg.funder_address),
        },
    }


def _quote_value(quote: Any, name: str) -> Any:
    if quote is None:
        return None
    if isinstance(quote, Mapping):
        return quote.get(name)
    return getattr(quote, name, None)


def select_token_id(order: Mapping[str, Any], quote: Any = None) -> str:
    side = normalize_side(order.get("side"))
    if side is None:
        raise PolymarketLiveNotReady("order side must be YES or NO")
    direct = order.get("token_id")
    if direct:
        return str(direct)
    field = "no_token_id" if side == "NO" else "yes_token_id"
    value = order.get(field) or _quote_value(quote, field)
    if not value:
        raise PolymarketLiveNotReady(f"missing {field}; cannot submit live order")
    return str(value)


def select_limit_price(order: Mapping[str, Any], quote: Any = None) -> float:
    side = normalize_side(order.get("side"))
    candidates = []
    if side == "NO":
        candidates.append(order.get("limit_price"))
        candidates.extend([_quote_value(quote, "best_no_ask"), _quote_value(quote, "no_price")])
        candidates.extend([order.get("price"), order.get("no_price")])
    else:
        candidates.append(order.get("limit_price"))
        candidates.extend([_quote_value(quote, "best_yes_ask"), _quote_value(quote, "yes_price")])
        candidates.extend([order.get("price"), order.get("yes_price")])
    for value in candidates:
        parsed = safe_float(value)
        if parsed is not None and 0.0 < parsed < 1.0:
            return round(float(parsed), 2)
    raise PolymarketLiveNotReady("missing valid limit price")


def build_live_order_request(
    order: Mapping[str, Any],
    *,
    config: Optional[PolymarketExecutorConfig] = None,
    quote: Any = None,
) -> Dict[str, Any]:
    cfg = config or load_polymarket_executor_config()
    side = normalize_side(order.get("side"))
    if side is None:
        raise PolymarketLiveNotReady("order side must be YES or NO")
    token_id = select_token_id(order, quote=quote)
    price = select_limit_price(order, quote=quote)
    if quote is not None:
        stale_price = select_limit_price(order, quote=None)
        if price > stale_price + cfg.max_fresh_price_drift:
            raise PolymarketLiveNotReady(
                "fresh_price_drift:"
                f"{price:.2f}>{stale_price:.2f}+{cfg.max_fresh_price_drift:.2f}"
            )
    if price < cfg.min_price or price > cfg.max_price:
        raise PolymarketLiveNotReady(f"limit price {price} outside allowed range {cfg.min_price}-{cfg.max_price}")

    requested_stake = safe_float(order.get("stake_usd")) or cfg.max_stake_usd
    stake = min(float(requested_stake), cfg.max_stake_usd)
    min_notional = round(price * cfg.min_size, 6)
    if min_notional > stake and min_notional <= cfg.max_stake_usd:
        stake = min_notional
    if min_notional > stake:
        raise PolymarketLiveNotReady(
            "min_order_size_requires_stake:"
            f"{min_notional:.2f}>{stake:.2f} at price {price:.2f} "
            f"for {cfg.min_size:g} shares"
        )

    # CLOB validation can reject orders whose rounded size makes notional dip
    # just below the intended stake (for example 1.47 * 0.68 = 0.9996).
    size = max(cfg.min_size, round(math.ceil((stake / price) * 100.0) / 100.0, 2))
    if size < cfg.min_size:
        raise PolymarketLiveNotReady(f"computed size {size} below min size {cfg.min_size}")

    return {
        "token_id": token_id,
        "side": "BUY",
        "polymeteo_side": side,
        "price": price,
        "size": size,
        "stake_usd": round(stake, 6),
        "order_type": cfg.order_type,
        "icao": order.get("icao"),
        "city": order.get("city"),
        "local_date": order.get("local_date"),
        "bucket_c": order.get("bucket_c"),
        "polymarket_url": order.get("polymarket_url"),
    }


async def resolve_quote_for_order_async(order: Mapping[str, Any]) -> Any:
    from scripts.quant_intel.liquidity_profiler import CITY_SLUGS, fetch_live_market_quote

    icao = str(order.get("icao") or "").upper()
    city_slug = CITY_SLUGS.get(icao)
    if not city_slug:
        raise PolymarketLiveNotReady(f"missing city slug for {icao}")
    if not order.get("local_date") or order.get("bucket_c") is None:
        raise PolymarketLiveNotReady("missing local_date or bucket_c for quote resolution")
    return await fetch_live_market_quote(
        icao=icao,
        city_slug=city_slug,
        target_local_date=order.get("local_date"),
        target_strike=order.get("bucket_c"),
        market_kind="tmax",
    )


def resolve_quote_for_order(order: Mapping[str, Any]) -> Any:
    return asyncio.run(resolve_quote_for_order_async(order))


def _make_api_creds(module_name: str, config: PolymarketExecutorConfig) -> Any:
    if module_name == "py_clob_client_v2":
        module = __import__("py_clob_client_v2", fromlist=["ApiCreds"])
        return module.ApiCreds(
            api_key=config.api_key,
            api_secret=config.api_secret,
            api_passphrase=config.api_passphrase,
        )
    from py_clob_client.clob_types import ApiCreds

    return ApiCreds(
        api_key=config.api_key,
        api_secret=config.api_secret,
        api_passphrase=config.api_passphrase,
    )


def create_clob_client(config: Optional[PolymarketExecutorConfig] = None) -> Any:
    cfg = config or load_polymarket_executor_config()
    readiness = live_readiness(cfg)
    if readiness["status"] != "ready":
        raise PolymarketLiveNotReady("live executor not ready: " + ", ".join(readiness["blockers"]))

    selected = readiness["sdk"]["selected"]
    creds = _make_api_creds(str(selected), cfg)
    if selected == "py_clob_client_v2":
        from py_clob_client_v2 import ClobClient

        return ClobClient(
            host=cfg.host,
            chain_id=cfg.chain_id,
            key=cfg.private_key,
            creds=creds,
            signature_type=cfg.signature_type,
            funder=cfg.funder_address,
        )

    from py_clob_client.client import ClobClient

    return ClobClient(
        host=cfg.host,
        key=cfg.private_key,
        chain_id=cfg.chain_id,
        creds=creds,
        signature_type=cfg.signature_type,
        funder=cfg.funder_address,
    )


def _load_order_types(*, use_v2: bool = False) -> Dict[str, Any]:
    if use_v2:
        try:
            from py_clob_client_v2.clob_types import OrderArgsV2, OrderType

            return {"BUY": "BUY", "SELL": "SELL", "OrderArgs": OrderArgsV2, "OrderType": OrderType}
        except Exception:
            pass
    try:
        from py_clob_client.clob_types import OrderArgs, OrderType

        try:
            from py_clob_client.constants import BUY, SELL
        except Exception:
            BUY = "BUY"
            SELL = "SELL"
        return {"BUY": BUY, "SELL": SELL, "OrderArgs": OrderArgs, "OrderType": OrderType}
    except Exception:
        pass
    try:
        from py_clob_client_v2.clob_types import OrderArgsV2, OrderType

        return {"BUY": "BUY", "SELL": "SELL", "OrderArgs": OrderArgsV2, "OrderType": OrderType}
    except Exception:
        return {"BUY": "BUY", "SELL": "SELL", "OrderArgs": None, "OrderType": None}


def submit_limit_order(
    client: Any,
    request: Mapping[str, Any],
    *,
    config: Optional[PolymarketExecutorConfig] = None,
    side: Optional[str] = None,
) -> Dict[str, Any]:
    cfg = config or PolymarketExecutorConfig()
    client_module = str(getattr(client.__class__, "__module__", ""))
    types = _load_order_types(use_v2=client_module.startswith("py_clob_client_v2"))
    order_args_cls = types["OrderArgs"]
    order_type_cls = types["OrderType"]
    requested_side = str(side or request.get("side") or "BUY").upper()
    if requested_side not in {"BUY", "SELL"}:
        raise PolymarketLiveNotReady(f"unsupported CLOB order side: {requested_side}")
    clob_side = types[requested_side]

    if hasattr(client, "create_order") and hasattr(client, "post_order"):
        if order_args_cls is not None:
            order_args = order_args_cls(
                price=float(request["price"]),
                size=float(request["size"]),
                side=clob_side,
                token_id=str(request["token_id"]),
            )
        else:
            order_args = {
                "price": float(request["price"]),
                "size": float(request["size"]),
                "side": clob_side,
                "token_id": str(request["token_id"]),
            }
        use_v2 = client_module.startswith("py_clob_client_v2")
        create_options = None
        try:
            if use_v2:
                from py_clob_client_v2.clob_types import PartialCreateOrderOptions
            else:
                from py_clob_client.clob_types import PartialCreateOrderOptions

            create_options = PartialCreateOrderOptions(neg_risk=cfg.neg_risk)
        except Exception:
            create_options = None
        try:
            signed_order = client.create_order(order_args, create_options)
        except Exception as exc:
            raise PolymarketLiveNotReady(
                f"clob_create_order_rejected:{type(exc).__name__}:{str(exc)[:220]}"
            ) from exc
        order_type = getattr(order_type_cls, str(request.get("order_type") or "GTC"), request.get("order_type"))
        try:
            response = client.post_order(signed_order, order_type)
        except Exception as exc:
            raise PolymarketLiveNotReady(
                f"clob_post_order_rejected:{type(exc).__name__}:{str(exc)[:220]}"
            ) from exc
        return dict(response or {})

    if hasattr(client, "create_and_post_order"):
        response = client.create_and_post_order(dict(request))
        return dict(response or {})

    raise PolymarketLiveNotReady("CLOB client does not expose a supported order submission method")


def submit_limit_buy_order(
    client: Any,
    request: Mapping[str, Any],
    *,
    config: Optional[PolymarketExecutorConfig] = None,
) -> Dict[str, Any]:
    return submit_limit_order(client, request, config=config, side="BUY")


def execute_polymarket_live_order(
    order: Mapping[str, Any],
    _auto_bot_config: Any = None,
    *,
    config: Optional[PolymarketExecutorConfig] = None,
    client: Any = None,
    quote: Any = None,
) -> Dict[str, Any]:
    cfg = config or load_polymarket_executor_config()
    quote = quote
    if not (order.get("token_id") or order.get("yes_token_id") or order.get("no_token_id")):
        quote = resolve_quote_for_order(order)
    request = build_live_order_request(order, config=cfg, quote=quote)
    clob_client = client or create_clob_client(cfg)
    response = submit_limit_order(clob_client, request, config=cfg)
    return {
        "status": "live_submitted",
        "execution_mode": "live",
        "real_polymarket_order_sent": True,
        "request": request,
        "polymarket_response": response,
        "order_id": response.get("orderID") or response.get("orderId") or response.get("id"),
    }


def fetch_polymarket_order_status(
    order_id: str,
    *,
    config: Optional[PolymarketExecutorConfig] = None,
    client: Any = None,
) -> Dict[str, Any]:
    """Fetch a submitted CLOB order status by id using the installed SDK shape."""
    order_id_text = str(order_id or "").strip()
    if not order_id_text:
        raise PolymarketLiveNotReady("missing order_id for status check")
    clob_client = client or create_clob_client(config)
    response: Any
    if hasattr(clob_client, "get_order"):
        response = clob_client.get_order(order_id_text)
    elif hasattr(clob_client, "get_order_by_id"):
        response = clob_client.get_order_by_id(order_id_text)
    elif hasattr(clob_client, "get_orders"):
        try:
            response = clob_client.get_orders({"id": order_id_text})
        except TypeError:
            response = clob_client.get_orders()
        if isinstance(response, list):
            response = next(
                (
                    item
                    for item in response
                    if str((item or {}).get("orderID") or (item or {}).get("orderId") or (item or {}).get("id") or "")
                    == order_id_text
                ),
                {},
            )
    else:
        raise PolymarketLiveNotReady("CLOB client does not expose an order status method")
    payload = dict(response or {}) if isinstance(response, Mapping) else {"raw_response": response}
    payload.setdefault("orderID", order_id_text)
    return payload


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def render_readiness_markdown(payload: Mapping[str, Any]) -> str:
    cfg = payload.get("safe_public_config") or {}
    sdk = payload.get("sdk") or {}
    blockers = payload.get("blockers") or []
    lines = [
        "# Polymeteo Live Trading Readiness",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"Status: **{payload.get('status')}**",
        f"SDK: **{sdk.get('selected') or 'missing'}**",
        f"Host: `{cfg.get('host')}` / chain `{cfg.get('chain_id')}` / signature `{cfg.get('signature_type')}`",
        f"Max stake: `${cfg.get('max_stake_usd')}`; price bounds: `{cfg.get('min_price')}`-`{cfg.get('max_price')}`",
        "",
        "## Blockers",
    ]
    if blockers:
        lines.extend(f"- `{item}`" for item in blockers)
    else:
        lines.append("- none")
    lines.extend(
        [
            "",
            "## Safety",
            "",
            "- This report never prints private keys or API secrets.",
            "- Live execution still also requires the auto-bot live flags.",
            "- Default production path remains paper until explicitly enabled.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_live_readiness_report(
    *,
    output_json: Path = LIVE_READINESS_JSON,
    output_md: Path = LIVE_READINESS_MD,
) -> Dict[str, Any]:
    payload = live_readiness()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_readiness_markdown(payload), encoding="utf-8")
    return payload
