#!/usr/bin/env python3
"""Read-only Polymarket account positions/fills importer for Polymeteo.

The importer never submits or cancels orders.  It reads public account
position/trade data, normalizes weather positions into the same shape used by
manual screenshots, and lets the autopsy/learning layer treat external/manual
positions as first-class evidence.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from trading.project_polymarket_live_executor import load_polymarket_executor_config


DATA_API_BASE = "https://data-api.polymarket.com"
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_account_positions_import.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_account_positions_import.md"
AUTO_BOT_ORDERS_JSONL = BASE_DIR / "data" / "auto_bot_orders.jsonl"
MICRO_LIVE_ENTRIES_JSONL = BASE_DIR / "data" / "micro_live_entries.jsonl"
ATTRIBUTION_OVERRIDES_JSON = BASE_DIR / "data" / "account_position_attribution_overrides.json"
MANUAL_POSITION_SNAPSHOT_GLOB = "manual_position_snapshot_*.json"

ADDRESS_ENV_KEYS = (
    "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
    "POLYMETEO_POLYMARKET_DEPOSIT_WALLET_ADDRESS",
    "DEPOSIT_WALLET_ADDRESS",
    "FUNDER_ADDRESS",
)

CITY_SLUGS: Dict[str, str] = {
    "UUWW": "moscow",
    "LLBG": "tel-aviv",
    "LTFM": "istanbul",
    "EGLC": "london",
    "ZSPD": "shanghai",
    "ZSQD": "qingdao",
    "ZGSZ": "shenzhen",
    "ZUUU": "chengdu",
    "RJTT": "tokyo",
    "RKSI": "seoul",
    "RKPK": "busan",
    "HKO": "hong-kong",
    "RCSS": "taipei",
    "KLGA": "new-york-city",
    "KLAX": "los-angeles",
    "KSEA": "seattle",
    "KAUS": "austin",
    "KDAL": "dallas",
    "KATL": "atlanta",
    "KHOU": "houston",
    "KORD": "chicago",
    "KMIA": "miami",
    "LIMC": "milan",
    "EDDM": "munich",
    "LFPB": "paris",
    "LFPG": "paris",
    "EPWA": "warsaw",
    "EHAM": "amsterdam",
    "LEMD": "madrid",
    "LTAC": "ankara",
    "EFHK": "helsinki",
    "NZWN": "wellington",
}

CITY_DISPLAY_OVERRIDES = {
    "tel-aviv": "Tel Aviv",
    "new-york-city": "New York City",
    "los-angeles": "Los Angeles",
    "hong-kong": "Hong Kong",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def round_money(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    return round(parsed, 6) if parsed is not None else None


def first_present(row: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        value = row.get(name)
        if value not in (None, ""):
            return value
    return None


def load_public_env_values(env_path: Path = BASE_DIR / ".env") -> Dict[str, str]:
    """Load only public wallet address fields from .env; never load secrets."""
    values: Dict[str, str] = {}
    if not env_path.exists():
        return values
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_value = stripped.split("=", 1)
        key = key.strip()
        if key not in ADDRESS_ENV_KEYS:
            continue
        value = raw_value.strip().strip("'\"")
        if value:
            values[key] = value
    return values


def resolve_account_address(env: Optional[Mapping[str, str]] = None) -> str:
    source = os.environ if env is None else env
    for key in ADDRESS_ENV_KEYS:
        value = str(source.get(key) or "").strip()
        if value:
            return value
    public_dotenv = load_public_env_values()
    for key in ADDRESS_ENV_KEYS:
        value = str(public_dotenv.get(key) or "").strip()
        if value:
            return value
    cfg = load_polymarket_executor_config(source)
    return str(cfg.funder_address or "").strip()


def mask_address(address: str) -> str:
    text = str(address or "").strip()
    if len(text) <= 12:
        return "configured" if text else ""
    return f"{text[:6]}...{text[-4:]}"


def fetch_json_url(url: str, *, timeout: int = 20) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "polymeteo-account-importer/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def data_api_url(path: str, params: Mapping[str, Any]) -> str:
    query = urllib.parse.urlencode({key: value for key, value in params.items() if value not in (None, "")})
    return f"{DATA_API_BASE.rstrip('/')}/{path.lstrip('/')}?{query}"


def extract_rows(payload: Any) -> List[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("data", "positions", "trades", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, Mapping)]
    return []


def fetch_positions(address: str, fetcher: Callable[[str], Any] = fetch_json_url) -> List[Mapping[str, Any]]:
    url = data_api_url("positions", {"user": address, "limit": 500, "sizeThreshold": 0})
    return extract_rows(fetcher(url))


def fetch_trades(address: str, fetcher: Callable[[str], Any] = fetch_json_url) -> List[Mapping[str, Any]]:
    url = data_api_url("trades", {"user": address, "limit": 500})
    return extract_rows(fetcher(url))


def city_display(city_slug: str) -> str:
    return CITY_DISPLAY_OVERRIDES.get(city_slug, city_slug.replace("-", " ").title())


def text_blob(row: Mapping[str, Any]) -> str:
    fields = (
        "title",
        "market",
        "question",
        "eventTitle",
        "conditionTitle",
        "marketTitle",
        "slug",
        "eventSlug",
        "marketSlug",
    )
    return " ".join(str(row.get(field) or "") for field in fields).lower()


def infer_city(row: Mapping[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    blob = text_blob(row)
    best: Tuple[Optional[str], Optional[str], int] = (None, None, -1)
    for icao, slug in CITY_SLUGS.items():
        variants = {slug, slug.replace("-", " "), city_display(slug).lower()}
        if any(variant in blob for variant in variants):
            if len(slug) > best[2]:
                best = (icao, city_display(slug), len(slug))
    return best[0], best[1]


def normalize_side(value: Any) -> Optional[str]:
    text = str(value or "").strip().upper()
    if text in {"YES", "Y", "BUY"}:
        return "YES"
    if text in {"NO", "N", "SELL"}:
        return "NO"
    if "YES" in text:
        return "YES"
    if "NO" in text:
        return "NO"
    return None


def infer_side(row: Mapping[str, Any]) -> Optional[str]:
    for key in ("outcome", "side", "positionSide", "assetOutcome", "name"):
        side = normalize_side(row.get(key))
        if side:
            return side
    return normalize_side(text_blob(row))


def infer_contract_label(row: Mapping[str, Any]) -> Optional[str]:
    explicit = first_present(row, ("contract_label", "bucket", "bucket_c", "strike", "strikePrice"))
    if explicit not in (None, ""):
        value = safe_float(explicit)
        if value is not None:
            suffix = "f" if value >= 45 else "c"
            token = str(int(value)) if abs(value - round(value)) < 1e-9 else f"{value:g}"
            return f"{token}{suffix}"
        return str(explicit)

    blob = " ".join(
        str(row.get(field) or "")
        for field in ("title", "market", "question", "eventTitle", "conditionTitle", "marketTitle", "slug", "eventSlug")
    )
    patterns = [
        r"(-?\d+(?:\.\d+)?)\s*°\s*([CFcf])",
        r"(-?\d+(?:\.\d+)?)\s*(?:degrees?|deg)\s*([CFcf])",
        r"(?:be|reach|hit|at)\s+(-?\d+(?:\.\d+)?)\s*([CFcf])?\b",
    ]
    for pattern in patterns:
        matches = re.findall(pattern, blob, flags=re.IGNORECASE)
        if not matches:
            continue
        value_text, unit = matches[-1]
        value = safe_float(value_text)
        if value is None:
            continue
        suffix = (unit or ("F" if value >= 45 else "C")).lower()
        token = str(int(value)) if abs(value - round(value)) < 1e-9 else f"{value:g}"
        return f"{token}{suffix}"
    return None


def infer_market_kind(row: Mapping[str, Any]) -> str:
    blob = text_blob(row)
    if "highest temperature" in blob or "high temperature" in blob:
        return "weather_high_temperature"
    if "temperature" in blob and any(slug in blob for slug in CITY_SLUGS.values()):
        return "weather_temperature_unknown"
    return "non_weather_or_unknown"


def normalize_position(
    row: Mapping[str, Any],
    *,
    local_attribution: Optional[str] = None,
) -> Dict[str, Any]:
    icao, city = infer_city(row)
    side = infer_side(row)
    shares = safe_float(first_present(row, ("size", "shares", "quantity", "amount")), 0.0) or 0.0
    entry_price = safe_float(first_present(row, ("avgPrice", "averagePrice", "entryPrice", "pricePaid", "buyPrice")))
    mark_price = safe_float(first_present(row, ("curPrice", "currentPrice", "markPrice", "price", "lastPrice")))
    cost_basis = safe_float(first_present(row, ("initialValue", "costBasis", "cost_basis_usd", "totalBought")))
    current_value = safe_float(first_present(row, ("currentValue", "value", "current_value_usd")))
    if cost_basis is None and entry_price is not None:
        cost_basis = shares * entry_price
    if current_value is None and mark_price is not None:
        current_value = shares * mark_price
    pnl = safe_float(first_present(row, ("cashPnl", "unrealizedPnl", "unrealized_pnl_usd", "pnl")))
    if pnl is None and cost_basis is not None and current_value is not None:
        pnl = current_value - cost_basis

    attribution = local_attribution or "account_position_not_in_local_ledger"
    return {
        "city": city,
        "icao": icao,
        "market_kind": infer_market_kind(row),
        "side": side,
        "contract_label": infer_contract_label(row),
        "shares": round(shares, 6),
        "entry_price": round(entry_price, 6) if entry_price is not None else None,
        "mark_price": round(mark_price, 6) if mark_price is not None else None,
        "cost_basis_usd": round_money(cost_basis),
        "current_value_usd": round_money(current_value),
        "unrealized_pnl_usd": round_money(pnl),
        "attribution": attribution,
        "token_id": str(first_present(row, ("asset", "assetId", "tokenId", "token_id")) or ""),
        "condition_id": str(first_present(row, ("conditionId", "condition_id")) or ""),
        "event_slug": str(first_present(row, ("eventSlug", "slug")) or ""),
        "market_slug": str(first_present(row, ("marketSlug", "slug")) or ""),
        "title": str(first_present(row, ("title", "market", "question", "eventTitle", "marketTitle")) or ""),
        "raw_keys": sorted(str(key) for key in row.keys()),
    }


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def read_jsonl(path: Path) -> List[Mapping[str, Any]]:
    if not path.exists():
        return []
    rows: List[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            rows.append(row)
    return rows


def latest_manual_position_snapshot(analysis_dir: Path = ANALYSIS_DIR) -> Optional[Path]:
    snapshots = sorted(analysis_dir.glob(MANUAL_POSITION_SNAPSHOT_GLOB))
    return snapshots[-1] if snapshots else None


def position_key(position: Mapping[str, Any]) -> Tuple[str, str, str]:
    return (
        str(position.get("icao") or "").upper(),
        str(position.get("side") or "").upper(),
        str(position.get("contract_label") or "").lower(),
    )


def local_bot_position_keys(
    rows: Iterable[Mapping[str, Any]],
) -> Tuple[set[Tuple[str, str, str]], set[str], set[str]]:
    keys: set[Tuple[str, str, str]] = set()
    token_ids: set[str] = set()
    order_ids: set[str] = set()
    for row in rows:
        if not row.get("real_polymarket_order_sent"):
            continue
        icao = str(row.get("icao") or "").upper()
        side = str(row.get("side") or "").upper()
        bucket = safe_float(row.get("bucket_c"))
        if icao and side and bucket is not None:
            suffix = "f" if bucket >= 45 else "c"
            token = str(int(bucket)) if abs(bucket - round(bucket)) < 1e-9 else f"{bucket:g}"
            keys.add((icao, side, f"{token}{suffix}"))
        for key in ("token_id", "yes_token_id", "no_token_id"):
            value = str(row.get(key) or "")
            if value:
                token_ids.add(value)
        execution = row.get("execution")
        if isinstance(execution, Mapping):
            for key in ("token_id", "yes_token_id", "no_token_id", "order_id", "polymarket_order_id"):
                value = str(execution.get(key) or "")
                if not value:
                    continue
                if "token" in key:
                    token_ids.add(value)
                else:
                    order_ids.add(value)
        for key in ("order_id", "polymarket_order_id"):
            value = str(row.get(key) or "")
            if value:
                order_ids.add(value)
    return keys, token_ids, order_ids


def manual_position_keys(snapshot_payload: Mapping[str, Any]) -> set[Tuple[str, str, str]]:
    positions = snapshot_payload.get("positions")
    if not isinstance(positions, list):
        return set()
    keys = set()
    for pos in positions:
        if not isinstance(pos, Mapping):
            continue
        if pos.get("attribution") == "manual_operator_entered":
            keys.add(position_key(pos))
    return keys


def load_attribution_overrides(path: Path = ATTRIBUTION_OVERRIDES_JSON) -> List[Mapping[str, Any]]:
    payload = read_json(path, {})
    if isinstance(payload, Mapping) and isinstance(payload.get("positions"), list):
        return [row for row in payload["positions"] if isinstance(row, Mapping)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, Mapping)]
    return []


def override_attribution(position: Mapping[str, Any], overrides: Sequence[Mapping[str, Any]]) -> Optional[str]:
    token_id = str(position.get("token_id") or "")
    key = position_key(position)
    for override in overrides:
        attribution = str(override.get("attribution") or "").strip()
        if attribution not in {"bot_live_order", "manual_operator_entered", "account_position_not_in_local_ledger"}:
            continue
        override_token = str(override.get("token_id") or "")
        if token_id and override_token and token_id == override_token:
            return attribution
        override_key = (
            str(override.get("icao") or "").upper(),
            str(override.get("side") or "").upper(),
            str(override.get("contract_label") or "").lower(),
        )
        if all(override_key) and override_key == key:
            return attribution
    return None


def attribute_positions(
    positions: Sequence[Dict[str, Any]],
    *,
    bot_rows: Sequence[Mapping[str, Any]],
    manual_snapshot_payload: Mapping[str, Any],
    overrides: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    bot_keys, bot_token_ids, _ = local_bot_position_keys(bot_rows)
    manual_keys = manual_position_keys(manual_snapshot_payload)
    attribution_overrides = list(overrides if overrides is not None else load_attribution_overrides())
    attributed: List[Dict[str, Any]] = []
    for position in positions:
        key = position_key(position)
        token_id = str(position.get("token_id") or "")
        explicit_attribution = override_attribution(position, attribution_overrides)
        if explicit_attribution:
            attribution = explicit_attribution
        elif token_id and token_id in bot_token_ids:
            attribution = "bot_live_order"
        elif key in bot_keys:
            attribution = "bot_live_order"
        elif key in manual_keys:
            attribution = "manual_operator_entered"
        else:
            attribution = position.get("attribution") or "account_position_not_in_local_ledger"
        attributed.append({**position, "attribution": attribution})
    return attributed


def summarize_positions(positions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    def total(name: str) -> float:
        return round(sum(safe_float(row.get(name), 0.0) or 0.0 for row in positions), 6)

    return {
        "positions": len(positions),
        "weather_positions": sum(1 for row in positions if str(row.get("market_kind") or "").startswith("weather")),
        "cost_basis_usd": total("cost_basis_usd"),
        "current_value_usd": total("current_value_usd"),
        "unrealized_pnl_usd": total("unrealized_pnl_usd"),
        "bot_live_positions": sum(1 for row in positions if row.get("attribution") == "bot_live_order"),
        "manual_positions": sum(1 for row in positions if row.get("attribution") == "manual_operator_entered"),
        "unattributed_or_external_positions": sum(
            1
            for row in positions
            if row.get("attribution") not in {"bot_live_order", "manual_operator_entered"}
        ),
    }


def normalize_trade(row: Mapping[str, Any]) -> Dict[str, Any]:
    icao, city = infer_city(row)
    price = safe_float(first_present(row, ("price", "avgPrice")))
    size = safe_float(first_present(row, ("size", "shares", "amount")), 0.0) or 0.0
    return {
        "timestamp_utc": str(first_present(row, ("timestamp", "createdAt", "created_at", "date")) or ""),
        "city": city,
        "icao": icao,
        "side": infer_side(row),
        "contract_label": infer_contract_label(row),
        "price": round(price, 6) if price is not None else None,
        "shares": round(size, 6),
        "notional_usd": round(price * size, 6) if price is not None else None,
        "token_id": str(first_present(row, ("asset", "assetId", "tokenId", "token_id")) or ""),
        "condition_id": str(first_present(row, ("conditionId", "condition_id")) or ""),
        "event_slug": str(first_present(row, ("eventSlug", "slug")) or ""),
        "raw_keys": sorted(str(key) for key in row.keys()),
    }


def build_payload(
    *,
    address: str,
    raw_positions: Sequence[Mapping[str, Any]],
    raw_trades: Sequence[Mapping[str, Any]] = (),
    generated_at_utc: Optional[str] = None,
    manual_snapshot_payload: Optional[Mapping[str, Any]] = None,
    bot_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    overrides: Optional[Sequence[Mapping[str, Any]]] = None,
    status: str = "ok",
    blockers: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    normalized = [normalize_position(row) for row in raw_positions]
    normalized = [row for row in normalized if row.get("market_kind") != "non_weather_or_unknown"]
    normalized = attribute_positions(
        normalized,
        bot_rows=bot_rows or [],
        manual_snapshot_payload=manual_snapshot_payload or {},
        overrides=overrides,
    )
    trades = [normalize_trade(row) for row in raw_trades]
    trades = [row for row in trades if row.get("icao") or str(row.get("event_slug") or "").startswith("highest-temperature")]
    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "polymarket_account_positions_import",
        "schema_version": 1,
        "status": status,
        "blockers": list(blockers or []),
        "account": {"address_masked": mask_address(address), "has_address": bool(address)},
        "summary": summarize_positions(normalized),
        "positions": normalized,
        "fills": trades,
        "source": {
            "positions_endpoint": "/positions",
            "trades_endpoint": "/trades",
            "local_bot_ledgers": [
                str(AUTO_BOT_ORDERS_JSONL),
                str(MICRO_LIVE_ENTRIES_JSONL),
            ],
            "attribution_overrides": str(ATTRIBUTION_OVERRIDES_JSON),
        },
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymarket Account Position Import",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Status: **{payload.get('status')}**",
        f"- Account: `{(payload.get('account') or {}).get('address_masked', '')}`",
        f"- Positions: **{summary.get('positions', 0)}**, weather: **{summary.get('weather_positions', 0)}**",
        f"- Cost basis: **${safe_float(summary.get('cost_basis_usd'), 0.0):.2f}**",
        f"- Current value: **${safe_float(summary.get('current_value_usd'), 0.0):.2f}**",
        f"- Unrealized PnL: **${safe_float(summary.get('unrealized_pnl_usd'), 0.0):.2f}**",
        f"- Bot live positions: **{summary.get('bot_live_positions', 0)}**",
        f"- Manual positions: **{summary.get('manual_positions', 0)}**",
        f"- External/unattributed: **{summary.get('unattributed_or_external_positions', 0)}**",
    ]
    blockers = payload.get("blockers") if isinstance(payload.get("blockers"), list) else []
    if blockers:
        lines.extend(["", "## Blockers"])
        for blocker in blockers:
            lines.append(f"- `{blocker}`")

    positions = payload.get("positions") if isinstance(payload.get("positions"), list) else []
    lines.extend(["", "## Positions"])
    if positions:
        lines.append("| City | Side | Contract | Shares | Entry | Mark | Cost | Value | PnL | Attribution |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
        for row in positions:
            city = f"{row.get('city')} / {row.get('icao')}" if row.get("icao") else str(row.get("city"))
            lines.append(
                "| {city} | {side} | {contract} | {shares:.2f} | {entry:.1%} | {mark:.1%} | ${cost:.2f} | ${value:.2f} | ${pnl:.2f} | `{attr}` |".format(
                    city=city,
                    side=row.get("side") or "?",
                    contract=row.get("contract_label") or "?",
                    shares=safe_float(row.get("shares"), 0.0) or 0.0,
                    entry=safe_float(row.get("entry_price"), 0.0) or 0.0,
                    mark=safe_float(row.get("mark_price"), 0.0) or 0.0,
                    cost=safe_float(row.get("cost_basis_usd"), 0.0) or 0.0,
                    value=safe_float(row.get("current_value_usd"), 0.0) or 0.0,
                    pnl=safe_float(row.get("unrealized_pnl_usd"), 0.0) or 0.0,
                    attr=row.get("attribution") or "unknown",
                )
            )
    else:
        lines.append("- No weather account positions imported.")

    fills = payload.get("fills") if isinstance(payload.get("fills"), list) else []
    lines.extend(["", "## Fills"])
    if fills:
        lines.append("| Time | City | Side | Contract | Price | Shares | Notional |")
        lines.append("|---|---|---|---:|---:|---:|---:|")
        for row in fills[:50]:
            city = f"{row.get('city')} / {row.get('icao')}" if row.get("icao") else str(row.get("city") or "?")
            lines.append(
                "| {time} | {city} | {side} | {contract} | {price:.1%} | {shares:.2f} | ${notional:.2f} |".format(
                    time=row.get("timestamp_utc") or "?",
                    city=city,
                    side=row.get("side") or "?",
                    contract=row.get("contract_label") or "?",
                    price=safe_float(row.get("price"), 0.0) or 0.0,
                    shares=safe_float(row.get("shares"), 0.0) or 0.0,
                    notional=safe_float(row.get("notional_usd"), 0.0) or 0.0,
                )
            )
    else:
        lines.append("- No weather fills imported.")

    lines.append("")
    return "\n".join(lines)


def run_import(
    *,
    address: Optional[str] = None,
    fetcher: Callable[[str], Any] = fetch_json_url,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    resolved_address = address or resolve_account_address()
    manual_path = latest_manual_position_snapshot()
    manual_payload = read_json(manual_path, {}) if manual_path else {}
    bot_rows = read_jsonl(AUTO_BOT_ORDERS_JSONL) + read_jsonl(MICRO_LIVE_ENTRIES_JSONL)
    overrides = load_attribution_overrides()
    if not resolved_address:
        payload = build_payload(
            address="",
            raw_positions=[],
            raw_trades=[],
            manual_snapshot_payload=manual_payload if isinstance(manual_payload, Mapping) else {},
            bot_rows=bot_rows,
            overrides=overrides,
            status="not_ready",
            blockers=["missing_polymarket_funder_address"],
        )
    else:
        try:
            positions = fetch_positions(resolved_address, fetcher=fetcher)
        except Exception as exc:
            payload = build_payload(
                address=resolved_address,
                raw_positions=[],
                raw_trades=[],
                manual_snapshot_payload=manual_payload if isinstance(manual_payload, Mapping) else {},
                bot_rows=bot_rows,
                overrides=overrides,
                status="partial",
                blockers=[f"positions_fetch_failed:{type(exc).__name__}"],
            )
            write_json(output_json, payload)
            output_md.parent.mkdir(parents=True, exist_ok=True)
            output_md.write_text(render_markdown(payload), encoding="utf-8")
            return payload
        try:
            trades = fetch_trades(resolved_address, fetcher=fetcher)
        except Exception as exc:
            trades = []
            payload = build_payload(
                address=resolved_address,
                raw_positions=positions,
                raw_trades=trades,
                manual_snapshot_payload=manual_payload if isinstance(manual_payload, Mapping) else {},
                bot_rows=bot_rows,
                overrides=overrides,
                status="partial",
                blockers=[f"trades_fetch_failed:{type(exc).__name__}"],
            )
        else:
            payload = build_payload(
                address=resolved_address,
                raw_positions=positions,
                raw_trades=trades,
                manual_snapshot_payload=manual_payload if isinstance(manual_payload, Mapping) else {},
                bot_rows=bot_rows,
                overrides=overrides,
            )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import read-only Polymarket account positions into Polymeteo learning.")
    parser.add_argument("--address", default="", help="Public Polymarket funder/proxy wallet address. Secrets are never needed.")
    parser.add_argument("--output-json", default=str(OUTPUT_JSON))
    parser.add_argument("--output-md", default=str(OUTPUT_MD))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = run_import(
        address=args.address or None,
        output_json=Path(args.output_json),
        output_md=Path(args.output_md),
    )
    summary = payload.get("summary", {})
    print(
        "polymarket_account_positions_import "
        f"status={payload.get('status')} "
        f"positions={summary.get('positions', 0)} "
        f"pnl=${safe_float(summary.get('unrealized_pnl_usd'), 0.0):.2f}"
    )
    return 0 if payload.get("status") in {"ok", "partial", "not_ready"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
