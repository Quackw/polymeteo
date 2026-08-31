#!/usr/bin/env python3
"""Build a read-only identity envelope for authoritative Polymeteo PnL reports."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REGISTRY = ROOT / "config" / "runtime_hosts.json"
SCHEMA = "polymeteo_pnl_source_identity_v1"
SAFE_FALSE_FIELDS = (
    "decision_influence",
    "live_changed",
    "monetary_permission",
    "orders_sent",
    "risk_changed",
    "telegram_sent",
)


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def safety_is_paper_only(value: Mapping[str, Any]) -> bool:
    nested = value.get("safety")
    safety = nested if isinstance(nested, Mapping) else value
    if safety.get("paper_only") is not True:
        return False
    return all(safety.get(field) in (False, None) for field in SAFE_FALSE_FIELDS)


def report_identity(root: Path, descriptor: Mapping[str, Any]) -> dict[str, Any]:
    relative = str(descriptor.get("path") or "")
    path = root / relative
    result: dict[str, Any] = {
        "id": descriptor.get("id"),
        "kind": descriptor.get("kind"),
        "path": relative,
        "status": "NO_EVIDENCE",
    }
    try:
        report = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        result["reason"] = f"report_unavailable:{type(exc).__name__}"
        return result

    kind = str(descriptor.get("kind") or "")
    generated = report.get("generated_at_utc")
    common = {
        "report_schema": report.get("schema_version"),
        "generated_at_utc": generated,
        "cycle_id": report.get("cycle_id") or report.get("current_cycle_id"),
        "cohort_id": report.get("cohort_id"),
        "activation_boundary_utc": (
            report.get("cycle_boundary_utc") or report.get("activation_boundary_utc")
        ),
        "capture_generation_id": (
            report.get("last_processed_capture_generation_id")
            or report.get("cycle_boundary_capture_generation_id")
        ),
        "paper_only": safety_is_paper_only(report),
    }
    result.update(common)
    if not generated:
        result["reason"] = "generated_at_missing"
    elif not common["paper_only"]:
        result["reason"] = "paper_safety_boundary_not_proven"
    elif kind == "cohort" and not all(
        (
            common["cycle_id"],
            common["cohort_id"],
            common["activation_boundary_utc"],
            common["capture_generation_id"],
        )
    ):
        result["reason"] = "cohort_identity_incomplete"
    elif kind == "aggregate" and not isinstance(
        report.get("aggregation_contract"), Mapping
    ):
        result["reason"] = "aggregate_identity_incomplete"
    else:
        result["status"] = "PROVEN"
        result["reason"] = "authoritative_report_identity_complete"
    return result


def build(root: Path, registry: Mapping[str, Any]) -> dict[str, Any]:
    routes = registry.get("report_routes")
    route = routes.get("daily_pnl") if isinstance(routes, Mapping) else None
    if not isinstance(route, Mapping):
        raise ValueError("daily_pnl route missing")
    target_name = str(route.get("target") or "")
    targets = registry.get("targets")
    target = targets.get(target_name) if isinstance(targets, Mapping) else None
    if not isinstance(target, Mapping):
        raise ValueError("daily_pnl target missing")
    authority = str(route.get("authority") or "")
    if authority not in (target.get("authoritative_surfaces") or []):
        raise ValueError("daily_pnl target lacks declared authority")
    if "daily_pnl" in (target.get("non_authoritative_surfaces") or []):
        raise ValueError("daily_pnl target explicitly non-authoritative")
    expected_root = Path(str(target.get("runtime_path") or ""))
    reports = [
        report_identity(root, row)
        for row in (route.get("reports") or [])
        if isinstance(row, Mapping)
    ]
    all_proven = bool(reports) and all(row["status"] == "PROVEN" for row in reports)
    return {
        "schema_version": SCHEMA,
        "status": "PROVEN" if all_proven else "NO_EVIDENCE",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_target": target_name,
        "source_role": target.get("role"),
        "source_authority": authority,
        "source_runtime_path": str(expected_root),
        "observed_root": str(root),
        "root_matches_registry": root == expected_root,
        "reports": reports,
        "forbidden_inference": "server174 executor diagnostics are not current Cycle PnL",
        "safety": {
            "paper_only": True,
            "live_changed": False,
            "orders_sent": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/opt/weather-hunt/new-chat"))
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = build(args.root, read_json(args.registry))
    if args.output:
        atomic_json(args.output, payload)
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if payload["status"] == "PROVEN" and payload["root_matches_registry"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
