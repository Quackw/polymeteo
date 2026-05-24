#!/usr/bin/env python3
"""Build a machine-readable US trading passport for Polymeteo.

The passport does not enable trading by itself. It translates the US city
readiness evidence into one explicit decision per city so the strategy desk can
distinguish a tiny, capped NO pilot from pure shadow collection.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MATURITY_JSON = ANALYSIS_DIR / "city_maturity_report.json"
UPGRADE_BLOCKERS_MD = ANALYSIS_DIR / "city_upgrade_blockers.md"
OUTPUT_JSON = ANALYSIS_DIR / "us_trading_passport.json"
OUTPUT_MD = ANALYSIS_DIR / "us_trading_passport.md"

US_CITIES: Mapping[str, Dict[str, Any]] = {
    "KAUS": {
        "city": "Austin / Bergstrom",
        "settlement_source": "WU_WEB_KAUS_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "austin_readiness_passport.md",
        "pilot_role": "fast-warm Texas NO/avoid pilot",
    },
    "KDAL": {
        "city": "Dallas / Love Field",
        "settlement_source": "WU_WEB_KDAL_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "dallas_readiness_passport.md",
        "pilot_role": "late-peak Texas NO/avoid pilot",
    },
    "KATL": {
        "city": "Atlanta / Hartsfield-Jackson",
        "settlement_source": "WU_WEB_KATL_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "atlanta_readiness_passport.md",
        "pilot_role": "Southeast humid/convective shadow only",
    },
    "KHOU": {
        "city": "Houston / Hobby",
        "settlement_source": "WU_WEB_KHOU_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "houston_readiness_passport.md",
        "pilot_role": "Gulf humidity/convective range-bucket shadow only",
    },
    "KORD": {
        "city": "Chicago / O'Hare",
        "settlement_source": "WU_WEB_KORD_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "chicago_readiness_passport.md",
        "pilot_role": "Midwest lake-breeze range-bucket shadow only",
    },
    "KMIA": {
        "city": "Miami / International",
        "settlement_source": "WU_WEB_KMIA_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "miami_readiness_passport.md",
        "pilot_role": "tropical marine range-bucket shadow only",
    },
    "KLGA": {
        "city": "NYC / LaGuardia",
        "settlement_source": "WU_WEB_KLGA_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "nyc_readiness_passport.md",
        "pilot_role": "urban/coastal NO/avoid pilot",
    },
    "KLAX": {
        "city": "Los Angeles / LAX",
        "settlement_source": "WU_WEB_KLAX_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "los_angeles_readiness_passport.md",
        "pilot_role": "marine-layer shadow only",
    },
    "KSEA": {
        "city": "Seattle / Sea-Tac",
        "settlement_source": "WU_WEB_KSEA_FAHRENHEIT",
        "readiness_passport": ANALYSIS_DIR / "seattle_readiness_passport.md",
        "pilot_role": "marine-push shadow only",
    },
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def parse_float(text: str, pattern: str) -> Optional[float]:
    match = re.search(pattern, text)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def parse_int(text: str, pattern: str) -> Optional[int]:
    parsed = parse_float(text, pattern)
    return int(parsed) if parsed is not None else None


def maturity_index(payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("icao") or "").upper(): row
        for row in rows
        if isinstance(row, Mapping) and row.get("icao")
    }


def upgrade_line_for(icao: str, text: str) -> str:
    for line in text.splitlines():
        if f"| {icao} |" in line:
            return line
    return ""


def readiness_evidence(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    market_match = parse_float(text, r"market vs WU-web v1 `([0-9.]+)`")
    forward_snapshots = parse_int(text, r"forward snapshots `([0-9]+)`")
    entries = parse_int(text, r"entries `([0-9]+)`")
    status = "missing"
    if "WU_WEB_MARKET_ALIGNED" in text:
        status = "aligned"
    elif text:
        status = "present"
    return {
        "path": str(path),
        "status": status,
        "market_wu_web_match_rate": market_match,
        "forward_snapshots": forward_snapshots,
        "journal_entries": entries,
    }


def classify_city(
    icao: str,
    config: Mapping[str, Any],
    *,
    maturity: Mapping[str, Mapping[str, Any]],
    blockers_text: str,
) -> Dict[str, Any]:
    maturity_row = maturity.get(icao, {})
    evidence = readiness_evidence(Path(config["readiness_passport"]))
    blocker_line = upgrade_line_for(icao, blockers_text)
    forward_days = int(maturity_row.get("forward_snapshot_days") or evidence.get("forward_snapshots") or 0)
    remaining_days = int(maturity_row.get("remaining_forward_days") or max(0, 7 - forward_days))
    match_rate = evidence.get("market_wu_web_match_rate")
    source_aligned = evidence.get("status") == "aligned" and match_rate is not None and match_rate >= 0.98
    hard_blockers: List[str] = []
    if not source_aligned:
        hard_blockers.append("settlement_source_not_verified_enough")
    if "truth_alignment:truth divergence" in blocker_line or "mismatch_detected" in blocker_line:
        hard_blockers.append("truth_alignment_mismatch")
    if "critical" in blocker_line:
        hard_blockers.append("critical_support_or_truth_risk")

    live_no_micro_allowed = False
    live_yes_lr_allowed = False
    posture = "shadow_collecting"
    pilot_reason = "collect more forward evidence"

    # US pilot rule: only NO micro-probes, only for aligned settlement sources,
    # only after at least 3 forward days, and never for critical/mismatch cities.
    if source_aligned and forward_days >= 3 and not hard_blockers:
        if icao in {"KAUS", "KDAL", "KLGA"}:
            live_no_micro_allowed = True
            posture = "conditional_no_micro_pilot"
            pilot_reason = "settlement aligned; enough seed forward days for capped NO micro-probes"
        else:
            posture = "shadow_watch"
            pilot_reason = "source aligned, but city regime remains shadow-only for now"
    elif hard_blockers:
        posture = "blocked"
        pilot_reason = "; ".join(hard_blockers)

    return {
        "icao": icao,
        "city": config["city"],
        "unit": "fahrenheit",
        "settlement_source": config["settlement_source"],
        "pilot_role": config["pilot_role"],
        "posture": posture,
        "live_no_micro_allowed": live_no_micro_allowed,
        "live_yes_lr_allowed": live_yes_lr_allowed,
        "allowed_live_modes": ["NO_MICRO_PROBE"] if live_no_micro_allowed else [],
        "shadow_modes": ["YES_LR", "NO_AVOID", "MARKET_LAG"],
        "forward_snapshot_days": forward_days,
        "remaining_forward_days_to_full_review": remaining_days,
        "source_aligned": source_aligned,
        "readiness_evidence": evidence,
        "maturity_stage": maturity_row.get("maturity_stage"),
        "trade_readiness": maturity_row.get("trade_readiness"),
        "upgrade_blockers": blocker_line,
        "hard_blockers": hard_blockers,
        "decision_reason": pilot_reason,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# US Trading Passport",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "This file does not enable live trading. It defines which US cities may enter the existing capped micro-live shortlist if all normal runtime, price, confidence, edge, and budget gates also pass.",
        "",
        "## Rule",
        "",
        "- Full live remains blocked for US cities.",
        "- YES LR remains shadow-only for US cities.",
        "- NO micro-probe can pass only when the city has WU/Fahrenheit settlement alignment, at least 3 forward days, no hard mismatch, and the normal live filters still pass.",
        "",
        "## Cities",
        "",
        "| ICAO | City | Posture | NO live | YES LR live | Forward days | Settlement | Reason |",
        "|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('city')} | {row.get('posture')} | "
            f"{str(row.get('live_no_micro_allowed')).lower()} | "
            f"{str(row.get('live_yes_lr_allowed')).lower()} | "
            f"{row.get('forward_snapshot_days')} | "
            f"{row.get('settlement_source')} | {row.get('decision_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Operator Reading",
            "",
            "- If there are no trades, it means no US row passed the normal price/confidence/edge/runtime gates.",
            "- Do not force 99% YES / 1% NO markets into orders; that is usually no-liquidity or settlement-risk territory.",
            "- The target today is not random volume. The target is: when a clean US NO appears, it is no longer blocked only because the city is new.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def build_passport(
    *,
    maturity_json: Path = MATURITY_JSON,
    blockers_md: Path = UPGRADE_BLOCKERS_MD,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    maturity_payload = read_json(maturity_json, {})
    blockers_text = blockers_md.read_text(encoding="utf-8") if blockers_md.exists() else ""
    maturity = maturity_index(maturity_payload)
    rows = [
        classify_city(icao, config, maturity=maturity, blockers_text=blockers_text)
        for icao, config in US_CITIES.items()
    ]
    payload = {
        "generated_at_utc": now_utc(),
        "schema_version": 1,
        "policy": {
            "full_us_live_enabled": False,
            "yes_lr_live_enabled": False,
            "no_micro_probe_can_be_allowed": True,
            "risk_caps_are_external": True,
        },
        "rows": rows,
        "summary": {
            "cities": len(rows),
            "no_micro_allowed": sum(1 for row in rows if row["live_no_micro_allowed"]),
            "yes_lr_allowed": sum(1 for row in rows if row["live_yes_lr_allowed"]),
            "blocked": sum(1 for row in rows if row["posture"] == "blocked"),
        },
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = build_passport()
    summary = payload["summary"]
    print(
        "us_trading_passport "
        f"cities={summary['cities']} "
        f"no_micro_allowed={summary['no_micro_allowed']} "
        f"yes_lr_allowed={summary['yes_lr_allowed']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
