from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: settlement station passport builder for city-level market readiness.

This module is report-only. It does not change live truth, alerts, settlement
contracts, or trading logic.
"""

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from project_paths import BASE_DIR
from gates.project_resolution_guard import resolve_resolution_mode


SETTLEMENT_STATION_MATRIX_PATH = Path("reports/analysis/settlement_station_matrix.csv")
CITY_SETTLEMENT_PASSPORTS_PATH = Path("reports/analysis/city_settlement_passports.md")
SETTLEMENT_PASSPORT_BLOCKERS_PATH = Path("reports/analysis/settlement_passport_blockers.csv")


def settlement_station_from_config(icao: str, cfg: Dict[str, Any]) -> Dict[str, str]:
    mode = resolve_resolution_mode(cfg)
    if mode == "wu_daily_history_finalized":
        station = str(cfg.get("wu_location") or "").split(":", 1)[0].strip() or icao
        return {
            "resolution_mode": mode,
            "settlement_station": station,
            "settlement_source": "Weather Underground daily history",
            "station_rule": "WU station from wu_location/source_url; finalized daily history required",
        }
    if mode == "noaa_timeseries":
        return {
            "resolution_mode": mode,
            "settlement_station": icao,
            "settlement_source": str(cfg.get("source") or "NOAA/weather.gov"),
            "station_rule": "direct observation / NOAA time series",
        }
    return {
        "resolution_mode": mode or "unspecified",
        "settlement_station": icao,
        "settlement_source": str(cfg.get("source") or "unknown"),
        "station_rule": "unverified; explicit settlement source needed",
    }


def evaluate_settlement_passport(
    icao: str,
    cfg: Dict[str, Any],
    signal: Optional[Dict[str, Any]] = None,
    profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    signal = signal or {}
    profile = profile or {}
    station = settlement_station_from_config(icao, cfg)
    city = str(signal.get("city") or signal.get("name") or cfg.get("name") or icao)
    contract_status = _lower(signal.get("temperature_truth_contract_status"))
    truth_status = _first_non_empty(signal.get("temperature_truth_status"), profile.get("truth_status"))
    verification_state = _first_non_empty(
        signal.get("settlement_verification_state"),
        profile.get("settlement_state"),
    )
    verification_label = _first_non_empty(
        signal.get("settlement_verification_label"),
        profile.get("direct_verification_maturity"),
    )
    settlement_check = _lower(signal.get("settlement_truth_check"))
    mismatch = _truthy(signal.get("settlement_mismatch_detected")) or _lower(profile.get("mismatch_frequency")) in {
        "active_mismatch",
        "recurrent_risk",
    }

    readiness, blocker = classify_passport_readiness(
        contract_status=contract_status,
        settlement_check=settlement_check,
        verification_state=_lower(verification_state),
        verification_label=_lower(verification_label),
        mismatch=mismatch,
        resolution_mode=station["resolution_mode"],
    )
    settlement_profile = str(profile.get("settlement_profile") or "")
    if (
        readiness == "CONFIRMED"
        and station["resolution_mode"] == "wu_daily_history_finalized"
        and _lower(settlement_profile) == "open-day support city"
    ):
        readiness = "WATCH"
        blocker = "WU city is still profiled as open-day support; finalized closeout evidence required"

    return {
        "icao": icao,
        "city": city,
        **station,
        "truth_status": truth_status or "",
        "truth_contract_status": contract_status or "",
        "settlement_truth_check": settlement_check or "",
        "settlement_verification_state": verification_state or "",
        "settlement_verification_label": verification_label or "",
        "settlement_profile": settlement_profile,
        "mismatch_detected": str(bool(mismatch)).lower(),
        "passport_status": readiness,
        "blocker": blocker,
        "safe_use": safe_use_for_status(readiness),
    }


def classify_passport_readiness(
    *,
    contract_status: str,
    settlement_check: str,
    verification_state: str,
    verification_label: str,
    mismatch: bool,
    resolution_mode: str,
) -> tuple[str, str]:
    if mismatch or settlement_check == "fail" or contract_status == "blocked_by_source_mismatch":
        return "BLOCKED", "settlement mismatch or source divergence must be closed first"
    if contract_status == "market_confirmed" and settlement_check == "pass":
        return "CONFIRMED", "none"
    if verification_state == "verified_open_day" or settlement_check == "watch":
        return "WATCH", "open-day source is useful support but not finalized settlement truth"
    if resolution_mode == "wu_daily_history_finalized":
        return "GATE", "WU finalized closeout evidence required before promotion"
    if "needs" in verification_label or "verification" in verification_label:
        return "GATE", "verification evidence is incomplete"
    return "UNKNOWN", "explicit settlement evidence missing"


def safe_use_for_status(status: str) -> str:
    return {
        "CONFIRMED": "live truth / Telegram / alerts allowed by existing gates",
        "WATCH": "support and card context only; no hard confirmed alert from open-day source",
        "GATE": "shadow/support only until closeout verification",
        "BLOCKED": "do not trade; fix mismatch first",
        "UNKNOWN": "do not promote; define settlement source",
    }.get(status, "do not promote")


def build_settlement_passport_rows(
    station_configs: Dict[str, Dict[str, Any]],
    signals: Optional[Dict[str, Dict[str, Any]]] = None,
    profiles: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    signals = signals or {}
    profiles = profiles or {}
    rows = [
        evaluate_settlement_passport(icao, cfg, signals.get(icao), profiles.get(icao))
        for icao, cfg in station_configs.items()
    ]
    rows.sort(key=lambda row: (STATUS_ORDER.get(row["passport_status"], 99), row["icao"]))
    return rows


def load_runtime_signal_rows(repo_root: Path) -> Dict[str, Dict[str, Any]]:
    path = repo_root / "runtime/polytrade_signals.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = payload.get("cities") if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        return {}
    return {str(row.get("icao") or ""): row for row in rows if isinstance(row, dict) and row.get("icao")}


def load_city_settlement_profiles(repo_root: Path) -> Dict[str, Dict[str, Any]]:
    path = repo_root / "reports/analysis/city_settlement_profile.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {row.get("icao", ""): row for row in csv.DictReader(f) if row.get("icao")}


def build_special_paris_market_rows(repo_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    tmin_verdict = _extract_verdict(repo_root / "reports/analysis/paris_tmin_settlement_verdict.md")
    if tmin_verdict:
        rows.append(
            {
                "icao": "PARIS_TMIN_LFPB",
                "city": "Paris Tmin",
                "resolution_mode": "wu_daily_history_finalized",
                "settlement_station": "LFPB",
                "settlement_source": "Weather Underground daily history",
                "station_rule": "Paris Tmin market currently points to WU/LFPB",
                "truth_status": "night_low_shadow",
                "truth_contract_status": "trading_pilot",
                "settlement_truth_check": "pending",
                "settlement_verification_state": tmin_verdict,
                "settlement_verification_label": "3/7 closed markets matched; WU exact numeric final still pending",
                "settlement_profile": "night-low pilot",
                "mismatch_detected": "false",
                "passport_status": "WATCH",
                "blocker": "need at least 7 closed Paris Tmin markets and exact WU final cross-check",
                "safe_use": "Telegram /parnight and pilot analysis only; no aggressive trading",
            }
        )

    tmax_verdict = _extract_verdict(repo_root / "reports/analysis/paris_tmax_settlement_contract.md")
    if tmax_verdict:
        rows.append(
            {
                "icao": "PARIS_TMAX_ROUTED",
                "city": "Paris Tmax",
                "resolution_mode": "event_note_routed",
                "settlement_station": "LFPG/LFPB",
                "settlement_source": "Weather Underground daily history",
                "station_rule": "read station from each market event note; source switch detected",
                "truth_status": "event_station_required",
                "truth_contract_status": "source_switch_detected",
                "settlement_truth_check": "gate",
                "settlement_verification_state": tmax_verdict,
                "settlement_verification_label": "station switch LFPG to LFPB",
                "settlement_profile": "source-switch market",
                "mismatch_detected": "true",
                "passport_status": "BLOCKED",
                "blocker": "cannot hard-code one Paris Tmax station; event-note router required",
                "safe_use": "diagnostics only until station router is enforced",
            }
        )
    return rows


def render_city_settlement_passports(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# City Settlement Passports",
        "",
        "This is an operator-facing settlement map. It does not change live truth, alerts, or trading rules.",
        "",
    ]
    for status in ("CONFIRMED", "WATCH", "GATE", "BLOCKED", "UNKNOWN"):
        group = [row for row in rows if row.get("passport_status") == status]
        if not group:
            continue
        lines.extend([f"## {status}", ""])
        for row in group:
            lines.append(
                f"- `{row['icao']}` {row['city']}: station `{row['settlement_station']}`, "
                f"mode `{row['resolution_mode']}`, use: {row['safe_use']}. "
                f"Blocker: {row['blocker']}."
            )
        lines.append("")
    lines.extend(
        [
            "## Rules",
            "",
            "- `CONFIRMED`: can participate in live truth only through existing truth/alert gates.",
            "- `WATCH`: support/card context only; no finalized hard alert from open-day WU source.",
            "- `GATE`: collect closeout evidence before promotion.",
            "- `BLOCKED`: do not trade; source mismatch or station switch must be fixed first.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_settlement_passport_outputs(
    repo_root: Optional[Path] = None,
    station_configs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Path]:
    root = Path(repo_root or BASE_DIR)
    if station_configs is None:
        from polymeteo_unified import STATIONS  # local import keeps tests side-effect light

        station_configs = STATIONS
    rows = build_settlement_passport_rows(
        station_configs,
        signals=load_runtime_signal_rows(root),
        profiles=load_city_settlement_profiles(root),
    )
    rows.extend(build_special_paris_market_rows(root))
    rows.sort(key=lambda row: (STATUS_ORDER.get(row["passport_status"], 99), row["icao"]))

    matrix_path = root / SETTLEMENT_STATION_MATRIX_PATH
    blockers_path = root / SETTLEMENT_PASSPORT_BLOCKERS_PATH
    passports_path = root / CITY_SETTLEMENT_PASSPORTS_PATH
    _write_csv(matrix_path, rows)
    _write_csv(blockers_path, [row for row in rows if row["passport_status"] in {"GATE", "BLOCKED", "UNKNOWN"}])
    passports_path.write_text(render_city_settlement_passports(rows), encoding="utf-8")
    return {
        "matrix": matrix_path,
        "blockers": blockers_path,
        "passports": passports_path,
    }


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else [
        "icao",
        "city",
        "passport_status",
        "blocker",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _extract_verdict(path: Path) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="ignore")
    match = re.search(r"Verdict:\s*\*\*([^*]+)\*\*", text)
    return match.group(1).strip() if match else ""


def _first_non_empty(*values: Any) -> str:
    for value in values:
        if value is not None and str(value).strip() != "":
            return str(value).strip()
    return ""


def _lower(value: Any) -> str:
    return str(value or "").strip().lower()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


STATUS_ORDER = {
    "CONFIRMED": 0,
    "WATCH": 1,
    "GATE": 2,
    "BLOCKED": 3,
    "UNKNOWN": 4,
}


__all__ = [
    "build_settlement_passport_rows",
    "classify_passport_readiness",
    "evaluate_settlement_passport",
    "render_city_settlement_passports",
    "safe_use_for_status",
    "settlement_station_from_config",
    "write_settlement_passport_outputs",
]
