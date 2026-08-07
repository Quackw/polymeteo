#!/usr/bin/env python3
"""Audit next-degree Telegram signals with only evidence known at send time.

The layer is deliberately shadow-only.  It separates ordinary model-supported
next-degree ideas from rare trajectory overrides without changing Telegram,
orders, risk, or live-trading controls.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
RECONCILIATION_JSON = OUT / "weather_telegram_portfolio_reconciliation.json"
SIGNAL_PROOF_JSONL = OUT / "weather_telegram_signal_proof.jsonl"
BOOK_DIR = OUT / "temperature_ladder_books"
REPORT_JSON = OUT / "next_degree_remaining_gain_shadow.json"
REPORT_CSV = OUT / "next_degree_remaining_gain_shadow.csv"
REPORT_MD = OUT / "next_degree_remaining_gain_shadow.md"

MAX_BOOK_LAG_SEC = 300
FUTURE_TOLERANCE_SEC = 1
ADMIT_SCORE = 3.0
REVIEW_SCORE = 0.5


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def target_c(bucket: Any) -> float | None:
    """Convert exact market bucket to Celsius; US exact buckets are Fahrenheit."""
    value = fnum(bucket)
    if value is None:
        return None
    return (value - 32.0) * 5.0 / 9.0 if value > 55 else value


def load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def load_signal_proofs(path: Path) -> dict[str, dict[str, Any]]:
    proofs: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return proofs
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("event") != "telegram_sent":
                continue
            key = str(row.get("alert_key") or "")
            captured = parse_time(row.get("captured_at_utc"))
            previous = proofs.get(key)
            if not key or captured is None:
                continue
            if previous is None or captured >= (parse_time(previous.get("captured_at_utc")) or captured):
                proofs[key] = row
    return proofs


def token_from_line(line: str) -> str:
    marker = '"token_id": "'
    start = line.find(marker)
    if start < 0:
        return ""
    start += len(marker)
    end = line.find('"', start)
    return "" if end < 0 else line[start:end]


def attach_pre_signal_books(
    cases: list[dict[str, Any]],
    paths: Iterable[Path],
    tail_bytes: int = 0,
) -> None:
    """Attach the closest book at or before send time; never use later weather facts."""
    by_token: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in cases:
        if case.get("token_id") and case.get("sent_time") is not None:
            by_token[str(case["token_id"])].append(case)

    for path in paths:
        if not path.exists():
            continue
        with path.open("rb") as handle:
            if tail_bytes > 0 and path.stat().st_size > tail_bytes:
                handle.seek(path.stat().st_size - tail_bytes)
                handle.readline()
            for raw_line in handle:
                line = raw_line.decode("utf-8", errors="replace")
                candidates = by_token.get(token_from_line(line))
                if not candidates:
                    continue
                try:
                    book = json.loads(line)
                except json.JSONDecodeError:
                    continue
                captured = parse_time(book.get("captured_at_utc"))
                if captured is None:
                    continue
                for case in candidates:
                    lag = (case["sent_time"] - captured).total_seconds()
                    if lag < -FUTURE_TOLERANCE_SEC or lag > MAX_BOOK_LAG_SEC:
                        continue
                    existing_weather = weather_snapshot(case)
                    new_weather = book.get("weather_facts") if isinstance(book.get("weather_facts"), dict) else {}
                    better_lag = case.get("book_lag_sec") is None or abs(lag) < abs(case["book_lag_sec"])
                    richer_same_snapshot = (
                        case.get("book_lag_sec") is not None
                        and abs(lag) <= abs(case["book_lag_sec"]) + FUTURE_TOLERANCE_SEC
                        and len(new_weather) > len(existing_weather)
                    )
                    if better_lag or richer_same_snapshot:
                        case["book_lag_sec"] = lag
                        case["book_snapshot"] = book


def attach_prior_book_cache(cases: list[dict[str, Any]], prior_path: Path | None) -> None:
    if prior_path is None:
        return
    prior = load_json(prior_path)
    cached = {
        str(row.get("alert_key") or ""): row
        for row in prior.get("rows") or []
        if isinstance(row, dict) and row.get("pre_signal_book_found") is True
    }
    for case in cases:
        row = cached.get(str(case.get("alert_key") or ""))
        if row is None:
            continue
        weather = row.get("pre_signal_weather")
        if not isinstance(weather, dict):
            weather = {
                "observed_max_c": row.get("observed_max_c"),
                "remaining_gain_c": row.get("remaining_gain_c"),
                "temperature_phase": row.get("temperature_phase"),
                "source": row.get("weather_snapshot_source"),
            }
            weather = {key: value for key, value in weather.items() if value is not None}
        case["book_lag_sec"] = fnum(row.get("pre_signal_book_lag_sec"))
        case["book_snapshot"] = {
            "captured_at_utc": row.get("pre_signal_book_captured_at_utc"),
            "weather_facts": weather,
            "cache_source": "prior_shadow_report",
        }


def model_margin(proof: dict[str, Any], model: str, target: float | None) -> float | None:
    if target is None:
        return None
    available = proof.get(f"{model}_available") is True
    full_day = proof.get(f"{model}_full_day_coverage") is True
    forecast = fnum(proof.get(f"{model}_forecast_tmax_c"))
    return forecast - target if available and full_day and forecast is not None else None


def herbie_is_fresh(proof: dict[str, Any]) -> bool:
    status = str(proof.get("herbie_status") or "")
    age = fnum(proof.get("herbie_age_hours"))
    return status not in {"", "missing", "stale"} and (age is None or age <= 6.0)


def weather_snapshot(case: dict[str, Any]) -> dict[str, Any]:
    book = case.get("book_snapshot")
    if not isinstance(book, dict):
        return {}
    weather = book.get("weather_facts")
    return weather if isinstance(weather, dict) else {}


def score_case(case: dict[str, Any]) -> dict[str, Any]:
    row = case["reconciliation"]
    proof = case.get("proof") or {}
    side = str(row.get("side") or "")
    entry = fnum(row.get("entry_price"))
    target = target_c(row.get("bucket"))
    reasons: list[str] = []

    if side != "BUY YES":
        return {
            "decision": "SHADOW_BLOCK",
            "lane": "not_next_degree_yes",
            "score": None,
            "reasons": ["next_degree_layer_is_yes_only"],
            "target_c": target,
        }
    if row.get("executable_entry") is False:
        return {
            "decision": "SHADOW_BLOCK",
            "lane": "entry_not_executable",
            "score": None,
            "reasons": ["signal_entry_not_executable"],
            "target_c": target,
        }
    if entry is None or target is None:
        return {
            "decision": "SHADOW_BLOCK",
            "lane": "invalid_signal",
            "score": None,
            "reasons": ["entry_or_exact_bucket_missing"],
            "target_c": target,
        }

    score = 0.0
    if entry < 0.02:
        score -= 2.0
        reasons.append("entry_below_2c_unproven")
    elif 0.10 <= entry <= 0.20:
        score += 1.0
        reasons.append("entry_10_20c_evidence_band")
    elif 0.05 <= entry < 0.10:
        score += 0.5
        reasons.append("entry_5_10c")
    elif entry > 0.20:
        score -= 1.0
        reasons.append("entry_above_20c")

    ifs_margin = model_margin(proof, "ifs", target)
    if ifs_margin is None:
        score -= 2.0
        reasons.append("ifs_missing_or_incomplete")
    else:
        score += 1.0
        if ifs_margin >= 0:
            score += 2.0
            reasons.append("ifs_reaches_target")
        elif ifs_margin >= -1.0:
            score += 1.0
            reasons.append("ifs_within_1c")
        elif ifs_margin < -2.0:
            score -= 2.0
            reasons.append("ifs_more_than_2c_below")

    aifs_margin = model_margin(proof, "aifs", target)
    if aifs_margin is None:
        score -= 1.0
        reasons.append("aifs_missing_or_incomplete")
    else:
        score += 0.5
        if aifs_margin >= 0:
            score += 1.5
            reasons.append("aifs_reaches_target")
        elif aifs_margin >= -1.0:
            score += 0.75
            reasons.append("aifs_within_1c")
        elif aifs_margin < -2.0:
            score -= 1.5
            reasons.append("aifs_more_than_2c_below")

    alignment = str(proof.get("weather_alignment") or "unknown")
    if alignment == "strong":
        score += 1.0
        reasons.append("weather_alignment_strong")
    elif alignment == "aligned":
        score += 0.5
        reasons.append("weather_alignment_aligned")
    elif alignment == "unknown":
        score -= 0.5
        reasons.append("weather_alignment_unknown")

    fact_age = fnum(proof.get("fact_age_min"))
    if fact_age is not None and fact_age <= 10.0:
        score += 0.5
        reasons.append("fact_fresh_10m")
    elif fact_age is None or fact_age > 15.0:
        score -= 1.5
        reasons.append("fact_missing_or_older_15m")

    herbie_status = str(proof.get("herbie_status") or "")
    if herbie_is_fresh(proof):
        if herbie_status == "supports":
            score += 1.5
            reasons.append("fresh_herbie_supports")
        elif herbie_status == "against":
            score -= 1.0
            reasons.append("fresh_herbie_against")
    elif herbie_status == "stale":
        score -= 0.25
        reasons.append("stale_herbie_not_confirmation")

    core = str(proof.get("weather_core") or "")
    if core == "peak_locked":
        score -= 2.0
        reasons.append("peak_locked")
    elif core == "stalling_avoid_upper":
        score -= 0.25
        reasons.append("stalling_warning")

    weather = weather_snapshot(case)
    observed_max = fnum(weather.get("observed_max_c"))
    remaining_gain = fnum(weather.get("remaining_gain_c"))
    target_gap = target - observed_max if observed_max is not None else None
    phase = str(weather.get("temperature_phase") or "").lower()
    day_state = str(weather.get("day_state") or "").lower()
    trajectory_adverse = False
    if weather:
        reasons.append("pre_signal_weather_snapshot_available")
        if weather.get("fresh") is False or weather.get("date_aligned") is False:
            score -= 1.0
            reasons.append("weather_snapshot_not_fresh_or_aligned")
        if target_gap is not None:
            if 0.2 <= target_gap <= 1.4:
                score += 0.5
                reasons.append("target_is_next_degree")
            elif target_gap > 1.5:
                score -= 1.5
                reasons.append("target_more_than_1_5c_away")
        if remaining_gain is not None and target_gap is not None and target_gap > 0.3:
            if remaining_gain >= max(0.35, target_gap - 0.25):
                score += 1.5
                reasons.append("remaining_gain_reaches_target")
            elif remaining_gain < 0.2:
                score -= 2.0
                trajectory_adverse = True
                reasons.append("remaining_gain_too_small")
        if phase in {"heating", "rising", "morning_build", "active_heating"}:
            score += 0.75
            reasons.append("temperature_still_rising")
        if phase in {"past_peak", "cooling", "falling"} or day_state == "peak_locked":
            score -= 2.0
            trajectory_adverse = True
            reasons.append("trajectory_past_peak")
    else:
        reasons.append("historical_remaining_gain_unavailable")

    trajectory_override = (
        0.02 <= entry <= 0.05
        and ifs_margin is not None
        and aifs_margin is not None
        and ifs_margin <= -2.0
        and aifs_margin <= -2.0
        and alignment == "strong"
        and fact_age is not None
        and fact_age <= 12.0
        and core != "peak_locked"
    )
    herbie_rescue = (
        herbie_is_fresh(proof)
        and herbie_status == "supports"
        and any(margin is not None and margin < -1.5 for margin in (ifs_margin, aifs_margin))
        and alignment in {"strong", "aligned"}
        and fact_age is not None
        and fact_age <= 10.0
    )

    if trajectory_override:
        decision = "SHADOW_REVIEW"
        lane = "trajectory_override_needs_remaining_gain"
        reasons.append("rare_trajectory_override_preserved_for_review")
    elif herbie_rescue:
        decision = "SHADOW_REVIEW"
        lane = "fresh_herbie_rescue"
        reasons.append("herbie_rescue_cannot_auto_admit_against_main_models")
    elif score >= ADMIT_SCORE and not trajectory_adverse:
        decision = "SHADOW_ADMIT"
        lane = "model_supported_next_degree"
    elif score >= REVIEW_SCORE:
        decision = "SHADOW_REVIEW"
        lane = "mixed_evidence_review"
    else:
        decision = "SHADOW_BLOCK"
        lane = "insufficient_next_degree_evidence"

    return {
        "decision": decision,
        "lane": lane,
        "score": round(score, 3),
        "reasons": reasons,
        "target_c": round(target, 4),
        "ifs_margin_c": None if ifs_margin is None else round(ifs_margin, 4),
        "aifs_margin_c": None if aifs_margin is None else round(aifs_margin, 4),
        "observed_max_c": observed_max,
        "target_gap_c": None if target_gap is None else round(target_gap, 4),
        "remaining_gain_c": remaining_gain,
        "temperature_phase": weather.get("temperature_phase"),
        "weather_snapshot_source": weather.get("source"),
        "trajectory_override": trajectory_override,
        "fresh_herbie_rescue": herbie_rescue,
    }


def is_resolved(row: dict[str, Any]) -> bool:
    result = str(row.get("result") or "")
    return row.get("pnl_usd") is not None and result.startswith(("realized_", "settlement_"))


def source_from_proof(proof: dict[str, Any]) -> dict[str, Any]:
    fill = proof.get("signal_book_simulated_fill")
    fill = fill if isinstance(fill, dict) else {}
    return {
        "alert_key": proof.get("alert_key"),
        "city": proof.get("city"),
        "station": proof.get("station"),
        "market_date": proof.get("market_date"),
        "sent_at_utc": proof.get("captured_at_utc"),
        "side": proof.get("side"),
        "bucket": proof.get("bucket"),
        "entry_price": fnum(fill.get("avg_price")) or fnum(proof.get("signal_book_best_ask")),
        "entry_cost_usd": fnum(fill.get("filled_usd")),
        "entry_shares": fnum(fill.get("shares")),
        "executable_entry": fill.get("fully_filled") is True and (fnum(fill.get("shares")) or 0) >= 5.0,
        "result": "open_unresolved",
        "pnl_usd": None,
        "token_id": proof.get("token_id"),
    }


def build_report(
    reconciliation_path: Path,
    proof_path: Path,
    book_paths: Iterable[Path] = (),
    prior_report_path: Path | None = None,
    book_tail_bytes: int = 0,
) -> dict[str, Any]:
    reconciliation = load_json(reconciliation_path)
    proofs = load_signal_proofs(proof_path)
    reconciliation_rows = {
        str(row.get("alert_key") or ""): row
        for row in reconciliation.get("rows") or []
        if isinstance(row, dict) and row.get("alert_key")
    }
    cases: list[dict[str, Any]] = []
    for key, proof in proofs.items():
        row = reconciliation_rows.get(key) or source_from_proof(proof)
        cases.append(
            {
                "alert_key": key,
                "token_id": str(row.get("token_id") or ""),
                "sent_time": parse_time(row.get("sent_at_utc")),
                "reconciliation": row,
                "proof": proof,
                "reconciliation_found": key in reconciliation_rows,
                "book_lag_sec": None,
                "book_snapshot": None,
            }
        )
    for key, row in reconciliation_rows.items():
        if key in proofs or not is_resolved(row):
            continue
        cases.append(
            {
                "alert_key": key,
                "token_id": str(row.get("token_id") or ""),
                "sent_time": parse_time(row.get("sent_at_utc")),
                "reconciliation": row,
                "proof": {},
                "reconciliation_found": True,
                "book_lag_sec": None,
                "book_snapshot": None,
            }
        )
    attach_prior_book_cache(cases, prior_report_path)
    attach_pre_signal_books(cases, book_paths, tail_bytes=book_tail_bytes)

    rows: list[dict[str, Any]] = []
    for case in cases:
        source = case["reconciliation"]
        scored = score_case(case)
        pnl = fnum(source.get("pnl_usd"))
        outcome_known = is_resolved(source)
        weather = weather_snapshot(case)
        rows.append(
            {
                "alert_key": case["alert_key"],
                "city": source.get("city"),
                "station": source.get("station"),
                "market_date": source.get("market_date"),
                "sent_at_utc": source.get("sent_at_utc"),
                "side": source.get("side"),
                "bucket": source.get("bucket"),
                "entry_price": source.get("entry_price"),
                "executable_entry": source.get("executable_entry"),
                "result": source.get("result"),
                "pnl_usd": pnl,
                "outcome_known": outcome_known,
                "is_win": pnl > 0 if outcome_known and pnl is not None else None,
                "proof_found": bool(case.get("proof")),
                "reconciliation_found": case.get("reconciliation_found"),
                "pre_signal_book_found": case.get("book_snapshot") is not None,
                "pre_signal_book_lag_sec": case.get("book_lag_sec"),
                "pre_signal_book_captured_at_utc": (
                    case.get("book_snapshot") or {}
                ).get("captured_at_utc"),
                "pre_signal_weather_found": bool(weather),
                "remaining_gain_found": fnum(weather.get("remaining_gain_c")) is not None,
                "pre_signal_weather": weather,
                **scored,
            }
        )

    resolved_rows = [row for row in rows if row["outcome_known"]]
    decisions: dict[str, dict[str, Any]] = {}
    decisions_all: dict[str, dict[str, Any]] = {}
    for decision in ("SHADOW_ADMIT", "SHADOW_REVIEW", "SHADOW_BLOCK"):
        selected = [row for row in resolved_rows if row["decision"] == decision]
        decisions[decision] = {
            "cases": len(selected),
            "wins": sum(row["is_win"] is True for row in selected),
            "losses": sum(row["is_win"] is False for row in selected),
            "pnl_usd": round(sum(fnum(row["pnl_usd"]) or 0 for row in selected), 6),
        }
        all_selected = [row for row in rows if row["decision"] == decision]
        decisions_all[decision] = {
            "cases": len(all_selected),
            "resolved": sum(row["outcome_known"] for row in all_selected),
            "unresolved": sum(not row["outcome_known"] for row in all_selected),
        }
    wins = [row for row in resolved_rows if row["is_win"]]
    losses = [row for row in resolved_rows if row["is_win"] is False]
    nonblocked = [row for row in resolved_rows if row["decision"] != "SHADOW_BLOCK"]
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "signals_scored": len(rows),
        "resolved_cases": len(resolved_rows),
        "open_or_unresolved_scored": len(rows) - len(resolved_rows),
        "latest_signal_at_utc": max((str(row.get("sent_at_utc") or "") for row in rows), default=""),
        "baseline_wins": len(wins),
        "baseline_losses": len(losses),
        "baseline_pnl_usd": round(sum(fnum(row["pnl_usd"]) or 0 for row in resolved_rows), 6),
        "signal_proofs_found": sum(row["proof_found"] for row in rows),
        "pre_signal_books_found": sum(row["pre_signal_book_found"] for row in rows),
        "pre_signal_weather_snapshots_found": sum(row["pre_signal_weather_found"] for row in rows),
        "remaining_gain_snapshots_found": sum(row["remaining_gain_found"] for row in rows),
        "blocked_losses": sum(row["is_win"] is False and row["decision"] == "SHADOW_BLOCK" for row in resolved_rows),
        "blocked_winners": sum(row["is_win"] is True and row["decision"] == "SHADOW_BLOCK" for row in resolved_rows),
        "nonblocked_winners_preserved": sum(row["is_win"] for row in nonblocked),
        "nonblocked_paper_pnl_usd": round(sum(fnum(row["pnl_usd"]) or 0 for row in nonblocked), 6),
        "decisions": decisions,
        "decisions_all": decisions_all,
        "policy": (
            "paper retrospective on immutable send-time evidence; review is not a trade; "
            "books must be at/before signal; stale Herbie cannot confirm; no Telegram/live changes"
        ),
        "caution": "same-sample diagnostic, not out-of-sample proof of profitability",
    }
    return {"summary": summary, "rows": rows}


def write_report(payload: dict[str, Any], json_path: Path, csv_path: Path, md_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    rows = payload.get("rows") or []
    csv_fields = list(rows[0].keys()) if rows else ["alert_key", "decision", "reasons"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    **row,
                    "reasons": ";".join(row.get("reasons") or []),
                    "pre_signal_weather": json.dumps(
                        row.get("pre_signal_weather") or {}, ensure_ascii=False, sort_keys=True
                    ),
                }
            )

    summary = payload["summary"]
    lines = [
        "# Next Degree / Remaining Gain Shadow",
        "",
        f"- resolved cases: `{summary['resolved_cases']}`",
        f"- all signals scored: `{summary['signals_scored']}`",
        f"- unresolved signals under observation: `{summary['open_or_unresolved_scored']}`",
        f"- baseline wins/losses: `{summary['baseline_wins']}/{summary['baseline_losses']}`",
        f"- blocked losses/winners: `{summary['blocked_losses']}/{summary['blocked_winners']}`",
        f"- nonblocked winners preserved: `{summary['nonblocked_winners_preserved']}/{summary['baseline_wins']}`",
        f"- nonblocked retrospective PnL: `{summary['nonblocked_paper_pnl_usd']}`",
        f"- remaining-gain snapshots found: `{summary['remaining_gain_snapshots_found']}`",
        "",
        "`SHADOW_REVIEW` is research, not permission to trade.",
        "",
        "| Decision | Cases | Wins | Losses | PnL |",
        "|---|---:|---:|---:|---:|",
    ]
    for decision, values in summary["decisions"].items():
        lines.append(
            f"| {decision} | {values['cases']} | {values['wins']} | {values['losses']} | {values['pnl_usd']} |"
        )
    lines.extend(
        [
            "",
            "| City | Date | Bucket | Entry | Result | Decision | Score | Lane | PnL |",
            "|---|---|---:|---:|---|---|---:|---|---:|",
        ]
    )
    for row in sorted(rows, key=lambda item: (str(item.get("market_date")), str(item.get("city")))):
        pnl_text = "" if row.get("pnl_usd") is None else round(float(row["pnl_usd"]), 6)
        lines.append(
            f"| {row.get('city')} | {row.get('market_date')} | {row.get('bucket')} | {row.get('entry_price')} | "
            f"{row.get('result')} | {row.get('decision')} | {row.get('score')} | {row.get('lane')} | "
            f"{pnl_text} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconciliation-json", type=Path, default=RECONCILIATION_JSON)
    parser.add_argument("--signal-proof-jsonl", type=Path, default=SIGNAL_PROOF_JSONL)
    parser.add_argument("--book", action="append", type=Path, default=[])
    parser.add_argument("--no-books", action="store_true")
    parser.add_argument("--recent-book-days", type=int, default=0)
    parser.add_argument("--book-tail-mb", type=int, default=0)
    parser.add_argument("--report-json", type=Path, default=REPORT_JSON)
    parser.add_argument("--report-csv", type=Path, default=REPORT_CSV)
    parser.add_argument("--report-md", type=Path, default=REPORT_MD)
    args = parser.parse_args()
    paths = [] if args.no_books else (args.book or sorted(BOOK_DIR.glob("books_*.jsonl")))
    if args.recent_book_days > 0:
        paths = paths[-args.recent_book_days :]
    payload = build_report(
        args.reconciliation_json,
        args.signal_proof_jsonl,
        paths,
        prior_report_path=args.report_json,
        book_tail_bytes=max(0, args.book_tail_mb) * 1024 * 1024,
    )
    write_report(payload, args.report_json, args.report_csv, args.report_md)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
