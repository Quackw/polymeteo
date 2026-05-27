from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from project_paths import BASE_DIR


CASEBOOK_DEFAULT_PATH = BASE_DIR / "reports" / "analysis" / "operator_lesson_casebook.md"


_SECTION_HEADER_RE = re.compile(r"^##\s+([A-Z0-9_]+)\s*$")
_FIELD_LINE_RE = re.compile(r"^\s*-\s+\*\*([^*]+?)\s*:?\*\*\s*(?::\s*)?(.+?)\s*$")
_ICAO_RE = re.compile(r"/\s*([A-Z]{4})\b")


def parse_operator_lesson_casebook(markdown_text: str) -> List[Dict[str, object]]:
    """Parse `operator_lesson_casebook.md` into structured JSON-friendly rows."""
    current_id: Optional[str] = None
    current_fields: Dict[str, object] = {}
    current_body: List[str] = []
    lessons: List[Dict[str, object]] = []

    def flush() -> None:
        nonlocal current_id, current_fields, current_body
        if not current_id:
            return
        payload: Dict[str, object] = {"lesson_id": current_id}
        payload.update(current_fields)
        if current_body:
            payload["raw_lines"] = [line.rstrip() for line in current_body if line.strip()]

        station = str(payload.get("station") or "")
        match = _ICAO_RE.search(station)
        if match:
            payload.setdefault("station_icao", match.group(1))
        lessons.append(payload)
        current_id = None
        current_fields = {}
        current_body = []

    for raw_line in str(markdown_text or "").splitlines():
        header_match = _SECTION_HEADER_RE.match(raw_line.strip())
        if header_match:
            flush()
            current_id = header_match.group(1).strip()
            continue
        if current_id is None:
            continue

        current_body.append(raw_line)
        field_match = _FIELD_LINE_RE.match(raw_line)
        if not field_match:
            continue

        key = field_match.group(1).strip().lower()
        value = field_match.group(2).strip()
        normalized = {
            "source": "source_url",
            "station": "station",
            "date": "date",
            "pattern": "pattern",
            "observed failure mode": "observed_failure_mode",
            "observed market state": "observed_market_state",
            "machine rule": "machine_rule",
            "trading meaning": "trading_meaning",
            "status": "status",
        }.get(key, key.replace(" ", "_"))
        current_fields[normalized] = value

    flush()
    return lessons


def load_operator_lessons(path: Path = CASEBOOK_DEFAULT_PATH) -> List[Dict[str, object]]:
    try:
        return parse_operator_lesson_casebook(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def write_operator_lessons_json(
    lessons: Iterable[Dict[str, object]],
    *,
    output_path: Path,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(list(lessons), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
