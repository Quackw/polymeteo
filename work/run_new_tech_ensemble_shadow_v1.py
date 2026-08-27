#!/usr/bin/env python3
from __future__ import annotations

"""Collect and compare new ensemble technologies in a strict shadow-only lane."""

import argparse
import ast
import json
import os
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.new_tech_ensemble_shadow_v1 import (
    SCHEMA_VERSION,
    build_comparison_rows,
    build_health,
    build_model_cards,
)


DEFAULT_CONTRACT = ROOT / "config/new_tech_ensemble_shadow_v1.json"
DEFAULT_STATIONS_SOURCE = ROOT / "scripts/open_meteo_previous_runs_backfill.py"
ENSEMBLE_ENDPOINT = "https://ensemble-api.open-meteo.com/v1/ensemble"
FORECAST_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "Polymeteo-NewTechEnsembleShadow/1.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_instant(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: list[Mapping[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def load_station_registry(path: Path) -> dict[str, dict[str, Any]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "STATION_COORDS" for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, dict):
                return {
                    str(station).upper(): dict(metadata)
                    for station, metadata in value.items()
                    if isinstance(metadata, dict)
                }
    raise RuntimeError(f"STATION_COORDS not found in {path}")


def fetch_json(url: str, timeout_seconds: int) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def build_batch_url(
    *,
    endpoint_kind: str,
    model_id: str,
    stations: Mapping[str, Mapping[str, Any]],
    forecast_days: int,
) -> str:
    endpoint = ENSEMBLE_ENDPOINT if endpoint_kind == "ensemble" else FORECAST_ENDPOINT
    params = {
        "latitude": ",".join(str(stations[key]["lat"]) for key in stations),
        "longitude": ",".join(str(stations[key]["lon"]) for key in stations),
        "hourly": "temperature_2m",
        "models": model_id,
        "forecast_days": str(forecast_days),
        "timezone": "UTC",
        "temperature_unit": "celsius",
    }
    return endpoint + "?" + urllib.parse.urlencode(params)


def normalized_batch_payloads(payload: Any, station_count: int) -> list[Mapping[str, Any]]:
    if isinstance(payload, list):
        rows = [row for row in payload if isinstance(row, Mapping)]
    elif isinstance(payload, Mapping) and station_count == 1:
        rows = [payload]
    else:
        rows = []
    if len(rows) != station_count:
        raise RuntimeError(f"batch response count mismatch: expected={station_count} actual={len(rows)}")
    return rows


def render_report(latest: Mapping[str, Any]) -> str:
    health = latest.get("health") if isinstance(latest.get("health"), Mapping) else {}
    lines = [
        "# New Technology Ensemble Shadow V1",
        "",
        f"- generated_at_utc: `{latest.get('generated_at_utc')}`",
        f"- status: `{health.get('status')}`",
        "- mode: `SHADOW_ONLY`",
        f"- station-days: `{health.get('station_days', 0)}`",
        f"- model cards: `{health.get('model_cards', 0)}`",
        f"- complete station-days: `{health.get('complete_station_days', 0)}`",
        f"- divergence watch cases: `{health.get('divergence_watch_cases', 0)}`",
        f"- failed fetches: `{health.get('fetches_failed', 0)}`",
        "- trading mutations: `0`",
        "",
        "The layer observes HGEFS, AIGEFS, GEFS, AIFS ENS v2 and IFS ENS. It does not gate or mutate Transition V2.",
    ]
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> dict[str, Any]:
    contract = load_json(Path(args.contract), {})
    if not isinstance(contract, Mapping):
        raise RuntimeError("invalid contract")
    stations = load_station_registry(Path(args.stations_source))
    requested = [item.strip().upper() for item in str(args.stations or "").split(",") if item.strip()]
    if requested:
        unknown = sorted(set(requested) - set(stations))
        if unknown:
            raise RuntimeError(f"unknown stations: {','.join(unknown)}")
        stations = {key: stations[key] for key in requested}
    if not stations:
        raise RuntimeError("empty station registry")

    fetched_at = utc_now()
    model_configs = [row for row in contract.get("models", []) if isinstance(row, Mapping)]
    expected_models = [str(row.get("model_id") or "") for row in model_configs]
    all_cards: list[dict[str, Any]] = []
    fetches: list[dict[str, Any]] = []
    station_items = list(stations.items())
    for model in model_configs:
        model_id = str(model.get("model_id") or "")
        endpoint_kind = str(model.get("endpoint") or "ensemble")
        url = build_batch_url(
            endpoint_kind=endpoint_kind,
            model_id=model_id,
            stations=stations,
            forecast_days=int(contract.get("forecast_days") or 3),
        )
        fetch_row: dict[str, Any] = {
            "model_id": model_id,
            "endpoint": endpoint_kind,
            "fetched_at_utc": fetched_at,
            "station_count": len(stations),
        }
        try:
            payload = fetch_json(url, int(args.timeout_seconds))
            payloads = normalized_batch_payloads(payload, len(stations))
            for (station, metadata), station_payload in zip(station_items, payloads):
                all_cards.extend(
                    build_model_cards(
                        station=station,
                        timezone_name=str(metadata["tz"]),
                        provider=str(model.get("provider") or ""),
                        model_id=model_id,
                        technology=str(model.get("technology") or model_id),
                        payload=station_payload,
                        fetched_at_utc=fetched_at,
                        source_url_redacted=(ENSEMBLE_ENDPOINT if endpoint_kind == "ensemble" else FORECAST_ENDPOINT)
                        + f"?models={model_id}",
                        fixed_sigma_c=float(contract.get("fixed_sigma_c") or 1.5),
                        fixed_edge=float(contract.get("fixed_edge") or 0.05),
                    )
                )
            fetch_row["status"] = "OK"
            fetch_row["cards_created"] = sum(1 for row in all_cards if row.get("model_id") == model_id)
        except Exception as exc:  # health must preserve one provider failure without killing the other four
            fetch_row["status"] = "ERROR"
            fetch_row["reason"] = f"{type(exc).__name__}: {exc}"
        fetches.append(fetch_row)

    comparisons = build_comparison_rows(
        all_cards,
        expected_models=expected_models,
        divergence_watch_c=float(contract.get("divergence_watch_c") or 1.5),
    )
    boundary = parse_instant(contract.get("activated_at_utc"))
    fetched_instant = parse_instant(fetched_at)
    forward_eligible = bool(boundary and fetched_instant and fetched_instant >= boundary)
    for card in all_cards:
        card["evidence_scope"] = "FORWARD" if forward_eligible else "DIAGNOSTIC_PRE_BOUNDARY"
        card["forward_evidence"] = forward_eligible
    health = build_health(cards=all_cards, comparisons=comparisons, fetches=fetches, expected_models=expected_models)
    health["forward_cards"] = sum(1 for row in all_cards if row.get("forward_evidence"))
    health["diagnostic_pre_boundary_cards"] = sum(
        1 for row in all_cards if not row.get("forward_evidence")
    )
    if not forward_eligible and health["status"] == "GREEN":
        health["status"] = "GREEN_PRE_BOUNDARY_DIAGNOSTIC"
    latest = {
        "schema_version": SCHEMA_VERSION,
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": contract.get("activated_at_utc"),
        "generated_at_utc": fetched_at,
        "mode": "SHADOW_ONLY_NEW_TECHNOLOGY_OBSERVATION",
        "station_registry_source": contract.get("station_registry_source"),
        "station_count": len(stations),
        "fetches": fetches,
        "cards": all_cards,
        "comparisons": comparisons,
        "health": health,
        "safety": contract.get("safety"),
    }

    state_path = Path(args.state)
    old_state = load_json(state_path, {})
    seen = set(old_state.get("evidence_ids", [])) if isinstance(old_state, Mapping) else set()
    new_cards = [
        row for row in all_cards
        if row.get("forward_evidence") and row.get("evidence_id") not in seen
    ]
    append_jsonl(Path(args.journal), new_cards)
    seen.update(str(row.get("evidence_id")) for row in new_cards if row.get("evidence_id"))
    atomic_write_json(
        state_path,
        {
            "schema_version": SCHEMA_VERSION,
            "updated_at_utc": fetched_at,
            "evidence_ids": sorted(seen),
            "latest_health": health,
        },
    )
    atomic_write_json(Path(args.latest), latest)
    atomic_write_json(Path(args.health), {"generated_at_utc": fetched_at, **health})
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(latest), encoding="utf-8")
    return latest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", default=str(DEFAULT_CONTRACT))
    parser.add_argument("--stations-source", default=str(DEFAULT_STATIONS_SOURCE))
    parser.add_argument("--stations", default="")
    parser.add_argument("--timeout-seconds", type=int, default=90)
    parser.add_argument("--state", required=True)
    parser.add_argument("--journal", required=True)
    parser.add_argument("--latest", required=True)
    parser.add_argument("--health", required=True)
    parser.add_argument("--report", required=True)
    return parser.parse_args()


if __name__ == "__main__":
    result = run(parse_args())
    print(json.dumps(result["health"], ensure_ascii=False, sort_keys=True))
