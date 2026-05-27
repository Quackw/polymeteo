#!/usr/bin/env python3
"""Read-only operator promotion verdict for cities in PROMOTION_REVIEW.

This script turns the promotion review shortlist into explicit operator
lessons: what is strong, what is still weak, and what exact live class could be
considered later. It does not edit station config, policy rows, live flags, or
the kill switch.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = ROOT / "reports" / "analysis"
PROMOTION_JSON = ANALYSIS_DIR / "city_promotion_review.json"
TRUST_JSON = ANALYSIS_DIR / "polymeteo_2_0_city_trust_radar.json"
OUTPUT_JSON = ANALYSIS_DIR / "promotion_decision_review.json"
OUTPUT_MD = ANALYSIS_DIR / "promotion_decision_review.md"
OUTPUT_CSV = ANALYSIS_DIR / "promotion_decision_review.csv"


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def rows_by_icao(payload: Any) -> dict[str, Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("icao") or "").strip().upper(): row
        for row in rows
        if isinstance(row, Mapping) and str(row.get("icao") or "").strip()
    }


def extract_probe_rate(text: str, label: str) -> str:
    pattern = re.escape(label) + r".*?`([0-9]+/[0-9]+)`\s*=\s*`([0-9.]+)`"
    match = re.search(pattern, text)
    if not match:
        return ""
    return f"{match.group(1)} = {match.group(2)}"


def passport_path(icao: str) -> Path | None:
    mapping = {
        "KLGA": ANALYSIS_DIR / "nyc_readiness_passport.md",
        "RKPK": ANALYSIS_DIR / "busan_readiness_passport.md",
    }
    return mapping.get(icao)


def probe_path(icao: str) -> Path | None:
    mapping = {
        "KLGA": ANALYSIS_DIR / "nyc_wu_web_settlement_probe.md",
        "RKPK": ANALYSIS_DIR / "busan_wu_web_settlement_probe.md",
    }
    return mapping.get(icao)


def source_unit(icao: str) -> str:
    return "Fahrenheit / WU KLGA" if icao == "KLGA" else "Celsius / WU RKPK"


def recommendation(row: Mapping[str, Any], trust: Mapping[str, Any], passport: str, probe: str) -> tuple[str, str, str]:
    icao = str(row.get("icao") or "")
    no_candidates = int(row.get("no_candidates") or 0)
    avoid_total = int(row.get("avoid_total") or 0)
    forward_days = int(row.get("forward_snapshot_days") or 0)
    trust_level = str(trust.get("trust_level") or "unknown")
    source_aligned = "WU_WEB_MARKET_ALIGNED" in passport or "WU_WEB_MARKET_ALIGNED" in probe

    if not source_aligned:
        return (
            "DO_NOT_PROMOTE",
            "source proof is not aligned enough",
            "repair settlement source proof before any alert or trade promotion",
        )
    if forward_days < 7:
        return (
            "KEEP_SHADOW_FORWARD",
            f"only {forward_days} forward days",
            "collect more forward days and rerun promotion review",
        )
    if trust_level == "low" or no_candidates < 5:
        return (
            "PROMOTE_TO_PREVIEW_ONLY",
            "source and forward floor passed, but strategy sample/trust is still thin",
            "allow manual/card preview for NO_upper_neighbor_overpriced only; keep auto-live blocked",
        )
    if avoid_total >= 8 or no_candidates >= 8:
        return (
            "CONSIDER_MICRO_LIVE_AFTER_OPERATOR_CONFIRM",
            "evidence is mature enough for a small live discussion",
            "operator may decide live-micro NO only after flags/kill-switch review",
        )
    return (
        "PROMOTE_TO_PREVIEW_ONLY",
        "positive evidence exists but needs more closed outcomes",
        "manual preview only; collect more NO closeouts",
    )


def build_rows() -> list[dict[str, Any]]:
    promotion_rows = rows_by_icao(read_json(PROMOTION_JSON))
    trust_rows = rows_by_icao(read_json(TRUST_JSON))
    output: list[dict[str, Any]] = []
    for icao, row in sorted(promotion_rows.items()):
        if row.get("decision") != "PROMOTION_REVIEW":
            continue
        passport = read_text(passport_path(icao) or Path())
        probe = read_text(probe_path(icao) or Path())
        verdict, reason, next_action = recommendation(row, trust_rows.get(icao, {}), passport, probe)
        output.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "verdict": verdict,
                "reason": reason,
                "next_action": next_action,
                "source_unit": source_unit(icao),
                "forward_snapshot_days": row.get("forward_snapshot_days"),
                "no_wins": row.get("no_wins"),
                "no_losses": row.get("no_losses"),
                "no_candidates": row.get("no_candidates"),
                "avoid_saved": row.get("avoid_saved"),
                "avoid_total": row.get("avoid_total"),
                "trust_level": trust_rows.get(icao, {}).get("trust_level", ""),
                "settlement_probe_status": "WU_WEB_MARKET_ALIGNED" if "WU_WEB_MARKET_ALIGNED" in (passport + probe) else "unknown",
                "market_wu_rate": extract_probe_rate(probe, "Market vs WU-web v1 historical"),
                "market_iem_rate": extract_probe_rate(probe, "Market vs IEM/KLGA") or extract_probe_rate(probe, "Market vs IEM/RKPK"),
                "allowed_trade_class": "NO_upper_neighbor_overpriced_preview_only",
                "forbidden_trade_classes": "YES_LR_auto, research_micro_probe, auto_live_without_operator_confirm",
            }
        )
    return output


def write_outputs(rows: list[dict[str, Any]]) -> dict[str, Any]:
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "generated_at_utc": generated,
        "mode": "read_only_promotion_decision_review",
        "summary": {
            "rows": len(rows),
            "verdicts": {verdict: sum(1 for row in rows if row["verdict"] == verdict) for verdict in sorted({row["verdict"] for row in rows})},
        },
        "rows": rows,
    }
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        fields = [
            "icao",
            "city",
            "verdict",
            "reason",
            "next_action",
            "source_unit",
            "forward_snapshot_days",
            "no_wins",
            "no_losses",
            "no_candidates",
            "avoid_saved",
            "avoid_total",
            "trust_level",
            "settlement_probe_status",
            "market_wu_rate",
            "market_iem_rate",
            "allowed_trade_class",
            "forbidden_trade_classes",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})

    lines = [
        "# Promotion Decision Review",
        "",
        f"Generated: `{generated}`",
        "",
        "Read-only: no live flags, station config, policy rows, or kill switch are changed.",
        "",
        f"- Summary: `{json.dumps(payload['summary'], ensure_ascii=False, sort_keys=True)}`",
        "",
        "| ICAO | City | Verdict | Evidence | Allowed | Forbidden | Next action |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        evidence = (
            f"source={row['settlement_probe_status']}; forward={row['forward_snapshot_days']}; "
            f"NO={row['no_wins']}/{row['no_candidates']}; avoid={row['avoid_saved']}/{row['avoid_total']}; "
            f"trust={row['trust_level']}; unit={row['source_unit']}"
        )
        lines.append(
            "| {icao} | {city} | `{verdict}` | {evidence} | `{allowed}` | `{forbidden}` | {next_action} |".format(
                icao=row["icao"],
                city=str(row["city"]).replace("|", "/"),
                verdict=row["verdict"],
                evidence=evidence.replace("|", "/"),
                allowed=row["allowed_trade_class"],
                forbidden=row["forbidden_trade_classes"],
                next_action=str(row["next_action"]).replace("|", "/"),
            )
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    rows = build_rows()
    payload = write_outputs(rows)
    print(
        "promotion_decision_review "
        f"rows={payload['summary']['rows']} "
        f"verdicts={json.dumps(payload['summary']['verdicts'], sort_keys=True)} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
