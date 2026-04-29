# ARCH_TAG: analysis

from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"


ACTIVE_CITIES_MATRIX = REPORTS_DIR / "reliability_gate_matrix.csv"
EXAMPLE_SOURCES = [
    REPORTS_DIR / "telegram_weather_card_examples.md",
    REPORTS_DIR / "telegram_weather_card_full_examples.md",
    REPORTS_DIR / "telegram_weather_card_short_examples.md",
]


OUT_AUDIT_MD = REPORTS_DIR / "card_clarity_audit.md"
OUT_RANGE_MD = REPORTS_DIR / "card_temperature_range_language.md"
OUT_RISKS_CSV = REPORTS_DIR / "card_user_misread_risks.csv"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: Sequence[str], rows: Sequence[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


SECTION_RE = re.compile(r"^##\s+(?P<city>.+?)\s*$")


def parse_example_cards(md_text: str) -> Dict[str, str]:
    """
    Returns {city_name: html_block_text}.
    """
    lines = md_text.splitlines()
    out: Dict[str, List[str]] = {}
    current_city: Optional[str] = None
    in_block = False
    buf: List[str] = []

    for line in lines:
        match = SECTION_RE.match(line)
        if match and not in_block:
            if current_city and buf:
                out[current_city] = "\n".join(buf).strip()
            current_city = match.group("city").strip()
            buf = []
            continue
        if line.strip().startswith("```"):
            if in_block:
                in_block = False
                continue
            in_block = True
            continue
        if in_block and current_city:
            buf.append(line)

    if current_city and buf:
        out[current_city] = "\n".join(buf).strip()
    return {k: v for k, v in out.items() if v}


def load_all_examples(paths: Sequence[Path]) -> Tuple[Dict[str, str], List[str]]:
    combined: Dict[str, str] = {}
    used_files: List[str] = []
    for path in paths:
        if not path.exists():
            continue
        used_files.append(str(path.relative_to(ROOT)))
        text = path.read_text(encoding="utf-8", errors="replace")
        cards = parse_example_cards(text)
        for city, html in cards.items():
            existing = combined.get(city)
            if (existing is None) or (len(html) > len(existing)):
                combined[city] = html
    return combined, used_files


def bool_str(value: bool) -> str:
    return "yes" if value else "no"


def audit_city_card(html: str) -> Dict[str, bool]:
    text = html.lower()
    return {
        "has_temperature_line": "<b>температура" in text,
        "has_day_base": "база дня" in text,
        "has_next_level": "<b>следующий уровень" in text,
        "has_airport_sensor": "<b>датчик аэропорта" in text,
        "has_caution_language": any(
            phrase in text
            for phrase in [
                "нужен ещё один апдейт",
                "с осторожностью",
                "лучше ждать",
                "слабая",
                "осторожно",
                "не обещать",
            ]
        ),
    }


def render_range_language(now: datetime) -> str:
    lines: List[str] = []
    lines.append("# Card Temperature Range Language (Night Audit)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    lines.append("- Scope: wording guidance only; no runtime/truth behavior changes.")
    lines.append("")
    lines.append("## Recommended Patterns")
    lines.append("")
    lines.extend(
        [
            "- Prefer a **base vs tail** framing: `база дня X–Y°C`, then `следующий уровень Z°C` as conditional.",
            "- Use explicit uncertainty guards on medium/low confidence: `возможен, но нужен ещё один апдейт` / `пока тяжело`.",
            "- Keep airport/station caveats short but concrete: `аэропортовый датчик хрупко / репрезентативно` + what to do.",
            "- Avoid treating tail as base: do not phrase `следующий уровень` as a promise.",
        ]
    )
    lines.append("")
    lines.append("## Tail-Risk Misread Triggers (Avoid)")
    lines.append("")
    lines.extend(
        [
            "- `следующий уровень остаётся в игре` on low confidence.",
            "- `почти наверняка доберём` without evidence blocks.",
            "- `солнце работает` without a visible limiter/driver section when clouds/precip exist.",
        ]
    )
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_audit(
    now: datetime,
    *,
    active_cities: Sequence[Tuple[str, str]],
    examples: Dict[str, str],
    used_files: Sequence[str],
    city_checks: Dict[str, Dict[str, bool]],
) -> str:
    active_names = [name for _key, name in active_cities]
    missing_examples = [name for name in active_names if name not in examples]
    lines: List[str] = []
    lines.append("# Card Clarity Audit (Night)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{iso(now)}`")
    if used_files:
        lines.append(f"- Example sources scanned: {', '.join(f'`{f}`' for f in used_files)}")
    lines.append("")
    lines.append("## Active Cities")
    lines.append("")
    for city_key, city in active_cities:
        lines.append(f"- {city} (`{city_key}`)")
    lines.append("")
    lines.append("## Example Coverage Gaps")
    lines.append("")
    if not missing_examples:
        lines.append("- All active cities have at least one example card in the scanned example set.")
    else:
        lines.append(f"- Missing examples for {len(missing_examples)} active cities (report-only gap):")
        for city in missing_examples:
            lines.append(f"  - {city}")
    lines.append("")
    lines.append("## Clarity Checks (Heuristic)")
    lines.append("")
    lines.append("| City | Has temp line | Has base range | Has next level | Has airport sensor | Has caution language |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for _city_key, city in active_cities:
        checks = city_checks.get(city) or {}
        lines.append(
            "| "
            + " | ".join(
                [
                    city,
                    bool_str(bool(checks.get("has_temperature_line"))),
                    bool_str(bool(checks.get("has_day_base"))),
                    bool_str(bool(checks.get("has_next_level"))),
                    bool_str(bool(checks.get("has_airport_sensor"))),
                    bool_str(bool(checks.get("has_caution_language"))),
                ]
            )
            + " |"
        )
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- This audit is heuristic and based on stored example cards; it does not render live runtime cards.")
    lines.append("- If an active city lacks examples, treat it as a documentation/UX debt item, not a runtime defect.")
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    now = utc_now()
    active_rows = read_csv(ACTIVE_CITIES_MATRIX)
    active_cities = [(str(r.get("city_key") or ""), str(r.get("city") or "")) for r in active_rows if r.get("city_key") and r.get("city")]
    active_cities.sort(key=lambda item: item[0])

    examples, used_files = load_all_examples(EXAMPLE_SOURCES)

    city_checks: Dict[str, Dict[str, bool]] = {}
    risk_rows: List[Dict[str, object]] = []
    for city, html in examples.items():
        checks = audit_city_card(html)
        city_checks[city] = checks
        risk = []
        if not checks["has_day_base"]:
            risk.append("missing_day_base_range")
        if not checks["has_next_level"]:
            risk.append("missing_next_level_line")
        if not checks["has_airport_sensor"]:
            risk.append("missing_airport_sensor_block")
        if not checks["has_caution_language"]:
            risk.append("missing_caution_language")
        risk_rows.append(
            {
                "city": city,
                "risk_flags": ";".join(risk) if risk else "",
                "has_day_base": bool_str(checks["has_day_base"]),
                "has_next_level": bool_str(checks["has_next_level"]),
                "has_airport_sensor": bool_str(checks["has_airport_sensor"]),
                "has_caution_language": bool_str(checks["has_caution_language"]),
                "evidence_source": "examples_md",
            }
        )
    risk_rows.sort(key=lambda row: (str(row.get("risk_flags") == ""), str(row.get("city") or "")))

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_RANGE_MD.write_text(render_range_language(now), encoding="utf-8")
    OUT_AUDIT_MD.write_text(
        render_audit(
            now,
            active_cities=active_cities,
            examples=examples,
            used_files=used_files,
            city_checks=city_checks,
        ),
        encoding="utf-8",
    )
    write_csv(
        OUT_RISKS_CSV,
        fieldnames=[
            "city",
            "risk_flags",
            "has_day_base",
            "has_next_level",
            "has_airport_sensor",
            "has_caution_language",
            "evidence_source",
        ],
        rows=risk_rows,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
