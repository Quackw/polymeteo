#!/usr/bin/env python3
from __future__ import annotations

"""Export a copy-paste city onboarding brief for another Codex chat.

The brief is intentionally text-only and secret-free. It explains where city
configuration lives, what artifacts a new city must produce, and how another
chat/branch should interpret a request like "add Munich" without guessing.
"""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPO_ROOT / "reports" / "analysis" / "city_onboarding_chat_brief.md"
STATIONS_SOURCE = REPO_ROOT / "polymeteo_unified.py"
SOURCE_PASSPORTS = REPO_ROOT / "forecast" / "source_passports.py"
CITY_TEMPLATE = REPO_ROOT / "docs" / "CITY_ONBOARDING_TEMPLATE.md"


PATHS_BY_LAYER: list[tuple[str, list[str]]] = [
    (
        "Core city config",
        [
            "polymeteo_unified.py",
            "core/bot_route_maps.py",
            "core/time_oracle.py",
            "db/stations_db.py",
            "db/nearby_stations.py",
            "forecast/source_passports.py",
            "core/project_thermal_core.py",
        ],
    ),
    (
        "Runtime source and topology reports",
        [
            "reports/analysis/source_response_integrity_audit.json",
            "reports/analysis/source_thermal_movement_audit.json",
            "reports/analysis/polymarket_weather_topology_watchdog.json",
            "reports/analysis/thermal_core_candidate_generator.json",
            "reports/analysis/thermal_core_quote_enricher.json",
            "reports/analysis/thermal_core_live_corridor.json",
            "reports/analysis/thermal_core_blocker_audit.json",
            "reports/analysis/thermal_core_near_deal_watch.json",
        ],
    ),
    (
        "City onboarding scripts pattern",
        [
            "scripts/build_{city_slug}_readiness.py",
            "scripts/refresh_{city_slug}_market_history.py",
            "scripts/refresh_{city_slug}_shadow_pack.py",
            "scripts/update_{city_slug}_shadow_journal.py",
            "scripts/probe_{city_slug}_wu_web_settlement.py",
        ],
    ),
    (
        "Existing examples",
        [
            "scripts/build_busan_readiness.py",
            "scripts/refresh_busan_market_history.py",
            "scripts/update_busan_shadow_journal.py",
            "scripts/build_wellington_readiness.py",
            "scripts/refresh_wellington_market_history.py",
            "scripts/update_wellington_shadow_journal.py",
            "scripts/build_shenzhen_readiness.py",
            "scripts/refresh_shenzhen_market_history.py",
            "scripts/update_shenzhen_shadow_journal.py",
            "scripts/build_nyc_readiness.py",
            "scripts/refresh_nyc_market_history.py",
            "scripts/refresh_nyc_shadow_pack.py",
        ],
    ),
    (
        "Tests to add or update",
        [
            "tests/test_source_passports.py",
            "tests/test_nearby_stations.py",
            "tests/test_polymarket_weather_topology_watchdog.py",
            "tests/test_source_response_integrity_audit.py",
            "tests/test_source_thermal_movement_audit.py",
            "tests/test_thermal_core_candidate_generator.py",
            "tests/test_thermal_core_quote_enricher.py",
            "tests/test_thermal_core_live_corridor.py",
            "tests/test_city_trade_base_audit.py",
            "tests/test_{city_slug}_readiness.py",
            "tests/test_{city_slug}_market_history_refresh.py",
        ],
    ),
]


def repo_path(path: str) -> str:
    return str(REPO_ROOT / path)


def extract_stations_source() -> str:
    text = STATIONS_SOURCE.read_text(encoding="utf-8", errors="replace")
    marker = "STATIONS = {"
    start = text.find(marker)
    if start < 0:
        return ""
    # In this repo the STATIONS dict closes with a zero-indented "}".
    # Avoid a full Python parser here because the config contains env symbols,
    # comments, tuples, and non-literal values.
    match = re.search(r"(?m)^}\s*$", text[start:])
    if not match:
        return ""
    return text[start : start + match.end()]


def extract_station_blocks() -> dict[str, str]:
    source = extract_stations_source()
    if not source:
        return {}
    matches = list(re.finditer(r'^\s{4}"([A-Z0-9]+)":\s*\{', source, re.MULTILINE))
    blocks: dict[str, str] = {}
    for pos, match in enumerate(matches):
        code = match.group(1)
        block_start = match.start()
        block_end = matches[pos + 1].start() if pos + 1 < len(matches) else len(source)
        blocks[code] = source[block_start:block_end]
    return blocks


def field_from_block(block: str, field: str) -> str:
    pattern = re.compile(rf'"{re.escape(field)}"\s*:\s*(".*?"|\'.*?\'|True|False|[-0-9.]+)', re.DOTALL)
    match = pattern.search(block)
    if not match:
        return ""
    raw = match.group(1).strip()
    if raw in {"True", "False"}:
        return raw.lower()
    if raw[:1] in {"'", '"'} and raw[-1:] == raw[:1]:
        return raw[1:-1]
    return raw


def station_inventory(limit: int | None = None) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for icao, block in sorted(extract_station_blocks().items()):
        rows.append(
            {
                "icao": icao,
                "name": field_from_block(block, "name"),
                "cmd": field_from_block(block, "cmd"),
                "slug": field_from_block(block, "polymarket_city"),
                "tz": field_from_block(block, "tz"),
                "unit": field_from_block(block, "market_temperature_unit") or "C",
                "source": field_from_block(block, "source"),
                "shadow": field_from_block(block, "shadow_mode") or "false",
            }
        )
    if limit is not None:
        return rows[:limit]
    return rows


def station_table(rows: list[dict[str, str]]) -> str:
    if not rows:
        return "_Could not parse `STATIONS` inventory. Open `polymeteo_unified.py` directly._"
    lines = [
        "| ICAO/source id | Name | Command | Polymarket slug | TZ | Unit | Shadow |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| `{icao}` | {name} | `{cmd}` | `{slug}` | `{tz}` | `{unit}` | `{shadow}` |".format(
                **{key: value or "-" for key, value in row.items()}
            )
        )
    return "\n".join(lines)


def code_fence(text: str, lang: str = "text") -> str:
    return f"```{lang}\n{text.rstrip()}\n```"


def maybe(value: str, placeholder: str = "TODO") -> str:
    clean = str(value or "").strip()
    return clean if clean else placeholder


def candidate_payload(args: argparse.Namespace) -> dict[str, str]:
    return {
        "human_city_name": args.city_name or "",
        "country_or_region": args.region or "",
        "primary_icao_or_source_id": args.icao or "",
        "polymarket_city_slug": args.slug or "",
        "polymarket_event_url": args.event_url or "",
        "timezone": args.timezone or "",
        "suspected_settlement_source": args.settlement_source or "",
        "support_stations": args.support_stations or "",
        "market_unit": args.market_unit or "",
    }


def render_prompt(args: argparse.Namespace) -> str:
    payload = candidate_payload(args)
    return f"""Подготовь новый город в Polymeteo по city-onboarding contract.

City:
- Human city name: {maybe(payload["human_city_name"])}
- Country/region: {maybe(payload["country_or_region"])}
- Primary ICAO/source id: {maybe(payload["primary_icao_or_source_id"])}
- Polymarket city slug: {maybe(payload["polymarket_city_slug"])}
- Polymarket event URL: {maybe(payload["polymarket_event_url"])}
- Local timezone: {maybe(payload["timezone"])}
- Market unit: {maybe(payload["market_unit"], "C or F")}
- My timezone: Europe/Kiev

Suspected settlement/source:
- Settlement source: {maybe(payload["suspected_settlement_source"], "unknown; discover first")}
- Support stations/sources: {maybe(payload["support_stations"], "unknown; discover first")}

Hard rules:
1. Do not enable real trading.
2. Do not add this city to live execution or alert allowlists.
3. Start as shadow/research only.
4. Do not weaken existing Upper NO / source / quote / corridor filters.
5. Do not expose `.env`, keys, secrets, logs with tokens, runtime caches, model files, or private keys.
6. If settlement source is unknown, stop at source discovery/readiness, not strategy promotion.

Task:
1. Locate and update the city config points listed in this brief.
2. Add a source passport and nearby/support metadata.
3. Build or extend settlement-history, market-history, shadow-journal, and readiness scripts.
4. Add tests for config/source/market/readiness.
5. Run the city through source audit, topology, candidate, quote, corridor, blocker, paper/shadow checks.
6. Summarize what is ready, what is missing, and exactly what blocks money trading.
"""


def render_brief(args: argparse.Namespace) -> str:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = station_inventory(limit=args.station_limit)
    prompt = render_prompt(args)
    path_sections = []
    for title, paths in PATHS_BY_LAYER:
        path_sections.append(f"### {title}")
        path_sections.extend(f"- `{path}`" for path in paths)
    paths_md = "\n".join(path_sections)

    template_hint = ""
    if CITY_TEMPLATE.exists():
        template_hint = (
            f"\nThe existing full template is at `{CITY_TEMPLATE.relative_to(REPO_ROOT)}`. "
            "Use it as the long reference when the generated brief is not enough.\n"
        )

    return f"""# Polymeteo City Onboarding Chat Brief

Generated: `{generated_at}`
Repo: `{REPO_ROOT}`

This is the compact handoff for another chat/branch. Paste this whole file when
you want that chat to add a new city and understand the project without guessing.

{template_hint}
## Copy-Paste Request

{code_fence(prompt)}

## What "Add A City" Means Here

Adding a city is not just adding a button or a Polymarket URL. A city becomes
usable only when the project can reproduce these layers:

- station/source config;
- timezone and local peak window;
- settlement source and bucket rule;
- support/live source wiring;
- Polymarket market history;
- source-vs-settlement comparison;
- shadow journal and closeout history;
- readiness passport;
- tests and audits;
- explicit statement that money/live is still blocked unless separately promoted.

Every new city starts as `shadow_mode=True` / research only.

## Non-Negotiable Safety Contract

- Do not enable real trading.
- Do not add new city to live execution.
- Do not add new city to Telegram trade alerts during onboarding.
- Do not weaken `post_peak_upper_NO`, source, quote, corridor, blocker, or auto-bot filters.
- Do not change live flags.
- Do not expose `.env`, API keys, private keys, raw runtime secrets, PDFs, model files, or caches.
- If the city has source conflict or missing actual bucket, mark it degraded/shadow-only.

## Main Files And Paths

{paths_md}

## Current Station Inventory Parsed From `polymeteo_unified.py`

{station_table(rows)}

## Config Shape For A New City

Minimum `STATIONS` entry in `polymeteo_unified.py`:

{code_fence('''"ICAO": {
    "name": "City / Station",
    "cmd": "short_command",
    "source": "Weather Underground (ICAO) or official source",
    "source_url": "https://...",
    "resolution_note": "Shadow-only until settlement/source proof exists",
    "market_temperature_unit": "C or F",
    "wu_location": "ICAO:9:COUNTRY",
    "lat": 0.0,
    "lon": 0.0,
    "tz": "Region/City",
    "utc_offset": 0,
    "peak_local": 14,
    "metar_url": "https://tgftp.nws.noaa.gov/data/observations/metar/stations/ICAO.TXT",
    "taf_url": "https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/ICAO.TXT",
    "avwx_url": "https://aviationweather.gov/api/data/metar?ids=ICAO&format=json",
    "alert_thresholds": [...],
    "polymarket_city": "city-slug",
    "nearby_radius_deg": 0.8,
    "wind_south_range": (135, 225),
    "wind_west_range": (240, 310),
    "wind_cold_range": (300, 60),
    "uhi_correction": 0.5,
    "shadow_mode": True,
    "shadow_note": "New city is collected for learning only; trade alerts remain gated.",
}''', "python")}

Also update:

- `forecast/source_passports.py`: `STATION_REGION_OVERRIDES` and `ACTUAL_SOURCE_OVERRIDES` when source is known.
- `db/nearby_stations.py`: primary/support stations.
- `db/stations_db.py`: metadata and resolution/source notes.
- `bot_route_maps.py`: command alias if the bot should understand `/city`.
- `core/time_oracle.py`: timezone mapping if this project uses a separate map for that station.

## Required Artifact Contract

Settlement truth:

{code_fence('''reports/analysis/{SETTLEMENT_ID}_daily_max_series.csv
columns: station,city,local_date,daily_max_c,settlement_bucket,source,source_url,data_status''')}

Market history:

{code_fence('''reports/analysis/{city_slug}_market_history_refresh.csv
reports/analysis/{city_slug}_market_history_refresh.md
data/weather_city_days.jsonl
data/weather_city_day_research.jsonl
data/{city_slug}/raw/''')}

Shadow journal:

{code_fence('''data/{city_slug}/{city_slug}_shadow_journal.jsonl
reports/analysis/{city_slug}_shadow_journal.csv
reports/analysis/{city_slug}_shadow_journal.md''')}

Readiness:

{code_fence('''reports/analysis/{city_slug}_readiness_passport.md
reports/analysis/city_trade_base_audit.csv
reports/analysis/city_trade_base_audit.md''')}

Runtime audits to inspect after wiring:

{code_fence('''reports/analysis/source_response_integrity_audit.json
reports/analysis/source_thermal_movement_audit.json
reports/analysis/polymarket_weather_topology_watchdog.json
reports/analysis/thermal_core_candidate_generator.json
reports/analysis/thermal_core_quote_enricher.json
reports/analysis/thermal_core_live_corridor.json
reports/analysis/thermal_core_blocker_audit.json
reports/analysis/stabilization_day_audit.json
reports/analysis/degraded_city_live_unblock_audit.json''')}

## City-Specific Script Pattern

Use these names unless the city has a special settlement source:

{code_fence('''scripts/probe_{city_slug}_wu_web_settlement.py
scripts/refresh_{city_slug}_market_history.py
scripts/update_{city_slug}_shadow_journal.py
scripts/build_{city_slug}_readiness.py
scripts/refresh_{city_slug}_shadow_pack.py''')}

The `refresh_{{city_slug}}_shadow_pack.py` script should:

- refresh settlement/support history;
- refresh Polymarket market history;
- update shadow journal;
- rebuild readiness passport;
- rebuild city trade-base audit;
- never enable alerts;
- never place trades;
- never deploy to server automatically.

## Readiness Gates

Use this progression:

1. `DISCOVERY`
2. `SOURCE_IDENTIFIED`
3. `HISTORY_BACKFILLED`
4. `CLOSEOUT_SEEDED`
5. `SHADOW_FORWARD_COLLECTION`
6. `MANUAL_TRADE_REVIEW`
7. `PAPER_OR_MICRO_LIVE`
8. `TRADE_ALERT_BASE_OK`

Minimum promotion floor before any money discussion:

- at least 30 aligned resolved settlement days;
- at least 95% market-vs-settlement bucket match, or explained mismatches;
- at least 20 clean forward days, preferably 50;
- forecast/error memory exists;
- zero critical source audit issues;
- no unresolved settlement-source conflict.

## Thermal-Core Integration Checklist

After city config exists, the other chat should verify:

- city appears in `source_response_integrity_audit`;
- city appears in `source_thermal_movement_audit`;
- topology has open/tokenized market rows or explains why not;
- candidate generator emits expected labels or explains no-candidate;
- quote enricher has tokens/prices;
- live corridor blocks correctly while shadow-only;
- blocker audit gives understandable blockers;
- paper simulator can see the city without placing real orders;
- degraded cities stay degraded until actual closeout proof exists.

## Expected Final Answer From The Other Chat

{code_fence('''Город: {city} / {station}
Статус: {DISCOVERY | HISTORY_BACKFILLED | SHADOW_BASE_OK_FORWARD_REQUIRED | READY_FOR_MANUAL_TRADE_REVIEW}

Что собрано:
- Settlement history:
- Support/QM history:
- Market history:
- Nearby:
- Source comparison:
- Shadow journal:
- Readiness passport:

Что не хватает:
- ...

Деньги/торговля:
- Alerts: off / gated
- Execution: off / blocked
- Main blocker:

Файлы изменены:
- ...

Тесты:
- ...

Следующий шаг:
- ...''')}

## Machine-Readable Candidate Payload

{code_fence(json.dumps(candidate_payload(args), ensure_ascii=False, indent=2, sort_keys=True), "json")}
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--city-name", default="")
    parser.add_argument("--region", default="")
    parser.add_argument("--icao", default="")
    parser.add_argument("--slug", default="")
    parser.add_argument("--event-url", default="")
    parser.add_argument("--timezone", default="")
    parser.add_argument("--market-unit", choices=["", "C", "F"], default="")
    parser.add_argument("--settlement-source", default="")
    parser.add_argument("--support-stations", default="")
    parser.add_argument("--station-limit", type=int, default=None)
    parser.add_argument("--stdout", action="store_true", help="Print the brief to stdout instead of only writing the file.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    brief = render_brief(args)
    output = args.output.expanduser()
    if not output.is_absolute():
        output = REPO_ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(brief, encoding="utf-8")
    if args.stdout:
        print(brief)
    else:
        print(f"city_onboarding_chat_brief written: {output}")


if __name__ == "__main__":
    main()
