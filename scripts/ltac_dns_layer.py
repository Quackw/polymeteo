#!/usr/bin/env python3
"""
Local DNS-resilient helpers for LTAC live fetch.
"""

from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from urllib.parse import urlencode, urlparse

from scripts.ltac_runtime_paths import (
    DNS_PREFLIGHT_LOG_PATH,
    DNS_RESOLVER_CONFIG_PATH,
    LIVE_DNS_CACHE_PATH,
    ensure_runtime_dirs,
)


class DNSUnavailableError(RuntimeError):
    pass


DEFAULT_DNS_CONFIG = {
    "resolvers": [
        {"name": "google_primary", "ip": "8.8.8.8"},
        {"name": "cloudflare_secondary", "ip": "1.1.1.1"},
        {"name": "quad9_tertiary", "ip": "9.9.9.9"},
    ],
    "cache_ttl_seconds": 21600,
    "dig_timeout_seconds": 3,
    "curl_timeout_seconds": 60,
    "hosts": {
        "IEM_TR__ASOS": "mesonet.agron.iastate.edu",
        "METAR_API": "aviationweather.gov",
        "NOAA_ISD": "www.ncei.noaa.gov",
    },
}


def _write_jsonl(path: Path, row: Dict[str, object]) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def load_dns_config() -> Dict[str, object]:
    ensure_runtime_dirs()
    config_path = Path(os.getenv("LTAC_DNS_CONFIG_PATH", str(DNS_RESOLVER_CONFIG_PATH)))
    if not config_path.exists():
        config_path.write_text(
            json.dumps(DEFAULT_DNS_CONFIG, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return DEFAULT_DNS_CONFIG
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_DNS_CONFIG
    config = dict(DEFAULT_DNS_CONFIG)
    config.update(payload)
    return config


def load_dns_cache() -> Dict[str, object]:
    ensure_runtime_dirs()
    if os.getenv("LTAC_DNS_DISABLE_CACHE", "").strip() == "1":
        return {}
    if not LIVE_DNS_CACHE_PATH.exists():
        return {}
    try:
        return json.loads(LIVE_DNS_CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_dns_cache(cache: Dict[str, object]) -> None:
    ensure_runtime_dirs()
    if os.getenv("LTAC_DNS_DISABLE_CACHE", "").strip() == "1":
        return
    LIVE_DNS_CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text.strip())
        return True
    except Exception:
        return False


def _valid_cache_entry(entry: Dict[str, object], ttl_seconds: int) -> bool:
    timestamp = float(entry.get("timestamp", 0))
    ips = entry.get("ips", [])
    return bool(ips) and (time.time() - timestamp) <= ttl_seconds


def resolve_host(
    hostname: str,
    *,
    allow_network: bool,
    resolvers: Iterable[Dict[str, str]],
    cache: Dict[str, object],
    ttl_seconds: int,
    dig_timeout_seconds: int,
) -> Dict[str, object]:
    cache_entry = cache.get(hostname, {})
    if not allow_network:
        if _valid_cache_entry(cache_entry, ttl_seconds):
            return {
                "hostname": hostname,
                "status": "cache_resolved",
                "selected_resolver": cache_entry.get("resolver_ip"),
                "selected_ip": cache_entry.get("ips", [None])[0],
                "ips": cache_entry.get("ips", []),
                "cache_hit": True,
                "detail": "network disabled, using cached DNS entry",
            }
        return {
            "hostname": hostname,
            "status": "skipped_no_network",
            "selected_resolver": None,
            "selected_ip": None,
            "ips": [],
            "cache_hit": False,
            "detail": "network disabled and no valid DNS cache entry",
        }

    errors: List[str] = []
    for resolver in resolvers:
        resolver_ip = resolver["ip"]
        cmd = ["dig", "+short", f"@{resolver_ip}", hostname]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=dig_timeout_seconds + 1,
                check=False,
            )
        except Exception as exc:
            errors.append(f"{resolver_ip}:{type(exc).__name__}:{exc}")
            continue
        if proc.returncode != 0:
            detail = proc.stderr.strip() or proc.stdout.strip() or f"dig exited {proc.returncode}"
            errors.append(f"{resolver_ip}:{detail}")
            continue
        ips = [line.strip() for line in proc.stdout.splitlines() if _is_ip(line.strip())]
        if ips:
            cache[hostname] = {
                "timestamp": time.time(),
                "resolver_ip": resolver_ip,
                "resolver_name": resolver.get("name"),
                "ips": ips,
            }
            return {
                "hostname": hostname,
                "status": "resolved",
                "selected_resolver": resolver_ip,
                "selected_ip": ips[0],
                "ips": ips,
                "cache_hit": False,
                "detail": f"resolved via {resolver.get('name', resolver_ip)}",
            }
        errors.append(f"{resolver_ip}:empty_answer")

    if _valid_cache_entry(cache_entry, ttl_seconds):
        return {
            "hostname": hostname,
            "status": "cache_resolved",
            "selected_resolver": cache_entry.get("resolver_ip"),
            "selected_ip": cache_entry.get("ips", [None])[0],
            "ips": cache_entry.get("ips", []),
            "cache_hit": True,
            "detail": "direct resolvers failed, using cached DNS entry",
        }

    return {
        "hostname": hostname,
        "status": "unresolved",
        "selected_resolver": None,
        "selected_ip": None,
        "ips": [],
        "cache_hit": False,
        "detail": "; ".join(errors) if errors else "no DNS answer",
    }


def dns_preflight(host_map: Dict[str, str], *, allow_network: bool) -> Dict[str, object]:
    config = load_dns_config()
    cache = load_dns_cache()
    results: Dict[str, Dict[str, object]] = {}
    resolved_count = 0
    unresolved_count = 0

    for source_name, hostname in host_map.items():
        result = resolve_host(
            hostname,
            allow_network=allow_network,
            resolvers=config["resolvers"],
            cache=cache,
            ttl_seconds=int(config.get("cache_ttl_seconds", 21600)),
            dig_timeout_seconds=int(config.get("dig_timeout_seconds", 3)),
        )
        result["source_name"] = source_name
        results[source_name] = result
        if result["status"] in {"resolved", "cache_resolved"}:
            resolved_count += 1
        elif result["status"] == "unresolved":
            unresolved_count += 1

    save_dns_cache(cache)
    if not allow_network:
        status = "skipped_no_network"
    elif resolved_count == 0 and unresolved_count == len(host_map):
        status = "dns_unavailable"
    elif unresolved_count > 0:
        status = "partial"
    else:
        status = "ok"

    return {
        "status": status,
        "checked_hosts": results,
        "resolver_config": config["resolvers"],
        "cache_ttl_seconds": config.get("cache_ttl_seconds", 21600),
        "curl_timeout_seconds": config.get("curl_timeout_seconds", 60),
    }


def log_dns_preflight(summary: Dict[str, object], run_id: str, as_of_local: datetime) -> None:
    _write_jsonl(
        DNS_PREFLIGHT_LOG_PATH,
        {
            "run_id": run_id,
            "as_of_local": as_of_local.isoformat(),
            "status": summary.get("status"),
            "checked_hosts": summary.get("checked_hosts", {}),
        },
    )


def fetch_text_via_resolve(
    url: str,
    params: Dict[str, str],
    *,
    resolution: Dict[str, object],
    curl_timeout_seconds: int,
) -> str:
    if resolution.get("status") not in {"resolved", "cache_resolved"}:
        raise DNSUnavailableError(
            f"{resolution.get('hostname')}: {resolution.get('detail', 'DNS unavailable')}"
        )

    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        raise RuntimeError(f"Cannot determine hostname from URL: {url}")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    query = urlencode(params, doseq=True)
    full_url = parsed._replace(query=query).geturl()
    errors: List[str] = []

    for ip in resolution.get("ips", []):
        cmd = [
            "curl",
            "-sS",
            "--max-time",
            str(curl_timeout_seconds),
            "--resolve",
            f"{hostname}:{port}:{ip}",
            full_url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=curl_timeout_seconds + 5, check=False)
        if proc.returncode == 0:
            return proc.stdout
        detail = proc.stderr.strip() or proc.stdout.strip() or f"curl exited {proc.returncode}"
        errors.append(f"{ip}:{detail}")

    raise RuntimeError("; ".join(errors) if errors else f"curl --resolve failed for {hostname}")
