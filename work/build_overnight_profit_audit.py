#!/usr/bin/env python3
"""Build a conservative overnight source, strategy, and PnL audit."""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", errors="replace", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    try:
        handle = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def lead_bin(value: Any) -> str:
    hours = fnum(value)
    if hours is None:
        return "unknown"
    if hours <= 24:
        return "0-24h"
    if hours <= 48:
        return "25-48h"
    return "49-72h"


def metric_row(model: str, band: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [float(row["forecast_c"]) - float(row["truth_c"]) for row in rows]
    exact = [round(float(row["forecast_c"])) == round(float(row["truth_c"])) for row in rows]
    independent = len({(row["station"], row["date"]) for row in rows})
    market_days = len({row["date"] for row in rows})
    return {
        "model": model,
        "lead_bin": band,
        "samples": len(rows),
        "independent_city_days": independent,
        "independent_market_days": market_days,
        "bias_c": round(statistics.mean(errors), 4) if errors else None,
        "mae_c": round(statistics.mean(abs(value) for value in errors), 4) if errors else None,
        "rmse_c": round(math.sqrt(statistics.mean(value * value for value in errors)), 4) if errors else None,
        "rounded_exact_rate": round(statistics.mean(exact), 4) if exact else None,
        "evidence": "preliminary" if independent < 20 or market_days < 5 else "directional",
    }


def model_samples(out: Path) -> list[dict[str, Any]]:
    samples = []
    calibration = read_json(out / "exact_bucket_calibration.json")
    for row in calibration.get("samples", []):
        if not isinstance(row, dict):
            continue
        forecast, truth = fnum(row.get("forecast_c")), fnum(row.get("truth_c"))
        if forecast is None or truth is None:
            continue
        samples.append({
            "model": str(row.get("model")), "station": str(row.get("station")),
            "date": str(row.get("date")), "lead_bin": str(row.get("lead_bin") or lead_bin(row.get("lead_hours"))),
            "forecast_c": forecast, "truth_c": truth,
        })
    for row in read_jsonl(out / "herbie_bias_observations.jsonl") or []:
        forecast, truth = fnum(row.get("forecast_tmax_c")), fnum(row.get("truth_c"))
        if forecast is None or truth is None:
            continue
        samples.append({
            "model": "herbie_gefs", "station": str(row.get("station")), "date": str(row.get("date")),
            "lead_bin": str(row.get("lead_band") or "unknown"), "forecast_c": forecast, "truth_c": truth,
        })
    return samples


def aggregate_models(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in samples:
        groups[(row["model"], row["lead_bin"])].append(row)
        groups[(row["model"], "ALL")].append(row)
    return [metric_row(model, band, rows) for (model, band), rows in sorted(groups.items())]


def head_to_head(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in samples:
        grouped[(row["model"], row["station"], row["date"], row["lead_bin"])].append(row)
    median_error = {
        key: statistics.median(float(row["forecast_c"]) - float(row["truth_c"]) for row in rows)
        for key, rows in grouped.items()
    }
    models = sorted({row["model"] for row in samples})
    result = []
    for index, left in enumerate(models):
        for right in models[index + 1:]:
            common = sorted({key[1:] for key in median_error if key[0] == left} & {key[1:] for key in median_error if key[0] == right})
            if not common:
                continue
            left_errors = [abs(median_error[(left, *key)]) for key in common]
            right_errors = [abs(median_error[(right, *key)]) for key in common]
            result.append({
                "left": left, "right": right, "common_station_date_leads": len(common),
                "left_mae_c": round(statistics.mean(left_errors), 4),
                "right_mae_c": round(statistics.mean(right_errors), 4),
                "left_wins": sum(a < b for a, b in zip(left_errors, right_errors)),
                "right_wins": sum(b < a for a, b in zip(left_errors, right_errors)),
                "ties": sum(a == b for a, b in zip(left_errors, right_errors)),
                "decision": "insufficient_common_sample" if len(common) < 20 else "usable",
            })
    return result


def evidence_index(out: Path) -> dict[str, dict[str, str]]:
    return {row.get("alert_key", ""): row for row in read_csv(out / "weather_strategy_evidence_trades.csv")}


def strategy_cohort(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    pnls = [float(row["pnl_usd"]) for row in rows]
    return {
        "cohort": name, "resolved": len(rows), "wins": sum(value > 0 for value in pnls),
        "losses": sum(value < 0 for value in pnls), "pnl_usd": round(sum(pnls), 6),
        "mean_pnl_usd": round(statistics.mean(pnls), 6) if pnls else None,
        "status": "reject" if len(rows) >= 5 and sum(pnls) < 0 else ("research" if len(rows) < 20 else "candidate"),
    }


def resolved_strategy_rows(out: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    reconciliation = read_json(out / "weather_telegram_portfolio_reconciliation.json")
    evidence = evidence_index(out)
    rows = []
    for row in reconciliation.get("rows", []):
        if not isinstance(row, dict) or fnum(row.get("pnl_usd")) is None:
            continue
        if not str(row.get("result") or "").startswith(("realized_", "settlement_")):
            continue
        extra = evidence.get(str(row.get("alert_key") or ""), {})
        rows.append({**row, "entry_price_band": extra.get("entry_price_band", "missing"),
                     "strategy_mode": extra.get("strategy_mode", "missing"),
                     "strategy_family": extra.get("strategy_family", "missing"),
                     "herbie_status": extra.get("herbie_status", "missing")})
    summary = reconciliation.get("summary") if isinstance(reconciliation.get("summary"), dict) else {}
    return rows, summary


def strategy_metrics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = [strategy_cohort("all_executable_resolved", rows)]
    for field in ("side", "entry_price_band", "strategy_mode", "strategy_family", "herbie_status", "market_date"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            groups[str(row.get(field) or "missing")].append(row)
        result.extend(strategy_cohort(f"{field}={name}", values) for name, values in sorted(groups.items()))
    return result


def arbiter_metrics(out: Path) -> dict[str, Any]:
    causal = []
    replay = []
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        payload = read_json(path)
        for row in payload.get("rows", []):
            if not isinstance(row, dict):
                continue
            (causal if row.get("shadow_permission") == "SHADOW_PAPER_ONLY" else replay).append(row)
    modes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in causal:
        modes[str(row.get("mode"))].append(row)
    return {
        "causal_signals": len(causal), "replay_only_signals": len(replay),
        "causal_realized_pnl_usd": round(sum(fnum(row.get("paper_realized_pnl_usd")) or 0 for row in causal), 6),
        "causal_tp_closed": sum(row.get("status") == "paper_tp_closed" for row in causal),
        "modes": [
            {"mode": mode, "signals": len(values), "tp_closed": sum(row.get("status") == "paper_tp_closed" for row in values),
             "realized_pnl_usd": round(sum(fnum(row.get("paper_realized_pnl_usd")) or 0 for row in values), 6),
             "status": "hypothesis_needs_independent_days" if len(values) < 10 else "review"}
            for mode, values in sorted(modes.items())
        ],
    }


def source_lag_metrics(out: Path) -> dict[str, Any]:
    state = read_json(out / "source_lag_causal_state.json")
    cases = list(state.get("cases", {}).values()) if isinstance(state.get("cases"), dict) else []
    closed = [row for row in cases if row.get("status") == "closed_tp_25_depth_proven"]
    return {
        "strategy_family": "source_lag_receiver", "cases": len(cases),
        "open": sum(row.get("status") == "open" for row in cases),
        "closed_tp_25_depth_proven": len(closed),
        "realized_pnl_usd": round(sum(fnum(row.get("realized_pnl_usd")) or 0 for row in closed), 6),
        "decision_allowed": len(closed) >= 20,
        "rule": "Official maximum must already exceed and invalidate the market receiver; entry and TP require executable depth.",
    }


def source_alignment(out: Path, date: str) -> dict[str, Any]:
    alignment = read_csv(out / f"settlement_source_alignment_audit_{date}.csv")
    wu = read_csv(out / f"weather_wu_system_audit_{date}.csv")
    return {
        "date": date, "cities": len(alignment),
        "alignment_statuses": dict(Counter(row.get("alignment_status") or "unknown" for row in alignment)),
        "alignment_severity": dict(Counter(row.get("severity") or "unknown" for row in alignment)),
        "official_providers": dict(Counter(row.get("official_provider") or "unknown" for row in alignment)),
        "wu_rows": len(wu), "wu_risks": dict(Counter(row.get("risk") or "unknown" for row in wu)),
        "critical_station_mismatches": sum(row.get("severity") == "critical" or row.get("station_match") == "no" for row in alignment),
        "note": "Observation providers are ranked by settlement alignment and conflicts, not forecast MAE.",
    }


def build(out: Path, date: str) -> dict[str, Any]:
    samples = model_samples(out)
    resolved, reconciliation_summary = resolved_strategy_rows(out)
    strategies = strategy_metrics(resolved)
    model_metrics = aggregate_models(samples)
    arbiter = arbiter_metrics(out)
    broad = next((row for row in strategies if row["cohort"] == "all_executable_resolved"), {})
    return {
        "schema_version": "overnight_profit_audit_v1", "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date, "safety": "research and shadow/paper only; no live, risk, orders, or Telegram changes",
        "forecast_sources": {"metrics": model_metrics, "head_to_head": head_to_head(samples),
                             "decision": "Do not appoint a universal winner before 20 common independent city-day/lead cases."},
        "observation_sources": source_alignment(out, date),
        "broad_portfolio": reconciliation_summary,
        "strategy_cohorts": strategies,
        "arbiter": arbiter,
        "source_lag": source_lag_metrics(out),
        "decision": {
            "broad_strategy": "reject" if (fnum(broad.get("pnl_usd")) or 0) < 0 else "review",
            "early_entry_lane": "Primary shadow lane: 10-25c exact YES with fresh intraday fact and executable depth. Sub-10c is high-conviction research only. Adjacent exclusion pairs remain a separate <=60c combined-cost lane. Exit on first fully executable TP.",
            "model_policy": "IFS baseline; Herbie early ensemble vote; AIFS independent confirmation. A model may abstain and must not be a universal veto.",
            "next_profit_milestone": "10-20 new causal signals across at least 5 independent market days, with entry and exit depth plus fees.",
        },
    }


def write(payload: dict[str, Any], out: Path) -> None:
    (out / "OVERNIGHT_PROFIT_AUDIT.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    broad = payload["broad_portfolio"]
    lines = [
        "# Overnight Profit Audit", "", f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- safety: `{payload['safety']}`", "", "## Money Reality", "",
        f"- signals: `{broad.get('signals', 0)}`", f"- executable entries: `{broad.get('executable_entries', 0)}`",
        f"- realized wins/losses: `{broad.get('realized_wins', 0)}/{broad.get('realized_losses', 0)}`",
        f"- realized PnL after fees: `${broad.get('realized_pnl_usd', 0)}`", "", "## Forecast Sources", "",
        "| Model | Lead | N | City-days | Days | MAE C | Bias C | Rounded exact | Evidence |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload["forecast_sources"]["metrics"]:
        lines.append(f"| {row['model']} | {row['lead_bin']} | {row['samples']} | {row['independent_city_days']} | {row['independent_market_days']} | {row['mae_c']} | {row['bias_c']} | {row['rounded_exact_rate']} | `{row['evidence']}` |")
    lines += ["", "## Strategy Cohorts", "", "| Cohort | Resolved | W/L | PnL USD | Status |", "|---|---:|---:|---:|---|"]
    for row in payload["strategy_cohorts"]:
        lines.append(f"| {row['cohort']} | {row['resolved']} | {row['wins']}/{row['losses']} | {row['pnl_usd']} | `{row['status']}` |")
    arbiter = payload["arbiter"]
    lines += ["", "## Unified Arbiter", "", f"- causal signals: `{arbiter['causal_signals']}`",
              f"- replay-only signals: `{arbiter['replay_only_signals']}`",
              f"- causal realized paper PnL: `${arbiter['causal_realized_pnl_usd']}`", "", "## Decision", "",
              f"- broad strategy: `{payload['decision']['broad_strategy']}`",
              f"- early lane: {payload['decision']['early_entry_lane']}",
              f"- model policy: {payload['decision']['model_policy']}",
              f"- milestone: {payload['decision']['next_profit_milestone']}", ""]
    source_lag = payload["source_lag"]
    lines[lines.index("## Decision"):lines.index("## Decision")] = [
        "## Causal Source Lag", "",
        f"- cases/open/depth-proven closes: `{source_lag['cases']}/{source_lag['open']}/{source_lag['closed_tp_25_depth_proven']}`",
        f"- realized PnL on $1 entries: `${source_lag['realized_pnl_usd']}`",
        f"- decision allowed: `{source_lag['decision_allowed']}`", "",
    ]
    (out / "OVERNIGHT_PROFIT_AUDIT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    args = parser.parse_args()
    payload = build(args.outputs, args.date)
    write(payload, args.outputs)
    print(json.dumps({"broad_pnl_usd": payload["broad_portfolio"].get("realized_pnl_usd"),
                      "arbiter_causal": payload["arbiter"]["causal_signals"],
                      "arbiter_pnl_usd": payload["arbiter"]["causal_realized_pnl_usd"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
