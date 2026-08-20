#!/usr/bin/env python3
"""Build a read-only reconciliation of WU current polls and finalized truth."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = "wu_source_reconciliation_v1"
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "fail_open_for_paper_entry": True,
    "eligible_for_profit_proof": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def poll_rows(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in sorted(paths):
        if not path.is_file():
            continue
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get("fetch_status") == "ok":
                    yield row


def maximum(values: Iterable[Any]) -> float | None:
    numbers = [float(value) for value in values if isinstance(value, (int, float))]
    return max(numbers) if numbers else None


def identity_set(values: Iterable[Any]) -> list[str]:
    return sorted({str(value) for value in values if value not in (None, "")})


def canonical_station_ids(values: Iterable[str]) -> set[str]:
    result: set[str] = set()
    for value in values:
        if not value:
            continue
        parts = value.split(":")
        result.add((parts[1] if parts[0].lower() == "location" and len(parts) > 1 else parts[0]).upper())
    return result


def classify(row: Mapping[str, Any]) -> tuple[str, str, str]:
    poll = row.get("operational_poll_max_native")
    history = row.get("final_history_max_native")
    official = row.get("official_max_native")
    if row.get("identity_status") == "CONTRADICTED":
        return "IDENTITY_MISMATCH", "источники относятся к разным станциям", "CONTRADICTED"
    if history is None:
        return "AWAITING_FINAL_HISTORY", "окончательная история дня ещё не получена", "PARTIAL"
    if poll is None:
        return "NO_OPERATIONAL_POLLS", "за день нет сохранённых оперативных опросов", "NO_EVIDENCE"
    if float(poll) < float(history):
        return "MISSED_POLL", "оперативный опрос пропустил более высокий итоговый градус", "PROVEN"
    if float(poll) > float(history):
        return "SOURCE_CORRECTION", "оперативный источник показывал градус выше окончательной истории", "PROVEN"
    if official is None:
        return "POLL_HISTORY_ALIGNED_OFFICIAL_PENDING", "оперативный максимум совпал с историей; официальный итог ещё не готов", "PARTIAL"
    if float(history) != float(official):
        return "HISTORY_OFFICIAL_DIVERGENCE", "окончательная история и официальный итог расходятся", "CONTRADICTED"
    return "ALIGNED", "оперативный максимум, окончательная история и официальный итог совпали", "PROVEN"


def build(
    *,
    polls: Iterable[dict[str, Any]],
    intraday: Mapping[str, Any],
    closing: Mapping[str, Any],
    official: Mapping[str, Any],
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in polls:
        station, local_date = row.get("station"), row.get("local_date")
        if station and local_date:
            grouped[f"{station}|{local_date}"].append(row)
    intraday_days = intraday.get("station_days") if isinstance(intraday.get("station_days"), dict) else {}
    closing_days = closing.get("station_days") if isinstance(closing.get("station_days"), dict) else {}
    passports = official.get("passports") if isinstance(official.get("passports"), dict) else {}
    keys = sorted(set(grouped) | set(closing_days))
    rows: dict[str, dict[str, Any]] = {}
    for key in keys:
        station, local_date = key.split("|", 1)
        samples = sorted(grouped.get(key, []), key=lambda item: str(item.get("captured_at_utc") or ""))
        exact = intraday_days.get(key) if isinstance(intraday_days.get(key), dict) else {}
        finalized = closing_days.get(key) if isinstance(closing_days.get(key), dict) else {}
        outcome = passports.get(key) if isinstance(passports.get(key), dict) else {}
        observations = exact.get("normalized_observations") if isinstance(exact.get("normalized_observations"), list) else []
        poll_ids = identity_set(item.get("source_query_location_id") for item in samples)
        exact_ids = identity_set(item.get("observation_id") for item in observations)
        official_ids = identity_set(outcome.get("settlement_source_observation_ids") or [])
        poll_canonical = canonical_station_ids(poll_ids)
        exact_canonical = canonical_station_ids(exact_ids)
        official_canonical = canonical_station_ids(official_ids)
        official_query = canonical_station_ids([str(outcome.get("operational_station_query_identity") or "")])
        expected_exact_ids = canonical_station_ids([str(exact.get("expected_observation_id") or "")])
        intraday_mapping_proven = bool(
            poll_canonical == {station.upper()}
            and exact_canonical
            and expected_exact_ids
            and exact_canonical & expected_exact_ids
        )
        backend_mapping_proven = bool(
            intraday_mapping_proven
            or (
                poll_canonical
                and official_query
                and poll_canonical & official_query
                and exact_canonical
                and official_canonical
                and exact_canonical & official_canonical
                and outcome.get("settlement_source_identity_status") == "PROVEN"
            )
        )
        known_sets = [values for values in (poll_canonical, exact_canonical, official_canonical) if values]
        identity_status = "PROVEN"
        if len(known_sets) >= 2 and not set.intersection(*known_sets) and not backend_mapping_proven:
            identity_status = "CONTRADICTED"
        elif len(known_sets) < 2:
            identity_status = "PARTIAL"
        row: dict[str, Any] = {
            "station_day": key,
            "station": station,
            "local_date": local_date,
            "operational_poll_count": len(samples),
            "operational_poll_max_native": maximum(item.get("temp_native") for item in samples),
            "operational_first_captured_at_utc": samples[0].get("captured_at_utc") if samples else None,
            "operational_last_captured_at_utc": samples[-1].get("captured_at_utc") if samples else None,
            "operational_location_ids": poll_ids,
            "intraday_exact_observation_count": len(observations),
            "intraday_exact_max_native": maximum(item.get("temp_native") for item in observations),
            "intraday_observation_ids": exact_ids,
            "final_history_max_native": finalized.get("source_summary_max_native") if finalized.get("finalized") else None,
            "final_history_status": finalized.get("confirm_status"),
            "official_max_native": outcome.get("official_daily_max_native") if outcome.get("source_finalized") else None,
            "official_status": outcome.get("status"),
            "official_observation_ids": official_ids,
            "official_query_identity": outcome.get("operational_station_query_identity"),
            "backend_identity_mapping_proven": backend_mapping_proven,
            "native_unit": (samples[0].get("native_unit") if samples else None) or finalized.get("source_summary_unit") or outcome.get("official_source_unit"),
            "identity_status": identity_status,
            "safety": dict(SAFETY),
        }
        status, reason, grade = classify(row)
        row.update({"status": status, "reason": reason, "evidence_grade": grade})
        rows[key] = row
    counts = Counter(row["status"] for row in rows.values())
    unresolved = sum(counts[name] for name in ("IDENTITY_MISMATCH", "HISTORY_OFFICIAL_DIVERGENCE"))
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at_utc or datetime.now(timezone.utc).isoformat(),
        "station_days": rows,
        "summary": {
            "station_day_count": len(rows),
            "status_counts": dict(sorted(counts.items())),
            "contradicted_count": unresolved,
            "health_status": "BROKEN" if unresolved else "PROVEN",
        },
        "safety": dict(SAFETY),
    }


def markdown(payload: Mapping[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Сверка оперативного источника WU",
        "",
        f"Сформировано: `{payload['generated_at_utc']}`",
        f"Проверено городо-дней: **{summary['station_day_count']}**.",
        f"Состояние: **{summary['health_status']}**.",
        "",
        "## Итоги",
        "",
    ]
    for status, count in summary["status_counts"].items():
        lines.append(f"- `{status}`: {count}")
    problems = [row for row in payload["station_days"].values() if row["status"] in {"IDENTITY_MISMATCH", "MISSED_POLL", "SOURCE_CORRECTION", "HISTORY_OFFICIAL_DIVERGENCE"}]
    lines.extend(["", "## Расхождения", ""])
    if not problems:
        lines.append("Расхождений, требующих разбора, нет.")
    for row in problems:
        lines.append(f"- **{row['station_day']}** — `{row['status']}`: {row['reason']}")
    lines.extend(["", "Эта сверка только измеряет данные и не влияет на paper-вход, корзину, размер или TP.", ""])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--poll-dir", type=Path, default=ROOT / "outputs/wu_fast_current_polls")
    parser.add_argument("--intraday-state", type=Path, default=ROOT / "outputs/wu_intraday_station_observations/state.json")
    parser.add_argument("--closing-state", type=Path, default=ROOT / "outputs/wu_history_source/closing_state.json")
    parser.add_argument("--official-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/wu_source_reconciliation_v1/latest.json")
    parser.add_argument("--report", type=Path, default=ROOT / "outputs/wu_source_reconciliation_v1/latest.md")
    args = parser.parse_args()
    payload = build(
        polls=poll_rows(args.poll_dir.glob("*.jsonl")),
        intraday=read_json(args.intraday_state),
        closing=read_json(args.closing_state),
        official=read_json(args.official_closeouts),
    )
    atomic_json(args.output, payload)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
