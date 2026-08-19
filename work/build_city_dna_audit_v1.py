#!/usr/bin/env python3
"""Build a read-only City DNA evidence map from existing Polymeteo history.

The audit joins PSF control cases, the flip-learning board, WeatherBuck city
passports, one or more market-movement profiles, and the latest source
passport.  It never changes a strategy, cohort, runtime service, or order
permission.  Raw portfolio PnL is retained only as a clearly labelled,
non-deduplicated diagnostic and cannot promote a city.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTROL_CASES = REPO_ROOT / "docs" / "control_cases" / "market_screenshot_cases.json"
DEFAULT_JSON = REPO_ROOT / "docs" / "control_cases" / "city_dna_audit_v1.json"
DEFAULT_MD = REPO_ROOT / "docs" / "CITY_DNA_AUDIT_V1_2026-08-18.md"

EMOJI_RE = re.compile("[\U0001F1E6-\U0001F1FF]{2}|[\U0001F300-\U0001FAFF]|[\u2600-\u27BF]")
MISS_WORDS = ("missed", "not captured", "gap", "bridge", "lifecycle")
NOISE_WORDS = ("false leader", "transient", "whipsaw", "reversal", "collapsed", "collapse")
MOVE_WORDS = ("flip", "cross", "reprice", "rose", "jump", "vertical", "leader")
SOURCE_WORDS = ("authority", "quarantin", "source", "stale", "identity")


def read_json(path: Path | None) -> Mapping[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, Mapping) else {}


def clean_city(value: Any) -> str:
    text = EMOJI_RE.sub("", str(value or "")).strip()
    return re.sub(r"\s+", " ", text)


def flatten_text(value: Any) -> str:
    if isinstance(value, Mapping):
        return " ".join(flatten_text(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(flatten_text(item) for item in value)
    return str(value or "")


def has_any(text: str, needles: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(needle in lowered for needle in needles)


def actual_position(outcome: Mapping[str, Any]) -> bool:
    for key, value in outcome.items():
        lowered = str(key).lower()
        if not lowered.startswith("actual_") or "position" not in lowered:
            continue
        if value is True or (isinstance(value, list) and bool(value)):
            return True
    return False


def station_key(station: Any, city: Any) -> str:
    candidate = str(station or "").strip().upper()
    if candidate and candidate not in {"MULTI", "ALL", "N/A", "NONE"} and "," not in candidate:
        return candidate
    normalized = clean_city(city).casefold()
    return f"CITY:{normalized}" if normalized else "CITY:unknown"


def empty_row(key: str, city: str = "") -> dict[str, Any]:
    return {
        "city_key": key,
        "station_icao": "" if key.startswith("CITY:") else key,
        "city": city,
        "city_aliases": set([clean_city(city).casefold()]) if clean_city(city) else set(),
        "psf_case_ids": [],
        "psf_dates": set(),
        "psf_case_count": 0,
        "movement_cases": 0,
        "noise_cases": 0,
        "paper_capture_cases": 0,
        "executable_capture_cases": 0,
        "executable_miss_cases": 0,
        "lifecycle_gap_cases": 0,
        "source_gap_cases": 0,
        "official_psf_cases": 0,
        "repair_labels": Counter(),
        "learning": {},
        "weatherbuck": {},
        "movement_profiles": [],
        "source_passport": {},
    }


def city_alias_index(rows: Mapping[str, dict[str, Any]]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for key, row in rows.items():
        values = set(row.get("city_aliases") or set())
        city = clean_city(row.get("city")).casefold()
        if city:
            values.add(city)
        for value in values:
            if value:
                aliases[value] = key
    return aliases


def ingest_psf(payload: Mapping[str, Any], rows: dict[str, dict[str, Any]]) -> None:
    for case in payload.get("cases") or []:
        if not isinstance(case, Mapping):
            continue
        key = station_key(case.get("station_icao"), case.get("city"))
        row = rows.setdefault(key, empty_row(key, clean_city(case.get("city"))))
        row["city"] = row["city"] or clean_city(case.get("city"))
        row["psf_case_ids"].append(str(case.get("id") or ""))
        if case.get("market_date"):
            row["psf_dates"].add(str(case["market_date"]))
        row["psf_case_count"] += 1

        outcome = case.get("outcome") if isinstance(case.get("outcome"), Mapping) else {}
        graph = str(outcome.get("observed_graph") or "")
        opportunity = str(outcome.get("opportunity_status") or "")
        repair = str(outcome.get("repair_test_status") or "")
        micro = flatten_text(case.get("market_microstructure"))
        combined = " ".join((graph, opportunity, repair, micro))
        captured = actual_position(outcome)
        executable = "executable" in combined.lower()
        missed = has_any(" ".join((opportunity, repair)), MISS_WORDS) or has_any(repair, ("weakened", "contradicted"))
        explicit_executable_capture = (
            captured
            and "captured" in opportunity.lower()
            and "executable" in opportunity.lower()
            and not missed
        )

        row["movement_cases"] += int(has_any(graph, MOVE_WORDS))
        row["noise_cases"] += int(has_any(graph, NOISE_WORDS))
        row["paper_capture_cases"] += int(captured)
        row["executable_capture_cases"] += int(explicit_executable_capture)
        row["executable_miss_cases"] += int(executable and missed and not captured)
        row["lifecycle_gap_cases"] += int(missed)
        row["source_gap_cases"] += int(has_any(" ".join((opportunity, repair)), SOURCE_WORDS))
        official = str(outcome.get("official_status") or "").lower()
        row["official_psf_cases"] += int(official in {"settled", "resolved", "official"})
        if repair:
            for label in re.split(r"[;,]", repair):
                label = label.strip()
                if label:
                    row["repair_labels"][label] += 1


def match_key(city: Any, station: Any, rows: dict[str, dict[str, Any]]) -> str:
    direct = station_key(station, city)
    if not direct.startswith("CITY:"):
        return direct
    aliases = city_alias_index(rows)
    return aliases.get(clean_city(city).casefold(), direct)


def ingest_learning(payload: Mapping[str, Any], rows: dict[str, dict[str, Any]]) -> None:
    for city, item in (payload.get("cities") or {}).items():
        if not isinstance(item, Mapping):
            continue
        key = match_key(city, None, rows)
        row = rows.setdefault(key, empty_row(key, clean_city(city)))
        row["city"] = row["city"] or clean_city(city)
        closed = int(item.get("closed_official") or 0)
        wins = int(item.get("wins") or 0)
        losses = int(item.get("losses") or 0)
        row["learning"] = {
            "positions_raw": int(item.get("positions") or 0),
            "closed_official_raw": closed,
            "learning_ready": int(item.get("learning_ready") or 0),
            "wins_raw": wins,
            "losses_raw": losses,
            "hold_pnl_usd_raw_non_deduplicated": round(float(item.get("hold_pnl_usd") or 0.0), 4),
            "winner_share_raw": round(wins / closed, 4) if closed else None,
            "warning": "portfolio rows may overlap one station/date/token risk; PnL and win rate cannot promote a city",
        }


def ingest_weatherbuck(payload: Mapping[str, Any], rows: dict[str, dict[str, Any]]) -> None:
    grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "city": "",
        "passport_rows": 0,
        "officially_closed_rows": 0,
        "early_wrong_bucket": 0,
        "latest_wrong_bucket": 0,
        "latest_revision_helped": 0,
        "top_error_labels": Counter(),
    })
    for passport in payload.get("passports") or []:
        if not isinstance(passport, Mapping):
            continue
        key = match_key(passport.get("city"), passport.get("station"), rows)
        item = grouped[key]
        item["city"] = item["city"] or clean_city(passport.get("city"))
        item["passport_rows"] += 1
        official = passport.get("official_result") if isinstance(passport.get("official_result"), Mapping) else {}
        item["officially_closed_rows"] += int(str(official.get("settlement_status") or "") == "SETTLED")
        for label in passport.get("error_labels") or []:
            name = str(label)
            item["top_error_labels"][name] += 1
            item["early_wrong_bucket"] += int(name == "early_model_chose_other_bucket")
            item["latest_wrong_bucket"] += int(name == "latest_model_chose_other_bucket")
            item["latest_revision_helped"] += int(name == "latest_revision_helped")
    for key, item in grouped.items():
        wb_city = str(item.pop("city") or "")
        row = rows.setdefault(key, empty_row(key, wb_city))
        row["city"] = row["city"] or wb_city
        if clean_city(wb_city):
            row["city_aliases"].add(clean_city(wb_city).casefold())
        item["top_error_labels"] = [
            {"label": label, "count": count}
            for label, count in item["top_error_labels"].most_common(5)
        ]
        row["weatherbuck"] = item


def ingest_movements(payloads: Iterable[Mapping[str, Any]], rows: dict[str, dict[str, Any]]) -> None:
    for payload in payloads:
        source_schema = str(payload.get("schema_version") or "")
        candidates = payload.get("daily_rows") if isinstance(payload.get("daily_rows"), list) else payload.get("rows")
        for item in candidates or []:
            if not isinstance(item, Mapping):
                continue
            key = match_key(item.get("city"), item.get("icao"), rows)
            row = rows.setdefault(key, empty_row(key, clean_city(item.get("city"))))
            row["city"] = row["city"] or clean_city(item.get("city"))
            row["movement_profiles"].append({
                "local_date": item.get("local_date"),
                "movement_class": item.get("movement_class") or item.get("historical_character"),
                "leader_bucket_switches": item.get("leader_bucket_switches"),
                "max_single_bucket_mark_move": item.get("max_single_bucket_mark_move"),
                "source_schema": source_schema,
            })


def ingest_source_passport(payload: Mapping[str, Any], rows: dict[str, dict[str, Any]]) -> None:
    for item in payload.get("rows") or []:
        if not isinstance(item, Mapping):
            continue
        key = match_key(item.get("city"), item.get("station") or item.get("icao"), rows)
        row = rows.setdefault(key, empty_row(key, clean_city(item.get("city"))))
        row["source_passport"] = {
            name: item.get(name)
            for name in (
                "source_quality_grade", "trust_tier", "official_source_status",
                "observed_freshness", "decision", "audit_status",
            )
            if item.get(name) not in (None, "")
        }


def classify(row: Mapping[str, Any]) -> tuple[str, list[str], str]:
    traits: list[str] = []
    executable_events = int(row.get("executable_capture_cases") or 0) + int(row.get("executable_miss_cases") or 0)
    movement_profiles = row.get("movement_profiles") or []
    reversal_profiles = sum(
        str(item.get("movement_class") or "") in {"high_reversal_day", "frequent_leader_flip", "repeated_reversal_prone"}
        for item in movement_profiles
    )
    learning = row.get("learning") or {}
    wb = row.get("weatherbuck") or {}

    if executable_events >= 2:
        traits.append("EDGE_CANDIDATE")
    if int(row.get("executable_miss_cases") or 0) >= 2 or int(row.get("lifecycle_gap_cases") or 0) >= 2:
        traits.append("LIFECYCLE_PROBLEM")
    if int(row.get("noise_cases") or 0) >= 2 or reversal_profiles >= 1:
        traits.append("NOISY_REVERSAL_PRONE")
    if int(row.get("source_gap_cases") or 0) >= 2:
        traits.append("SOURCE_FRAGILE")
    if int(learning.get("learning_ready") or 0) >= 8 or int(wb.get("officially_closed_rows") or 0) >= 8:
        traits.append("BASE_EVIDENCE")

    if "LIFECYCLE_PROBLEM" in traits and "EDGE_CANDIDATE" in traits:
        primary = "PROBLEM_EDGE_NOT_CONVERTED"
    elif "LIFECYCLE_PROBLEM" in traits:
        primary = "PROBLEM"
    elif "EDGE_CANDIDATE" in traits and int(row.get("executable_capture_cases") or 0) >= 1:
        primary = "EDGE"
    elif "NOISY_REVERSAL_PRONE" in traits:
        primary = "NOISY"
    elif "BASE_EVIDENCE" in traits or int(row.get("psf_case_count") or 0) >= 2:
        primary = "BASE"
    else:
        primary = "NO_EVIDENCE"

    if int(row.get("psf_case_count") or 0) >= 2 and (executable_events >= 2 or "LIFECYCLE_PROBLEM" in traits):
        evidence = "PROVEN"
    elif int(row.get("psf_case_count") or 0) >= 1 or int(wb.get("officially_closed_rows") or 0) >= 1:
        evidence = "PARTIAL"
    else:
        evidence = "NO_EVIDENCE"
    return primary, traits, evidence


def finalize(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for row in rows.values():
        row["psf_dates"] = sorted(row["psf_dates"])
        row["city_aliases"] = sorted(row["city_aliases"])
        row["repair_labels"] = [
            {"label": label, "count": count}
            for label, count in row["repair_labels"].most_common(5)
        ]
        primary, traits, evidence = classify(row)
        row["primary_class"] = primary
        row["traits"] = traits
        row["evidence_grade"] = evidence
        row["decision_influence"] = False
        row["live_order_allowed"] = False
        row["classification_note"] = "research triage only; not a city weight, entry filter, or profitability claim"
        result.append(row)
    return sorted(result, key=lambda item: (-int(item["psf_case_count"]), str(item["station_icao"]), str(item["city"])))


def build(
    control_cases: Mapping[str, Any],
    *,
    learning: Mapping[str, Any] | None = None,
    weatherbuck: Mapping[str, Any] | None = None,
    movement_payloads: Iterable[Mapping[str, Any]] = (),
    source_passport: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    rows: dict[str, dict[str, Any]] = {}
    ingest_psf(control_cases, rows)
    ingest_weatherbuck(weatherbuck or {}, rows)
    ingest_learning(learning or {}, rows)
    ingest_movements(movement_payloads, rows)
    ingest_source_passport(source_passport or {}, rows)
    finished = finalize(rows)
    return {
        "schema_version": "city_dna_audit_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "paper_only": True,
        "decision_influence": False,
        "economic_contract": {
            "official_settlement": "reported separately",
            "realized_paper_tp": "reported separately",
            "open_mark": "reported separately",
            "raw_learning_pnl": "non-deduplicated diagnostic only; never used for classification",
        },
        "classification_contract": {
            "EDGE": "at least two documented executable events and at least one captured case",
            "PROBLEM_EDGE_NOT_CONVERTED": "repeated executable/lifecycle misses coexist with executable opportunity evidence",
            "NOISY": "repeated false-leader/transient/reversal evidence",
            "BASE": "enough evidence for study, not proof of profit",
            "NO_EVIDENCE": "insufficient direct evidence",
        },
        "summary": {
            "cities": len(finished),
            "psf_cases": sum(int(row["psf_case_count"]) for row in finished),
            "by_primary_class": dict(Counter(row["primary_class"] for row in finished)),
            "by_evidence_grade": dict(Counter(row["evidence_grade"] for row in finished)),
        },
        "rows": finished,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    rows = payload.get("rows") or []
    priority = [row for row in rows if row.get("primary_class") in {"PROBLEM_EDGE_NOT_CONVERTED", "EDGE", "PROBLEM"}]
    clean_edges = sorted(
        (row for row in rows if row.get("primary_class") == "EDGE"),
        key=lambda row: (
            int(row.get("lifecycle_gap_cases") or 0),
            -int(row.get("executable_capture_cases") or 0),
            int(row.get("source_gap_cases") or 0),
        ),
    )
    conversion_targets = sorted(
        (row for row in rows if row.get("primary_class") == "PROBLEM_EDGE_NOT_CONVERTED"),
        key=lambda row: (-int(row.get("executable_miss_cases") or 0), -int(row.get("lifecycle_gap_cases") or 0)),
    )
    noisy_controls = sorted(
        (row for row in rows if row.get("primary_class") == "NOISY"),
        key=lambda row: (-int(row.get("noise_cases") or 0), -int(row.get("psf_case_count") or 0)),
    )

    def label(row: Mapping[str, Any] | None) -> str:
        if not row:
            return "нет достаточного кандидата"
        return f"{row.get('city')} (`{row.get('station_icao') or row.get('city_key')}`)"

    lines = [
        "# City DNA Audit v1",
        "",
        f"Снимок: `{payload.get('generated_at_utc')}`. Только research/paper; влияние на решения отключено.",
        "",
        "## Главный вывод",
        "",
        "Карта отделяет город с повторяемым исполнимым движением от города, где виден только красивый график. Сырой PnL старых пересекающихся позиций не используется для продвижения.",
        "",
        "## С чего начинать",
        "",
        f"- Чистый положительный контроль: {label(clean_edges[0] if clean_edges else None)} — проверяем, повторяется ли уже умеющий исполняться паттерн без нового ремонта.",
        f"- Главная потеря на конверсии: {label(conversion_targets[0] if conversion_targets else None)} — есть исполнимое движение, но lifecycle не превращает его в завершённую paper-позицию.",
        f"- Шумовой контроль: {label(noisy_controls[0] if noisy_controls else None)} — нужен, чтобы не принять красивую волатильность за edge.",
        "- Первый эксперимент должен быть общим для этих трёх ролей и forward-only: один и тот же causal snapshot/execution contract, разные городские признаки только как наблюдаемые поля.",
        "",
        "## Приоритетные города",
        "",
        "| ICAO | Город | Класс | Доказательство | PSF | Исполнимо взяли / пропустили | Lifecycle gaps | Шум | Источник |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in priority:
        lines.append(
            "| {icao} | {city} | {kind} | {grade} | {cases} | {captured} / {missed} | {gaps} | {noise} | {source} |".format(
                icao=row.get("station_icao") or "—",
                city=row.get("city") or "—",
                kind=row.get("primary_class"),
                grade=row.get("evidence_grade"),
                cases=row.get("psf_case_count"),
                captured=row.get("executable_capture_cases"),
                missed=row.get("executable_miss_cases"),
                gaps=row.get("lifecycle_gap_cases"),
                noise=row.get("noise_cases"),
                source=row.get("source_gap_cases"),
            )
        )
    lines.extend([
        "",
        "## Все города",
        "",
        "| ICAO | Город | Класс | Traits | Evidence | PSF dates | Learning-ready |",
        "|---|---|---|---|---|---:|---:|",
    ])
    for row in rows:
        lines.append(
            f"| {row.get('station_icao') or '—'} | {row.get('city') or '—'} | {row.get('primary_class')} | "
            f"{', '.join(row.get('traits') or []) or '—'} | {row.get('evidence_grade')} | "
            f"{len(row.get('psf_dates') or [])} | {(row.get('learning') or {}).get('learning_ready', 0)} |"
        )
    lines.extend([
        "",
        "## Ограничения",
        "",
        "- `PROVEN` относится к повторяемости документированного паттерна, а не к доказанной прибыли.",
        "- Official settlement, realized paper TP и open mark не складываются.",
        "- WeatherBuck и flip-learning могут содержать пересекающиеся station/date/token; их сырой PnL только диагностический.",
        "- Рыночный movement-profile в этом снимке покрывает один архивный день; многодневный характер пока в основном подтверждается PSF-кейсами и потому подвержен screenshot-selection bias.",
        "- Любое модельное правило после этой карты получает отдельную activation boundary и forward-only когорту.",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--control-cases", type=Path, default=DEFAULT_CONTROL_CASES)
    parser.add_argument("--learning", type=Path)
    parser.add_argument("--weatherbuck", type=Path)
    parser.add_argument("--movement", type=Path, action="append", default=[])
    parser.add_argument("--source-passport", type=Path)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--output-md", type=Path, default=DEFAULT_MD)
    args = parser.parse_args()
    payload = build(
        read_json(args.control_cases),
        learning=read_json(args.learning),
        weatherbuck=read_json(args.weatherbuck),
        movement_payloads=[read_json(path) for path in args.movement],
        source_passport=read_json(args.source_passport),
    )
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.output_md.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
