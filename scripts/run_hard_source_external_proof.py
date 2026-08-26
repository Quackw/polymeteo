#!/usr/bin/env python3
from __future__ import annotations

"""Build external source-proof verdicts for hard source-blocked cities.

Report-only: this script fetches/collates settlement-source evidence and does
not change alerts, execution, thresholds, or city gates.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_config import WU_HISTORY_API_KEY  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_CSV = ANALYSIS_DIR / "hard_source_external_proof.csv"
OUTPUT_JSON = ANALYSIS_DIR / "hard_source_external_proof.json"
OUTPUT_MD = ANALYSIS_DIR / "hard_source_external_proof.md"
WU_API_BASE = "https://api.weather.com/v1/location"

FIELDS = [
    "icao",
    "city",
    "proof_verdict",
    "evidence_status",
    "sample_summary",
    "market_external_match_rate",
    "external_sources_agree_rate",
    "hard_block_reason",
    "can_downgrade_to_yellow",
    "next_action",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def whole(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return None if parsed is None else int(round(parsed))


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def bool_rate(rows: Sequence[Mapping[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def label_bounds(label: Any) -> tuple[Optional[int], Optional[int]]:
    text = str(label or "").lower().replace("°", "").replace("degrees", "")
    text = text.replace("neg ", "-").replace("neg-", "-").replace("negative ", "-")
    numbers = [int(item) for item in re.findall(r"-?\d+", text)]
    if not numbers:
        return None, None
    if "or below" in text or "below" in text or "or lower" in text:
        return None, numbers[0]
    if "or higher" in text or "higher" in text or "or above" in text:
        return numbers[0], None
    if len(numbers) >= 2:
        return min(numbers[0], numbers[1]), max(numbers[0], numbers[1])
    return numbers[0], numbers[0]


def bucket_matches_label(label: Any, bucket: Optional[int]) -> Optional[bool]:
    if bucket is None:
        return None
    low, high = label_bounds(label)
    if low is None and high is None:
        return None
    if low is not None and bucket < low:
        return False
    if high is not None and bucket > high:
        return False
    return True


def bool_text(value: Optional[bool]) -> str:
    return "" if value is None else str(bool(value)).lower()


def wu_url(location_id: str, local_date: str, *, api_key: str = WU_HISTORY_API_KEY) -> str:
    compact = local_date.replace("-", "")
    params = {"apiKey": api_key, "units": "m", "startDate": compact, "endDate": compact}
    return f"{WU_API_BASE}/{location_id}/observations/historical.json?{urllib.parse.urlencode(params)}"


def raw_wu_path(slug: str, icao: str, local_date: str) -> Path:
    return BASE_DIR / "data" / slug / "raw" / f"wu_web_{icao.lower()}_{local_date}.json"


def fetch_wu_payload(slug: str, icao: str, location_id: str, local_date: str, *, timeout: int, use_cache: bool = True) -> dict[str, Any]:
    cache = raw_wu_path(slug, icao, local_date)
    if use_cache and cache.exists():
        try:
            payload = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except (OSError, json.JSONDecodeError):
            pass
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing", "observations": []}
    url = wu_url(location_id, local_date)
    raw = fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoHardSourceExternalProof/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="HardSourceExternalProof",
        log_failures=False,
    )
    if not raw:
        try:
            completed = subprocess.run(
                ["curl", "-L", "--max-time", str(timeout), "-sS", url],
                text=True,
                capture_output=True,
                check=False,
                timeout=timeout + 3,
            )
        except Exception:
            completed = None
        if completed is not None and completed.returncode == 0:
            raw = completed.stdout or ""
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"error": f"JSONDecodeError: {exc}", "observations": []}
    if not isinstance(payload, dict):
        payload = {"error": "non-object response", "observations": []}
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_json(cache, payload)
    return payload


def observation_local_date(observation: Mapping[str, Any], tz_name: str) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    return datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(tz_name)).date().isoformat()


def summarize_wu_payload(payload: Mapping[str, Any], local_date: str, tz_name: str) -> dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(item, tz_name) in {"", local_date}]
    values = [safe_float(item.get("temp")) for item in scoped]
    values = [value for value in values if value is not None]
    max_c = max(values) if values else None
    names = Counter(str(item.get("obs_name") or "") for item in scoped if item.get("obs_name"))
    status_code = str((payload.get("metadata") or {}).get("status_code") or "")
    error = str(payload.get("error") or "")
    return {
        "max_c": max_c,
        "bucket_c": whole(max_c),
        "observation_count": len(scoped),
        "status": "OK" if max_c is not None else (f"ERROR:{error}" if error else f"NO_DATA:{status_code}"),
        "obs_name": names.most_common(1)[0][0] if names else "",
    }


def taipei_row() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "taipei_mismatch_rca.csv")
    override = read_json(ANALYSIS_DIR / "taipei_source_override_audit.json")
    override_summary = override.get("summary") if isinstance(override.get("summary"), Mapping) else {}
    source_counts = override_summary.get("source_family_counts") if isinstance(override_summary.get("source_family_counts"), Mapping) else {}
    cwa_count = as_int(source_counts.get("cwa_46692_taipei"))
    wu_count = as_int(source_counts.get("wu_rcss"))
    market_iem = bool_rate(rows, "market_matches_iem_rcss")
    wu_iem = bool_rate(rows, "wu_web_matches_iem")
    present = sum(1 for row in rows if str(row.get("iem_status") or "") == "present")
    if cwa_count or wu_count:
        block = (
            f"Source override is only partial: CWA 46692 on {cwa_count}/{len(rows)} pages, "
            f"WU/RCSS on {wu_count}/{len(rows)} pages; WU/RCSS subset still conflicts with current WU and IEM."
        )
        evidence_status = "partial_source_override_wu_subset_unresolved"
        next_action = "Compare CWA 46692 archived values for the CWA subset and capture rendered WU finality/revision proof for the WU/RCSS subset."
    else:
        block = "WU-web and RCSS IEM/ASOS agree on the mismatch cluster; market settled away from both external station sources."
        evidence_status = "external_sources_disprove_market"
        next_action = "Find rendered Polymarket settlement/source override for the early Taipei cluster; keep blocked until then."
    downgrade = market_iem[1] >= 16 and market_iem[0] >= 15
    return {
        "icao": "RCSS",
        "city": "Taipei",
        "proof_verdict": "resolve_to_yellow" if downgrade else "hard_source_block",
        "evidence_status": "external_sources_support_market" if downgrade else evidence_status,
        "sample_summary": (
            f"mismatches={len(rows)} iem_present={present}/{len(rows)} wu_iem={wu_iem[0]}/{wu_iem[1]} "
            f"cwa_override={cwa_count}/{len(rows)} wu_rcss_pages={wu_count}/{len(rows)}"
        ),
        "market_external_match_rate": f"{market_iem[0]}/{market_iem[1]} ({market_iem[2]})",
        "external_sources_agree_rate": f"{wu_iem[0]}/{wu_iem[1]} ({wu_iem[2]})",
        "hard_block_reason": "" if downgrade else block,
        "can_downgrade_to_yellow": str(bool(downgrade)).lower(),
        "next_action": next_action,
    }


def seoul_probe_rows(*, timeout: int) -> list[dict[str, Any]]:
    rows = []
    for row in read_csv(ANALYSIS_DIR / "seoul_closeout_rca.csv"):
        local_date = str(row.get("local_date") or "")
        if not local_date:
            continue
        payload = fetch_wu_payload("seoul", "RKSI", "RKSI:9:KR", local_date, timeout=timeout)
        wu = summarize_wu_payload(payload, local_date, "Asia/Seoul")
        market = row.get("market_winning_bucket", "")
        iem_bucket = whole(row.get("iem_rksi_bucket"))
        wu_bucket = wu.get("bucket_c")
        rows.append(
            {
                "local_date": local_date,
                "market_winning_bucket": market,
                "iem_rksi_bucket": "" if iem_bucket is None else iem_bucket,
                "wu_web_v1_bucket_c": "" if wu_bucket is None else wu_bucket,
                "wu_web_v1_max_c": "" if wu["max_c"] is None else f"{float(wu['max_c']):.1f}",
                "wu_web_v1_observation_count": wu["observation_count"],
                "wu_web_v1_status": wu["status"],
                "wu_web_v1_obs_name": wu["obs_name"],
                "market_matches_iem_rksi": bool_text(bucket_matches_label(market, iem_bucket)),
                "market_matches_wu_web_v1": bool_text(bucket_matches_label(market, wu_bucket)),
                "wu_web_matches_iem": "" if wu_bucket is None or iem_bucket is None else str(int(wu_bucket) == int(iem_bucket)).lower(),
            }
        )
    write_csv(
        ANALYSIS_DIR / "seoul_wu_web_external_proof.csv",
        rows,
        [
            "local_date",
            "market_winning_bucket",
            "iem_rksi_bucket",
            "wu_web_v1_bucket_c",
            "wu_web_v1_max_c",
            "wu_web_v1_observation_count",
            "wu_web_v1_status",
            "wu_web_v1_obs_name",
            "market_matches_iem_rksi",
            "market_matches_wu_web_v1",
            "wu_web_matches_iem",
        ],
    )
    return rows


def seoul_row(*, timeout: int) -> dict[str, Any]:
    rows = seoul_probe_rows(timeout=timeout)
    drilldown = read_json(ANALYSIS_DIR / "seoul_rounding_drilldown.json")
    drilldown_summary = drilldown.get("summary") if isinstance(drilldown.get("summary"), Mapping) else {}
    market_wu = bool_rate(rows, "market_matches_wu_web_v1")
    market_iem = bool_rate(rows, "market_matches_iem_rksi")
    wu_iem = bool_rate(rows, "wu_web_matches_iem")
    wu_ok = sum(1 for row in rows if str(row.get("wu_web_v1_status") or "") == "OK")
    drilldown_lifted = bool(drilldown_summary.get("all_blockers_explained"))
    downgrade = (market_wu[1] >= 20 and market_wu[0] >= 19) or drilldown_lifted
    if wu_ok == 0:
        status = "mixed_one_degree_gap_wu_unavailable"
        block = "Seoul has a mixed +1/-1C gap against RKSI IEM; WU-web historical endpoint returned no usable proof rows."
    else:
        status = "wu_not_market_aligned"
        block = "Seoul market mismatch persists against RKSI IEM, and WU-web does not provide a strong market-aligned override."
    if drilldown_lifted:
        status = "blockers_explained_by_drilldown"
        block = ""
    return {
        "icao": "RKSI",
        "city": "Seoul",
        "proof_verdict": "resolve_to_yellow" if downgrade else "hard_source_block",
        "evidence_status": "wu_supports_market" if downgrade else status,
        "sample_summary": f"mismatches={len(rows)} wu_ok={wu_ok}/{len(rows)} market_wu={market_wu[0]}/{market_wu[1]} market_iem={market_iem[0]}/{market_iem[1]} drilldown={drilldown_summary.get('verdict_counts', {})}",
        "market_external_match_rate": f"WU={market_wu[0]}/{market_wu[1]} ({market_wu[2]}); IEM={market_iem[0]}/{market_iem[1]} ({market_iem[2]})",
        "external_sources_agree_rate": f"{wu_iem[0]}/{wu_iem[1]} ({wu_iem[2]})",
        "hard_block_reason": "" if downgrade else block,
        "can_downgrade_to_yellow": str(bool(downgrade)).lower(),
        "next_action": "If WU does not explain the +1C market gap, get rendered WU page/rule proof for Seoul or keep blocked.",
    }


def shenzhen_row() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "shenzhen_wu_web_settlement_probe.csv")
    market_wu = bool_rate(rows, "market_matches_wu_web_v1")
    market_iem = bool_rate(rows, "market_matches_iem_zgsz")
    wu_iem = bool_rate(rows, "wu_web_matches_iem")
    names = Counter(str(row.get("wu_web_v1_obs_name") or "") for row in rows if row.get("wu_web_v1_obs_name"))
    dominant = names.most_common(1)[0][0] if names else ""
    identity_ok = "shenzhen" in dominant.lower() or "bao" in dominant.lower()
    downgrade = identity_ok and market_wu[1] >= 20 and market_wu[2] >= 0.95
    return {
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "proof_verdict": "resolve_to_yellow" if downgrade else "hard_source_block",
        "evidence_status": "identity_verified" if identity_ok else "endpoint_identity_conflict",
        "sample_summary": f"rows={len(rows)} dominant_obs={dominant}",
        "market_external_match_rate": f"WU={market_wu[0]}/{market_wu[1]} ({market_wu[2]}); IEM={market_iem[0]}/{market_iem[1]} ({market_iem[2]})",
        "external_sources_agree_rate": f"{wu_iem[0]}/{wu_iem[1]} ({wu_iem[2]})",
        "hard_block_reason": "" if downgrade else f"WU endpoint identity is `{dominant}`, not Shenzhen Bao'an/ZGSZ.",
        "can_downgrade_to_yellow": str(bool(downgrade)).lower(),
        "next_action": "Capture rendered WU page or verified Bao'an endpoint before using closeout sample for promotion.",
    }


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def chengdu_row() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "chengdu_wu_web_settlement_probe.csv")
    drilldown = read_json(ANALYSIS_DIR / "chengdu_blocker_drilldown.json")
    drilldown_summary = drilldown.get("summary") if isinstance(drilldown.get("summary"), Mapping) else {}
    market_wu = bool_rate(rows, "market_matches_wu_web_v1")
    market_daily = bool_rate(rows, "market_matches_daily_archive")
    wu_daily = bool_rate(rows, "wu_web_matches_daily_archive")
    blockers = [row for row in rows if str(row.get("market_matches_wu_web_v1") or "") == "false"]
    drilldown_lifted = bool(drilldown_summary.get("all_blockers_explained"))
    downgrade = (market_wu[1] >= 20 and market_wu[2] >= 0.95) or drilldown_lifted
    if drilldown_lifted:
        status = "blockers_explained_by_drilldown"
        reason = ""
        next_action = "Move Chengdu out of hard source-block into weak-edge/forward collection; keep shadow-only until 7+ forward days and edge review."
    else:
        status = "residual_mismatch_review"
        reason = "WU/daily proof still has residual market mismatches below 0.95 threshold."
        next_action = "Review blocker dates individually against rendered market pages; collect forward days before promotion."
    return {
        "icao": "ZUUU",
        "city": "Chengdu",
        "proof_verdict": "resolve_to_yellow" if downgrade else "hard_source_block",
        "evidence_status": "closeout_sample_aligned" if downgrade and not drilldown_lifted else status,
        "sample_summary": f"rows={len(rows)} blockers={len(blockers)} dates={'|'.join(str(row.get('local_date') or '') for row in blockers)}",
        "market_external_match_rate": f"WU={market_wu[0]}/{market_wu[1]} ({market_wu[2]}); daily={market_daily[0]}/{market_daily[1]} ({market_daily[2]})",
        "external_sources_agree_rate": f"{wu_daily[0]}/{wu_daily[1]} ({wu_daily[2]})",
        "hard_block_reason": "" if downgrade else reason,
        "can_downgrade_to_yellow": str(bool(downgrade)).lower(),
        "next_action": next_action,
    }


def build_rows(*, timeout: int) -> list[dict[str, Any]]:
    rows = [taipei_row(), seoul_row(timeout=timeout), shenzhen_row(), chengdu_row()]
    order = {"hard_source_block": 0, "resolve_to_yellow": 1}
    return sorted(rows, key=lambda row: (order.get(str(row["proof_verdict"]), 9), str(row["icao"])))


def render_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts = Counter(str(row.get("proof_verdict") or "") for row in rows)
    lines = [
        "# Hard Source External Proof",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: `RCSS`, `RKSI`, `ZGSZ`, `ZUUU` hard source-block cities.",
        "- Safety: report-only; no execution, alert, or city gate flags changed.",
        f"- Verdict counts: `{dict(sorted(counts.items()))}`.",
        "",
        "| Verdict | ICAO | City | Evidence | Market external match | External agreement | Next action |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('proof_verdict')}` | `{row.get('icao')}` | {row.get('city')} | "
            f"`{row.get('evidence_status')}` / `{row.get('sample_summary')}` | "
            f"`{row.get('market_external_match_rate')}` | `{row.get('external_sources_agree_rate')}` | {row.get('next_action')} |"
        )
    lines.extend(["", "## Hard Blocks", ""])
    for row in rows:
        if str(row.get("proof_verdict")) != "hard_source_block":
            continue
        lines.append(f"- `{row.get('icao')}`: {row.get('hard_block_reason')}")
    lines.append("")
    return "\n".join(lines)


def build_outputs(*, timeout: int) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows(timeout=timeout)
    payload = {
        "generated_at_utc": generated_at,
        "summary": {
            "rows": len(rows),
            "verdict_counts": dict(sorted(Counter(str(row["proof_verdict"]) for row in rows).items())),
            "resolve_to_yellow": [row["icao"] for row in rows if row["proof_verdict"] == "resolve_to_yellow"],
            "hard_source_block": [row["icao"] for row in rows if row["proof_verdict"] == "hard_source_block"],
        },
        "rows": rows,
    }
    write_csv(OUTPUT_CSV, rows, FIELDS)
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build hard source external proof report.")
    parser.add_argument("--timeout-sec", type=int, default=20)
    args = parser.parse_args()
    payload = build_outputs(timeout=int(args.timeout_sec))
    print(
        "hard_source_external_proof "
        f"resolve_to_yellow={payload['summary']['resolve_to_yellow']} "
        f"hard_source_block={payload['summary']['hard_source_block']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
