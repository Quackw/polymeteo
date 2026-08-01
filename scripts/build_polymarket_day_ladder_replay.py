#!/usr/bin/env python3
"""Build a read-only replay of temperature-ladder moves from captured books."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterable, Iterator


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
MIN_MOVE = 0.10
CHEAP_CEILING = 0.25
OFFICIAL_OUTCOME_STATUSES = {
    "market_confirmed",
    "official_settled",
    "resolved",
    "settled",
}


def fnum(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        return list(csv.DictReader(handle))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def load_official_token_settlements(path: Path) -> dict[str, float]:
    """Flatten resolved token outcomes for post-decision scoring only."""

    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    settlements: dict[str, float] = {}
    for event in payload.values() if isinstance(payload, dict) else []:
        if not isinstance(event, dict) or event.get("resolution_status") != "resolved":
            continue
        token_rows = event.get("token_settlements")
        if not isinstance(token_rows, dict):
            continue
        for token_id, value in token_rows.items():
            parsed = fnum(value)
            if parsed in {0.0, 1.0}:
                settlements[str(token_id)] = parsed
    return settlements


def read_ladder_for_market_date(
    out_dir: Path,
    date: str,
    *,
    book_dirs: Iterable[str] = (
        "temperature_ladder_books",
        "us_temperature_ladder_books",
    ),
    stations: set[str] | None = None,
) -> Iterator[dict[str, Any]]:
    market_date = datetime.fromisoformat(date).date()
    wanted = {station.upper() for station in stations or set()}
    station_markers = tuple(
        marker
        for station in wanted
        for marker in (f'"icao":"{station}"', f'"icao": "{station}"')
    )
    for directory in book_dirs:
        # A station's local market day can extend into the following UTC date
        # (Americas) or begin on the preceding UTC date (Asia-Pacific).  Read
        # the full three-file envelope, then retain only rows whose immutable
        # local_date matches the requested market day.
        for capture_date in (
            market_date - timedelta(days=1),
            market_date,
            market_date + timedelta(days=1),
        ):
            path = out_dir / directory / f"books_{capture_date.isoformat()}.jsonl"
            if not path.exists():
                continue
            with path.open(encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if station_markers and not any(
                        marker in line for marker in station_markers
                    ):
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    station = str(row.get("icao") or "").upper() if isinstance(row, dict) else ""
                    if (
                        isinstance(row, dict)
                        and str(row.get("local_date")) == date
                        and (not wanted or station in wanted)
                    ):
                        fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
                        yield {key: row.get(key) for key in ("captured_at_utc", "icao", "city", "local_date", "side", "bucket_label", "bucket_c", "token_id", "best_ask", "best_bid", "ask_depth_usd", "event_url")} | {"fill_1usd": {"fully_filled": fill.get("fully_filled"), "avg_price": fill.get("avg_price")}}


def normalize_bucket(value: Any) -> str:
    return str(value or "").strip().replace("°C", "").replace("°F", "")


def observation_from_execution(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("generated_at_utc") or "").strip()
    ask = fnum(row.get("best_ask"))
    if not token or not timestamp or ask is None:
        return None
    result = {
        "timestamp": timestamp,
        "station": str(row.get("station") or "").upper(),
        "city": row.get("city") or "",
        "date": row.get("date") or "",
        "side": str(row.get("side") or "").upper(),
        "bucket": normalize_bucket(row.get("bucket")),
        "token_id": token,
        "ask": ask,
        "bid": None,
        "can_fill_1usd": str(row.get("can_fill_1usd") or "").lower() == "yes",
        "depth_usd": fnum(row.get("book_depth_usd")),
        "event_url": row.get("event_url") or "",
        "source": "execution_snapshot",
    }
    return result


def observation_from_bottom(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("captured_at_utc") or "").strip()
    ask = fnum(row.get("avg_1")) or fnum(row.get("price"))
    if not token or not timestamp or ask is None:
        return None
    return {
        "timestamp": timestamp,
        "station": str(row.get("station") or "").upper(),
        "city": row.get("city") or "",
        "date": row.get("date") or "",
        "side": str(row.get("side") or "").upper(),
        "bucket": normalize_bucket(row.get("bucket")),
        "token_id": token,
        "ask": ask,
        "bid": None,
        "can_fill_1usd": bool(row.get("fill_1")),
        "depth_usd": None,
        "event_url": row.get("event_url") or "",
        "source": "bottom_entry_journal",
    }


def observation_from_ladder(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("captured_at_utc") or "").strip()
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    ask = fnum(fill.get("avg_price")) or fnum(row.get("best_ask"))
    if not token or not timestamp or ask is None:
        return None
    side = str(row.get("side") or "").upper()
    return {"timestamp": timestamp, "station": str(row.get("icao") or "").upper(), "city": row.get("city") or "", "date": row.get("local_date") or "", "side": f"BUY {side}", "bucket": normalize_bucket(row.get("bucket_label") or row.get("bucket_c")), "token_id": token, "ask": ask, "bid": fnum(row.get("best_bid")), "can_fill_1usd": bool(fill.get("fully_filled")), "depth_usd": fnum(row.get("ask_depth_usd")), "event_url": row.get("event_url") or "", "source": "temperature_ladder_books"}


def outcome_index(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("station") or "").upper(), str(row.get("date") or ""))
        current = index.setdefault(key, {
            "latest_observed_bucket": "",
            "official_final_bucket": "",
            "latest_observed_max_c": None,
            "statuses": [],
            "truth_status": "open_or_provisional",
        })
        bucket = normalize_bucket(row.get("latest_bucket"))
        if bucket:
            current["latest_observed_bucket"] = bucket
        maximum = fnum(row.get("latest_observed_max_c"))
        if maximum is not None:
            current["latest_observed_max_c"] = maximum
        status = str(row.get("outcome_status") or "").strip().lower()
        if status:
            current["statuses"].append(status)
        settlement_source = str(row.get("settlement_source") or "").strip()
        if bucket and (
            status in OFFICIAL_OUTCOME_STATUSES
            or (settlement_source and status not in {"provisional_win", "provisional_loss"})
        ):
            current["official_final_bucket"] = bucket
            current["truth_status"] = "official"
    return index


def classify(
    points: list[dict[str, Any]],
    final_bucket: str,
    *,
    latest_observed_bucket: str = "",
    truth_status: str = "open_or_provisional",
) -> dict[str, Any]:
    points = sorted(points, key=lambda row: row["timestamp"])
    executable = [row for row in points if row["can_fill_1usd"]]
    proof = executable or points
    first, last = proof[0], proof[-1]
    entry = first["ask"]
    latest = last["ask"]
    peak = max(row["ask"] for row in proof)
    move = peak - entry
    side = first["side"]
    bucket = first["bucket"]
    winner = bool(final_bucket and bucket == final_bucket and "YES" in side)
    false_middle = bool(final_bucket and bucket != final_bucket and "YES" in side and peak >= 0.40 and latest <= peak - MIN_MOVE)
    upper_early = bool("YES" in side and entry <= CHEAP_CEILING and move >= MIN_MOVE and (winner or not final_bucket))
    if upper_early:
        pattern = "UPPER_BUCKET_EARLY"
    elif false_middle:
        pattern = "FALSE_MIDDLE"
    elif entry >= 0.90:
        pattern = "TOO_LATE"
    elif move >= MIN_MOVE:
        pattern = "OBSERVED_MOVE"
    else:
        pattern = "NO_MATERIAL_MOVE"
    result = {
        "station": first["station"], "city": first["city"], "date": first["date"],
        "side": side, "bucket": bucket, "token_id": first["token_id"],
        "first_seen_utc": first["timestamp"], "last_seen_utc": last["timestamp"],
        "first_ask": round(entry, 6), "latest_ask": round(latest, 6), "peak_ask": round(peak, 6),
        "max_move": round(move, 6), "observations": len(points),
        "executable_observations": len(executable), "fill_proven": bool(executable),
        "proof_quality": "executable_ask_series" if len(executable) >= 2 else ("single_executable_ask" if executable else "indicative_quotes_only"),
        "final_bucket": final_bucket,
        "latest_observed_bucket": latest_observed_bucket,
        "outcome_truth_status": truth_status,
        "pattern": pattern,
        "paper_return_at_peak_pct": round((peak / entry - 1) * 100, 2) if entry > 0 and len(executable) >= 2 else None,
        "event_url": first["event_url"],
    }
    return result


def update_summary(
    summary: dict[str, Any] | None,
    point: dict[str, Any],
) -> dict[str, Any]:
    if summary is None:
        return {
            "first": point,
            "last": point,
            "peak_ask": point["ask"],
            "count": 1,
        }
    summary["count"] += 1
    if point["timestamp"] < summary["first"]["timestamp"]:
        summary["first"] = point
    if point["timestamp"] > summary["last"]["timestamp"]:
        summary["last"] = point
    summary["peak_ask"] = max(summary["peak_ask"], point["ask"])
    return summary


def classify_summaries(
    summaries: dict[str, Any],
    final_bucket: str,
    *,
    latest_observed_bucket: str = "",
    truth_status: str = "open_or_provisional",
    official_final_value: float | None = None,
) -> dict[str, Any]:
    proof = summaries.get("executable") or summaries["all"]
    first, last = proof["first"], proof["last"]
    entry, latest, peak = first["ask"], last["ask"], proof["peak_ask"]
    move = peak - entry
    side, bucket = first["side"], first["bucket"]
    winner = bool(final_bucket and bucket == final_bucket and "YES" in side)
    false_middle = bool(
        final_bucket
        and bucket != final_bucket
        and "YES" in side
        and peak >= 0.40
        and latest <= peak - MIN_MOVE
    )
    upper_early = bool(
        "YES" in side
        and entry <= CHEAP_CEILING
        and move >= MIN_MOVE
        and (winner or not final_bucket)
    )
    if upper_early:
        pattern = "UPPER_BUCKET_EARLY"
    elif false_middle:
        pattern = "FALSE_MIDDLE"
    elif entry >= 0.90:
        pattern = "TOO_LATE"
    elif move >= MIN_MOVE:
        pattern = "OBSERVED_MOVE"
    else:
        pattern = "NO_MATERIAL_MOVE"
    executable_count = (summaries.get("executable") or {}).get("count", 0)
    result = {
        "station": first["station"], "city": first["city"], "date": first["date"],
        "side": side, "bucket": bucket, "token_id": first["token_id"],
        "first_seen_utc": first["timestamp"], "last_seen_utc": last["timestamp"],
        "first_ask": round(entry, 6), "latest_ask": round(latest, 6),
        "peak_ask": round(peak, 6), "max_move": round(move, 6),
        "observations": summaries["all"]["count"],
        "executable_observations": executable_count,
        "fill_proven": executable_count > 0,
        "proof_quality": (
            "executable_ask_series" if executable_count >= 2
            else "single_executable_ask" if executable_count
            else "indicative_quotes_only"
        ),
        "final_bucket": final_bucket,
        "latest_observed_bucket": latest_observed_bucket,
        "outcome_truth_status": truth_status,
        "pattern": pattern,
        "paper_return_at_peak_pct": (
            round((peak / entry - 1) * 100, 2)
            if entry > 0 and executable_count >= 2 else None
        ),
        "event_url": first["event_url"],
    }
    if official_final_value is not None:
        result["official_final_value_per_share"] = official_final_value
    return result


def build(date: str, execution: Iterable[dict[str, Any]], bottom: Iterable[dict[str, Any]], outcomes: list[dict[str, Any]], ladder: Iterable[dict[str, Any]] | None = None, *, stations: set[str] | None = None, official_token_settlements: dict[str, float] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    # Exact duplicates are normally adjacent inside each capture source. Keep
    # only the last fingerprint per token/source instead of retaining hundreds
    # of thousands of fingerprints for multi-GiB book files.
    last_fingerprint: dict[tuple[str, str], tuple[Any, ...]] = {}
    observation_count = 0

    def add(item: dict[str, Any] | None) -> None:
        nonlocal observation_count
        if not item or item["date"] != date:
            return
        if stations and str(item.get("station") or "").upper() not in stations:
            return
        fingerprint = (
            item["timestamp"], item["token_id"], item["ask"], item["source"]
        )
        fingerprint_key = (item["token_id"], item["source"])
        if last_fingerprint.get(fingerprint_key) == fingerprint:
            return
        last_fingerprint[fingerprint_key] = fingerprint
        key = (item["station"], item["date"], item["token_id"])
        summaries = grouped.setdefault(key, {"all": None, "executable": None})
        summaries["all"] = update_summary(summaries["all"], item)
        if item["can_fill_1usd"]:
            summaries["executable"] = update_summary(
                summaries["executable"], item
            )
        observation_count += 1

    for row in execution:
        add(observation_from_execution(row))
    for row in bottom:
        add(observation_from_bottom(row))
    for row in ladder or []:
        add(observation_from_ladder(row))
    # The actual traded token is the identity. Synthetic bucket labels never create extra trades.
    outcomes_by_city = outcome_index(outcomes)
    official_token_settlements = official_token_settlements or {}
    official_winning_buckets: dict[tuple[str, str], str] = {}
    for key, summaries in grouped.items():
        first = summaries["all"]["first"]
        if (
            official_token_settlements.get(key[2]) == 1.0
            and "YES" in str(first.get("side") or "").upper()
        ):
            official_winning_buckets[(key[0], key[1])] = str(first["bucket"])
    rows = []
    for key, summaries in grouped.items():
        outcome = outcomes_by_city.get((key[0], key[1]), {})
        official_value = official_token_settlements.get(key[2])
        cache_official = official_value in {0.0, 1.0}
        rows.append(classify_summaries(
            summaries,
            official_winning_buckets.get((key[0], key[1]))
            or outcome.get("official_final_bucket", ""),
            latest_observed_bucket=outcome.get("latest_observed_bucket", ""),
            truth_status=(
                "official_token_settlement"
                if cache_official
                else outcome.get("truth_status", "open_or_provisional")
            ),
            official_final_value=official_value if cache_official else None,
        ))
    rows.sort(key=lambda row: (row["pattern"] not in {"UPPER_BUCKET_EARLY", "FALSE_MIDDLE"}, -row["max_move"], row["station"], row["bucket"]))
    cities = sorted({row["station"] for row in rows})
    summary = {
        "schema_version": "polymarket_day_ladder_replay_v1", "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date, "policy": "read-only paper replay; token-id dedup; no live decisions",
        "cities": len(cities), "tokens": len(rows), "observations": observation_count,
        "upper_bucket_early": sum(row["pattern"] == "UPPER_BUCKET_EARLY" for row in rows),
        "false_middle": sum(row["pattern"] == "FALSE_MIDDLE" for row in rows),
        "observed_moves": sum(row["pattern"] == "OBSERVED_MOVE" for row in rows),
        "full_executable_series": sum(row["proof_quality"] == "executable_ask_series" for row in rows),
        "limitations": [
            "Captured books are sampled, not Polymarket's complete tick history.",
            "PnL is reported only when at least two executable $1 ask observations exist.",
            "Provisional weather buckets are never treated as official market settlement.",
        ]
    }
    return rows, summary


def write_reports(
    date: str,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    out_dir: Path,
    *,
    report_suffix: str = "",
) -> None:
    safe_suffix = re.sub(r"[^a-zA-Z0-9_-]+", "-", report_suffix).strip("-_")
    suffix = f"_{safe_suffix}" if safe_suffix else ""
    stem = out_dir / f"polymarket_day_ladder_replay_{date}{suffix}"
    fields = list(rows[0]) if rows else ["station", "city", "date", "pattern"]
    with stem.with_suffix(".csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    stem.with_suffix(".json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# Polymarket Temperature Ladder Replay", "", f"- date: `{date}`", f"- cities: `{summary['cities']}`", f"- unique tokens: `{summary['tokens']}`", f"- captured observations: `{summary['observations']}`", f"- upper-bucket early cases: `{summary['upper_bucket_early']}`", f"- false-middle cases: `{summary['false_middle']}`", f"- full executable series: `{summary['full_executable_series']}`", "", "| City | Pattern | Side | Bucket | First ask | Peak ask | Move | Final | Proof | Paper peak return |", "|---|---|---|---:|---:|---:|---:|---:|---|---:|"]
    for row in rows:
        ret = "" if row["paper_return_at_peak_pct"] is None else f"{row['paper_return_at_peak_pct']}%"
        lines.append(f"| {row['city']} | `{row['pattern']}` | {row['side']} | {row['bucket']} | {row['first_ask']:.4f} | {row['peak_ask']:.4f} | {row['max_move']:.4f} | {row['final_bucket']} | `{row['proof_quality']}` | {ret} |")
    lines += ["", "PnL is intentionally blank unless both entry and later price were captured as executable $1 asks. The report never multiplies one token through synthetic bucket aliases."]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--station", action="append", dest="stations")
    parser.add_argument("--book-dir", action="append", dest="book_dirs")
    parser.add_argument("--report-suffix", default="")
    parser.add_argument(
        "--settlement-cache",
        type=Path,
        default=None,
        help="resolved token outcomes used only after the replayed quote path",
    )
    args = parser.parse_args()
    stations = {value.upper() for value in args.stations or []}
    rows, summary = build(
        args.date,
        read_csv(args.outputs / f"weather_execution_snapshot_{args.date}.csv"),
        read_jsonl(args.outputs / "weather_bottom_entry_journal.jsonl"),
        read_csv(args.outputs / f"weather_case_outcome_tracker_{args.date}.csv"),
        read_ladder_for_market_date(
            args.outputs,
            args.date,
            book_dirs=args.book_dirs
            or ("temperature_ladder_books", "us_temperature_ladder_books"),
            stations=stations,
        ),
        stations=stations,
        official_token_settlements=load_official_token_settlements(
            args.settlement_cache
            or args.outputs / "pair_market_settlement_cache.json"
        ),
    )
    write_reports(
        args.date,
        rows,
        summary,
        args.outputs,
        report_suffix=args.report_suffix,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
