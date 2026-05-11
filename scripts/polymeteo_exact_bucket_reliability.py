#!/usr/bin/env python3
from __future__ import annotations

"""Exact-bucket reliability diagnostics for Polymeteo.

This is a report-only layer. It turns the QRF feature log into practical
operator/model diagnostics for exact Tmax buckets:

- how often exact contracts hit by city, price band, and regime;
- where upper-neighbor contracts were tempting but failed;
- where forecast/model centers sat above the final bucket after peak lock.
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_INPUT_PATH = BASE_DIR / "data" / "qrf_feature_log.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "exact_bucket_reliability.md"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "exact_bucket_reliability.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "exact_bucket_reliability_latest.json"


STRICT_TRUTH_STATUSES = {
    "direct_observation",
    "market_confirmed",
    "wu_history_finalized",
    "finalized",
}

STRICT_CONTRACT_STATUSES = {
    "market_confirmed",
    "finalized",
    "resolved",
}

STRICT_LADDERS = {
    "market_confirmed",
    "confirmed",
}


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_half_up(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(float(value) + 0.5))


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def probability_band(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "unknown"
    if number < 0.05:
        return "<5%"
    if number < 0.20:
        return "5-20%"
    if number < 0.40:
        return "20-40%"
    if number < 0.60:
        return "40-60%"
    if number < 0.80:
        return "60-80%"
    if number < 0.95:
        return "80-95%"
    return "95%+"


def normalize_contract_label(value: Any) -> str:
    text = str(value or "").strip().replace("°C", "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def market_odds(row: Mapping[str, Any]) -> Dict[str, float]:
    raw = row.get("market_odds_json")
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    odds: Dict[str, float] = {}
    for key, value in parsed.items():
        number = safe_float(value)
        if number is not None:
            odds[normalize_contract_label(key)] = number
    return odds


def price_for_bucket(row: Mapping[str, Any], bucket: Optional[float]) -> Optional[float]:
    if bucket is None:
        return None
    label = str(int(round(float(bucket))))
    odds = market_odds(row)
    if label in odds:
        return odds[label]
    return safe_float(row.get("market_predicted_contract_price"))


def is_strict_truth(row: Mapping[str, Any]) -> bool:
    truth_status = str(row.get("truth_status") or "")
    contract_status = str(row.get("truth_contract_status") or "")
    ladder = str(row.get("temperature_decision_ladder") or "")
    resolution_status = str(row.get("resolution_status") or "")
    if truth_status in STRICT_TRUTH_STATUSES:
        return True
    if contract_status in STRICT_CONTRACT_STATUSES:
        return True
    if ladder in STRICT_LADDERS:
        return True
    return "direct_observation" in resolution_status or "finalized" in resolution_status


def is_resolved_exact(row: Mapping[str, Any], *, strict_only: bool) -> bool:
    if row.get("market_contract_operator") != "exact":
        return False
    if row.get("contract_hit_int") is None:
        return False
    if safe_float(row.get("truth_bucket")) is None or safe_float(row.get("market_contract_bucket_c")) is None:
        return False
    if strict_only and not is_strict_truth(row):
        return False
    return True


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def pct(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def fmt(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}"


def exact_metrics(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "n": 0,
            "hit_rate": None,
            "avg_price": None,
            "upper_neighbor_trap_rate": None,
            "tradable_upper_neighbor_trap_rate": None,
            "forecast_above_truth_rate": None,
            "model_above_truth_rate": None,
            "buy_upper_trap_count": 0,
        }
    hits = [int(row.get("contract_hit_int") or 0) for row in rows]
    prices = [safe_float(row.get("market_predicted_contract_price")) for row in rows]
    prices = [item for item in prices if item is not None]
    upper_rows = [row for row in rows if bucket_delta(row) == 1]
    tradable_upper_rows = [
        row
        for row in upper_rows
        if (price := safe_float(row.get("market_predicted_contract_price"))) is not None and 0.05 <= price <= 0.95
    ]
    forecast_above = [row for row in rows if forecast_bucket_delta(row) is not None and forecast_bucket_delta(row) > 0]
    model_above = [row for row in rows if model_bucket_delta(row) is not None and model_bucket_delta(row) > 0]
    buy_upper_traps = [
        row
        for row in upper_rows
        if str(row.get("decision") or "") == "BUY" and int(row.get("contract_hit_int") or 0) == 0
    ]
    return {
        "n": len(rows),
        "hit_rate": sum(hits) / len(hits),
        "avg_price": mean(prices),
        "upper_neighbor_trap_rate": len(upper_rows) / len(rows),
        "tradable_upper_neighbor_trap_rate": len(tradable_upper_rows) / len(rows),
        "forecast_above_truth_rate": len(forecast_above) / len(rows),
        "model_above_truth_rate": len(model_above) / len(rows),
        "buy_upper_trap_count": len(buy_upper_traps),
    }


def bucket_delta(row: Mapping[str, Any]) -> Optional[int]:
    contract = safe_float(row.get("market_contract_bucket_c"))
    truth = safe_float(row.get("truth_bucket"))
    if contract is None or truth is None:
        return None
    return int(round(contract - truth))


def forecast_bucket_delta(row: Mapping[str, Any]) -> Optional[int]:
    forecast_bucket = round_half_up(safe_float(row.get("forecast_final_max_c")))
    truth_bucket = round_half_up(safe_float(row.get("truth_bucket")))
    if forecast_bucket is None or truth_bucket is None:
        return None
    return forecast_bucket - truth_bucket


def model_bucket_delta(row: Mapping[str, Any]) -> Optional[int]:
    model_bucket = round_half_up(safe_float(row.get("model_avg_c")))
    truth_bucket = round_half_up(safe_float(row.get("truth_bucket")))
    if model_bucket is None or truth_bucket is None:
        return None
    return model_bucket - truth_bucket


def group_metrics(
    rows: Sequence[Mapping[str, Any]],
    *,
    scope: str,
    segment: str,
    getter: Callable[[Mapping[str, Any]], Any],
) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        value = getter(row)
        if value in (None, ""):
            value = "unknown"
        grouped[str(value)].append(row)
    result: List[Dict[str, Any]] = []
    for value, scoped_rows in sorted(grouped.items()):
        result.append(
            {
                "scope": scope,
                "segment": segment,
                "segment_value": value,
                **exact_metrics(scoped_rows),
            }
        )
    return result


def build_metric_rows(rows: Sequence[Mapping[str, Any]], *, scope: str) -> List[Dict[str, Any]]:
    result = [{"scope": scope, "segment": "overall", "segment_value": "all", **exact_metrics(rows)}]
    result.extend(group_metrics(rows, scope=scope, segment="city", getter=lambda row: row.get("icao")))
    result.extend(
        group_metrics(
            rows,
            scope=scope,
            segment="market_price_band",
            getter=lambda row: probability_band(row.get("market_predicted_contract_price")),
        )
    )
    result.extend(group_metrics(rows, scope=scope, segment="time_segment", getter=lambda row: row.get("time_segment")))
    result.extend(group_metrics(rows, scope=scope, segment="day_state", getter=lambda row: row.get("day_state")))
    result.extend(group_metrics(rows, scope=scope, segment="boundary_risk", getter=lambda row: row.get("boundary_risk_status")))
    result.extend(group_metrics(rows, scope=scope, segment="source_quality", getter=lambda row: row.get("source_quality_grade")))
    result.extend(group_metrics(rows, scope=scope, segment="truth_status", getter=lambda row: row.get("truth_status")))
    return result


def upper_neighbor_traps(rows: Sequence[Mapping[str, Any]], limit: int = 20) -> List[Dict[str, Any]]:
    traps: List[Dict[str, Any]] = []
    for row in rows:
        if bucket_delta(row) != 1:
            continue
        price = safe_float(row.get("market_predicted_contract_price"))
        if price is None or price < 0.05 or price > 0.95:
            continue
        truth = safe_float(row.get("truth_bucket"))
        contract = safe_float(row.get("market_contract_bucket_c"))
        traps.append(
            {
                "timestamp_utc": row.get("timestamp_utc"),
                "local_date": row.get("local_date"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "truth_bucket": truth,
                "upper_bucket": contract,
                "price": price,
                "price_band": probability_band(price),
                "day_state": row.get("day_state"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "forecast_final_max_c": safe_float(row.get("forecast_final_max_c")),
                "model_avg_c": safe_float(row.get("model_avg_c")),
                "decision": row.get("decision"),
                "source_quality_grade": row.get("source_quality_grade"),
            }
        )
    traps.sort(key=lambda item: (safe_float(item.get("price")) or 0.0), reverse=True)
    return traps[:limit]


def model_over_truth_after_peak(rows: Sequence[Mapping[str, Any]], limit: int = 20) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for row in rows:
        if str(row.get("day_state") or "") not in {"PEAK_LOCKED", "CLOSEOUT", "PAST_PEAK"}:
            continue
        f_delta = forecast_bucket_delta(row)
        m_delta = model_bucket_delta(row)
        if (f_delta is None or f_delta <= 0) and (m_delta is None or m_delta <= 0):
            continue
        items.append(
            {
                "timestamp_utc": row.get("timestamp_utc"),
                "local_date": row.get("local_date"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "truth_bucket": safe_float(row.get("truth_bucket")),
                "forecast_bucket_delta": f_delta,
                "model_bucket_delta": m_delta,
                "forecast_final_max_c": safe_float(row.get("forecast_final_max_c")),
                "model_avg_c": safe_float(row.get("model_avg_c")),
                "day_state": row.get("day_state"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "source_quality_grade": row.get("source_quality_grade"),
            }
        )
    items.sort(
        key=lambda item: (
            int(item.get("forecast_bucket_delta") or 0) + int(item.get("model_bucket_delta") or 0),
            str(item.get("timestamp_utc") or ""),
        ),
        reverse=True,
    )
    return items[:limit]


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "scope",
        "segment",
        "segment_value",
        "n",
        "hit_rate",
        "avg_price",
        "upper_neighbor_trap_rate",
        "tradable_upper_neighbor_trap_rate",
        "forecast_above_truth_rate",
        "model_above_truth_rate",
        "buy_upper_trap_count",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def city_metric_map(metric_rows: Sequence[Mapping[str, Any]], *, scope: str = "strict") -> Dict[str, Dict[str, Any]]:
    cities: Dict[str, Dict[str, Any]] = {}
    for row in metric_rows:
        if row.get("scope") != scope or row.get("segment") != "city":
            continue
        icao = str(row.get("segment_value") or "").strip().upper()
        if not icao:
            continue
        cities[icao] = {
            "n": row.get("n"),
            "hit_rate": row.get("hit_rate"),
            "avg_price": row.get("avg_price"),
            "upper_neighbor_trap_rate": row.get("upper_neighbor_trap_rate"),
            "tradable_upper_neighbor_trap_rate": row.get("tradable_upper_neighbor_trap_rate"),
            "forecast_above_truth_rate": row.get("forecast_above_truth_rate"),
            "model_above_truth_rate": row.get("model_above_truth_rate"),
            "buy_upper_trap_count": row.get("buy_upper_trap_count"),
        }
    return cities


def render_report(
    *,
    input_path: Path,
    strict_rows: Sequence[Mapping[str, Any]],
    all_rows: Sequence[Mapping[str, Any]],
    metric_rows: Sequence[Mapping[str, Any]],
    traps: Sequence[Mapping[str, Any]],
    over_after_peak: Sequence[Mapping[str, Any]],
) -> str:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    strict_overall = next(row for row in metric_rows if row["scope"] == "strict" and row["segment"] == "overall")
    all_overall = next(row for row in metric_rows if row["scope"] == "all_resolved" and row["segment"] == "overall")
    city_rows = [
        row
        for row in metric_rows
        if row["scope"] == "strict" and row["segment"] == "city" and int(row.get("n") or 0) >= 3
    ]
    city_rows.sort(key=lambda row: (float(row.get("hit_rate") or 0.0), int(row.get("n") or 0)))

    lines = [
        "# Exact-Bucket Reliability",
        "",
        f"- Generated at UTC: `{generated_at}`.",
        f"- Input: `{input_path}`.",
        "- Mode: **report-only / shadow**, no BUY/WAIT/NO changes.",
        "",
        "## Summary",
        "",
        "| Scope | Rows | Hit rate | Avg market price | Upper-neighbor trap share | Forecast above truth | Model above truth |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        (
            f"| strict truth | {strict_overall['n']} | {pct(strict_overall['hit_rate'])} | "
            f"{pct(strict_overall['avg_price'])} | {pct(strict_overall['tradable_upper_neighbor_trap_rate'])} | "
            f"{pct(strict_overall['forecast_above_truth_rate'])} | {pct(strict_overall['model_above_truth_rate'])} |"
        ),
        (
            f"| all resolved/proxy | {all_overall['n']} | {pct(all_overall['hit_rate'])} | "
            f"{pct(all_overall['avg_price'])} | {pct(all_overall['tradable_upper_neighbor_trap_rate'])} | "
            f"{pct(all_overall['forecast_above_truth_rate'])} | {pct(all_overall['model_above_truth_rate'])} |"
        ),
        "",
        "## City Weak Spots",
        "",
    ]
    if city_rows:
        lines.extend(["| City | Rows | Hit rate | Upper-neighbor traps | Forecast above truth | Model above truth |", "| --- | ---: | ---: | ---: | ---: | ---: |"])
        for row in city_rows[:12]:
            lines.append(
                f"| `{row['segment_value']}` | {row['n']} | {pct(row['hit_rate'])} | "
                f"{pct(row['tradable_upper_neighbor_trap_rate'])} | {pct(row['forecast_above_truth_rate'])} | "
                f"{pct(row['model_above_truth_rate'])} |"
            )
    else:
        lines.append("- Not enough strict city samples yet.")

    lines.extend(["", "## Upper-Neighbor Trap Examples", ""])
    if traps:
        lines.extend(["| Time UTC | City | Date | Truth | Upper | Price | Day state | Risk | Decision |", "| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |"])
        for row in traps[:12]:
            lines.append(
                f"| {row.get('timestamp_utc') or '—'} | `{row.get('icao')}` | {row.get('local_date') or '—'} | "
                f"{fmt(row.get('truth_bucket'), 0)} | {fmt(row.get('upper_bucket'), 0)} | {pct(row.get('price'))} | "
                f"{row.get('day_state') or '—'} | {row.get('boundary_risk_status') or '—'} | {row.get('decision') or '—'} |"
            )
    else:
        lines.append("- No strict upper-neighbor traps found yet.")

    lines.extend(["", "## Forecast/Model Above Truth After Peak", ""])
    if over_after_peak:
        lines.extend(["| Time UTC | City | Date | Truth | Forecast | Model avg | Day state | Risk |", "| --- | --- | --- | ---: | ---: | ---: | --- | --- |"])
        for row in over_after_peak[:12]:
            lines.append(
                f"| {row.get('timestamp_utc') or '—'} | `{row.get('icao')}` | {row.get('local_date') or '—'} | "
                f"{fmt(row.get('truth_bucket'), 0)} | {fmt(row.get('forecast_final_max_c'), 1)} | "
                f"{fmt(row.get('model_avg_c'), 1)} | {row.get('day_state') or '—'} | {row.get('boundary_risk_status') or '—'} |"
            )
    else:
        lines.append("- No strict post-peak over-center cases found yet.")

    lines.extend(
        [
            "",
            "## Practical Read",
            "- Use the strict section for model changes; the all-resolved/proxy section is diagnostic only.",
            "- High upper-neighbor trap share means the card should warn harder before chasing the next degree.",
            "- Forecast/model above truth after peak is the case where scenario center should stay educational, not actionable.",
            "- Next safe step: keep this report in nightly runs, then convert stable patterns into card wording only.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_exact_bucket_reliability(
    *,
    input_path: Path = DEFAULT_INPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
) -> Dict[str, Any]:
    rows = load_jsonl(input_path)
    all_exact = [row for row in rows if is_resolved_exact(row, strict_only=False)]
    strict_exact = [row for row in rows if is_resolved_exact(row, strict_only=True)]
    metric_rows = build_metric_rows(strict_exact, scope="strict") + build_metric_rows(all_exact, scope="all_resolved")
    traps = upper_neighbor_traps(strict_exact)
    over_after_peak = model_over_truth_after_peak(strict_exact)

    write_csv(metric_rows, csv_path)
    report = render_report(
        input_path=input_path,
        strict_rows=strict_exact,
        all_rows=all_exact,
        metric_rows=metric_rows,
        traps=traps,
        over_after_peak=over_after_peak,
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    payload = {
        "status": "ok",
        "input_path": str(input_path),
        "report_path": str(report_path),
        "csv_path": str(csv_path),
        "strict_exact_rows": len(strict_exact),
        "all_exact_rows": len(all_exact),
        "strict_metrics": exact_metrics(strict_exact),
        "all_metrics": exact_metrics(all_exact),
        "strict_city_metrics": city_metric_map(metric_rows, scope="strict"),
        "all_city_metrics": city_metric_map(metric_rows, scope="all_resolved"),
        "top_upper_neighbor_traps": traps[:10],
        "top_model_over_truth_after_peak": over_after_peak[:10],
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build exact-bucket reliability diagnostics.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    result = run_exact_bucket_reliability(
        input_path=args.input,
        report_path=args.report,
        csv_path=args.csv,
        json_path=args.json,
    )
    print(
        "exact_bucket_reliability "
        f"status={result['status']} strict={result['strict_exact_rows']} "
        f"all={result['all_exact_rows']} report={result['report_path']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
