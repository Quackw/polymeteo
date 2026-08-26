#!/usr/bin/env python3
"""Derive Polymarket CLOB L2 credentials from a private key in .env.

This helper is designed for server-side use. It reads the private key from the
deployment .env file, calls the official py-clob-client method, and can write
the resulting API key/secret/passphrase back to the same .env file without
printing the private key.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_polymarket_live_executor import (  # noqa: E402
    DEFAULT_SIGNATURE_TYPE,
    POLYGON_CHAIN_ID,
    POLYMARKET_HOST,
)

ENV_KEYS = {
    "private_key": "POLYMETEO_POLYMARKET_PRIVATE_KEY",
    "api_key": "POLYMETEO_POLYMARKET_API_KEY",
    "api_secret": "POLYMETEO_POLYMARKET_API_SECRET",
    "api_passphrase": "POLYMETEO_POLYMARKET_API_PASSPHRASE",
    "funder_address": "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
    "signature_type": "POLYMETEO_POLYMARKET_SIGNATURE_TYPE",
    "host": "POLYMETEO_POLYMARKET_HOST",
    "chain_id": "POLYMETEO_POLYMARKET_CHAIN_ID",
}


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        try:
            parts = shlex.split(value, comments=False, posix=True)
        except ValueError:
            parts = [value.strip("\"'")]
        values[key] = parts[0] if parts else ""
    return values


def mask(value: str, keep: int = 6) -> str:
    if not value:
        return ""
    if len(value) <= keep * 2:
        return value[:2] + "..."
    return value[:keep] + "..." + value[-keep:]


def int_value(value: str | None, default: int) -> int:
    try:
        return int(str(value or ""))
    except ValueError:
        return default


def get_attr(payload: Any, *names: str) -> str:
    if isinstance(payload, Mapping):
        for name in names:
            if payload.get(name):
                return str(payload[name])
    for name in names:
        value = getattr(payload, name, None)
        if value:
            return str(value)
    return ""


def derive_credentials(env: Mapping[str, str]) -> dict[str, str]:
    private_key = env.get(ENV_KEYS["private_key"]) or env.get("PRIVATE_KEY") or ""
    if not private_key:
        raise SystemExit(f"Missing {ENV_KEYS['private_key']} in .env")

    host = env.get(ENV_KEYS["host"]) or POLYMARKET_HOST
    chain_id = int_value(env.get(ENV_KEYS["chain_id"]), POLYGON_CHAIN_ID)
    signature_type = int_value(env.get(ENV_KEYS["signature_type"]), DEFAULT_SIGNATURE_TYPE)
    funder = (
        env.get(ENV_KEYS["funder_address"])
        or env.get("POLYMETEO_POLYMARKET_DEPOSIT_WALLET_ADDRESS")
        or env.get("FUNDER_ADDRESS")
        or env.get("DEPOSIT_WALLET_ADDRESS")
        or ""
    )

    try:
        from py_clob_client.client import ClobClient
    except Exception as exc:
        raise SystemExit("py-clob-client is not installed in this environment") from exc

    client = ClobClient(
        host,
        key=private_key,
        chain_id=chain_id,
        signature_type=signature_type,
        funder=funder or None,
    )
    creds = client.create_or_derive_api_creds()
    api_key = get_attr(creds, "api_key", "key", "apiKey")
    api_secret = get_attr(creds, "api_secret", "secret", "apiSecret")
    api_passphrase = get_attr(creds, "api_passphrase", "passphrase", "apiPassphrase")
    missing = [
        name
        for name, value in (
            ("api_key", api_key),
            ("api_secret", api_secret),
            ("api_passphrase", api_passphrase),
        )
        if not value
    ]
    if missing:
        raise SystemExit(f"SDK returned incomplete credentials: {', '.join(missing)}")
    return {
        ENV_KEYS["api_key"]: api_key,
        ENV_KEYS["api_secret"]: api_secret,
        ENV_KEYS["api_passphrase"]: api_passphrase,
    }


def update_env_file(path: Path, updates: Mapping[str, str]) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_suffix(path.suffix + f".bak-{timestamp}") if path.suffix else path.with_name(path.name + f".bak-{timestamp}")
    shutil.copy2(path, backup)

    lines = path.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    new_lines: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(raw)
            continue
        prefix = "export " if stripped.startswith("export ") else ""
        comparable = stripped[7:].strip() if prefix else stripped
        key = comparable.split("=", 1)[0].strip()
        if key in updates:
            new_lines.append(f"{prefix}{key}={updates[key]}")
            seen.add(key)
        else:
            new_lines.append(raw)
    missing = [key for key in updates if key not in seen]
    if missing:
        new_lines.append("")
        new_lines.append("# Polymarket CLOB API credentials generated by scripts/polymarket_derive_api_credentials.py")
        for key in missing:
            new_lines.append(f"{key}={updates[key]}")
    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return backup


def main() -> int:
    parser = argparse.ArgumentParser(description="Derive Polymarket CLOB API credentials from .env private key.")
    parser.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    parser.add_argument("--write-env", action="store_true", help="Write API credentials back into the env file.")
    parser.add_argument("--json", action="store_true", help="Print a masked JSON summary.")
    args = parser.parse_args()

    env_file = args.env_file
    env = parse_env_file(env_file)
    signature_type = int_value(env.get(ENV_KEYS["signature_type"]), DEFAULT_SIGNATURE_TYPE)
    funder = env.get(ENV_KEYS["funder_address"]) or env.get("FUNDER_ADDRESS") or ""
    if signature_type in {1, 2, 3} and not funder:
        raise SystemExit(f"Missing {ENV_KEYS['funder_address']} for signature_type={signature_type}")

    creds = derive_credentials(env)
    backup = None
    if args.write_env:
        backup = update_env_file(env_file, creds)

    summary = {
        "status": "ok",
        "env_file": str(env_file),
        "written": bool(args.write_env),
        "backup": str(backup) if backup else None,
        "signature_type": signature_type,
        "funder_address": mask(funder),
        "api_key": mask(creds[ENV_KEYS["api_key"]]),
        "api_secret_present": bool(creds[ENV_KEYS["api_secret"]]),
        "api_passphrase_present": bool(creds[ENV_KEYS["api_passphrase"]]),
        "note": "secrets were not printed; inspect .env locally if needed",
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"status=ok written={summary['written']} env_file={summary['env_file']}")
        print(f"api_key={summary['api_key']} secret_present=true passphrase_present=true")
        if backup:
            print(f"backup={backup}")
        print("secrets_not_printed=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
